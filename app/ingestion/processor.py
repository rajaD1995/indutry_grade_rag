import json
import os
import sys
import uuid

# ────────────────────────────────────────────────────────────────────────────
# LOGFIRE SETUP (Observability)
# ────────────────────────────────────────────────────────────────────────────

# logfire must be configured before app module imports so spans from
# chunking/loaders/embedding are captured from the start.
# run in terminal - uv run logfire auth
import logfire
from app.config import settings

_logfire_base_url = settings.LOGFIRE_BASE_URL
if not _logfire_base_url and settings.LOGFIRE_TOKEN:
    # Auto-detect EU region based on token prefix
    if settings.LOGFIRE_TOKEN.startswith("pylf_v2_eu_"):
        _logfire_base_url = "https://logfire-eu.pydantic.dev"

if settings.LOGFIRE_TOKEN:
    logfire.configure(
        token=settings.LOGFIRE_TOKEN,
        service_name="enterprise-ingestion-service",
        advanced=logfire.AdvancedOptions(base_url=_logfire_base_url) if _logfire_base_url else None,
    )
# ✅ logfire provides distributed tracing and logging
# ✅ Captures spans from all imported modules automatically
# ✅ Service name identifies this service in dashboards

# ────────────────────────────────────────────────────────────────────────────
# QDRANT SETUP
# ────────────────────────────────────────────────────────────────────────────

from qdrant_client import QdrantClient
from qdrant_client.http import models

# Import pipeline components
from app.ingestion.chunking.splitter import chunk_text
from app.ingestion.loaders.html import parse_html
from app.ingestion.loaders.pdf import parse_pdf
from app.ingestion.loaders.text import parse_text
from app.services.retrival.embedding import embed_texts, get_embedding_dim

# Local folder where parsed + chunked JSON metadata is saved
PROCESSED_DATA_DIR = "processed_data"
# Stores metadata locally instead of GCS
# Each file gets a JSON with filename, source_type, and chunks

# Initialize Qdrant Client
qdrant_client = QdrantClient(
    url=settings.QDRANT_URL,
    api_key=settings.QDRANT_API_KEY,
)
# Qdrant is the vector database
# Stores embeddings and metadata for retrieval


# HELPER FUNCTIONS
# data: The actual content being saved - contains the extracted and chunked text.
# Debugging and audit, Avoiding re-processing if needed, Reference for incremental updates
# source_type: "true", "noisy", "legal",... Category or classification of the document source.
def save_processed_locally(data: dict, source_type: str, filename: str) -> str:
    """Save parsed chunk metadata as JSON in processed_data/<source_type>/."""
    folder = os.path.join(PROCESSED_DATA_DIR, source_type)
    os.makedirs(folder, exist_ok=True)  # ✅ Create folder if doesn't exist
    # create json file
    dest = os.path.join(folder, f"{filename}.json")
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    # ✅ Saves chunks for debugging/audit
    # ✅ Can be used for incremental updates later
    return dest

# ============================================================================
# PROCESS SINGLE FILE
# ============================================================================

def process_file(file_path: str, filename: str, source_type: str):
    """Parse → chunk → save locally → embed → index in Qdrant."""
    with logfire.span("Processing File", file=filename, source=source_type):
        # ✅ Span tracks entire file processing time
        try:
            # ────────────────────────────────────────────────────────────────
            # STEP 1: TEXT EXTRACTION (Based on file type)
            # ────────────────────────────────────────────────────────────────
            
            ext = filename.lower().rsplit(".", 1)[-1]
            if ext == "pdf":
                full_text = parse_pdf(file_path)          # ✅ PDF parser with fallback
            elif ext in ("html", "htm"):
                full_text = parse_html(file_path)         # ✅ HTML parser (removes scripts/styles)
            elif ext == "txt":
                full_text = parse_text(file_path)         # ✅ Plain text
            elif ext in ("docx", "pptx"):
                from app.ingestion.loaders.office import parse_office
                full_text = parse_office(file_path)       # ✅ Office docs (Word, PowerPoint)
            else:
                logfire.warning(f"Skipping unsupported file type: {filename}")
                return
            
            # ✅ Different parsers for different file types
            # ✅ Each parser returns plain text
            
            if not full_text or not full_text.strip():
                logfire.warning(f"No text extracted from {filename} — skipping.")
                return
            
            # ────────────────────────────────────────────────────────────────
            # STEP 2: CHUNKING
            # ────────────────────────────────────────────────────────────────
            
            chunks = chunk_text(full_text)
            # ✅ Splits text into paragraph-based chunks
            # ✅ chunk_size = 1500 (soft limit)
            if not chunks:
                return
            
            # ────────────────────────────────────────────────────────────────
            # STEP 3: SAVE METADATA LOCALLY
            # ────────────────────────────────────────────────────────────────
            
            processed_data = {
                "filename": filename,
                "source_type": source_type,
                "chunks": chunks,
            }
            local_path = save_processed_locally(processed_data, source_type, filename)
            logfire.info(f"Saved processed data → {local_path}")
            # ✅ Stores chunks as JSON for debugging
            # ✅ Enables incremental updates later
            
            # ────────────────────────────────────────────────────────────────
            # STEP 4: EMBED & INDEX
            # ────────────────────────────────────────────────────────────────
            
            with logfire.span("Vectorizing & Indexing"):
                embeddings = embed_texts(chunks)
                # ✅ embed_texts uses Gemini (primary) or Fallback
                # ✅ Handles batch processing (50 per batch)
                # ✅ Auto-retry with exponential backoff
                
                points = [
                    models.PointStruct(
                        id=str(uuid.uuid4()),          # ✅ Unique ID for each chunk
                        vector=vector,                 # ✅ Embedding vector
                        payload={
                            "text": chunk,             # ✅ Original text
                            "source": filename,        # ✅ Source file name
                            "source_type": source_type,# ✅ Type (true/noisy/general)
                        },
                    )
                    for chunk, vector in zip(chunks, embeddings)
                ]
                # ✅ Each chunk becomes a separate vector in Qdrant
                # ✅ Payload stores metadata for filtering

                qdrant_client.upsert(
                    collection_name=settings.QDRANT_COLLECTION,
                    points=points,
                )
                # ✅ Upsert = Insert or Update
                # ✅ Points = Individual vectors with metadata
                logfire.info(f"Indexed {len(points)} points to Qdrant from {filename}.")

        except Exception as e:
            logfire.error(f"Failed to process {filename}: {e}")


# ============================================================================
# PROCESS DIRECTORY
# ============================================================================

def process_directory(dir_path: str, source_type: str):
    """Process every file in a directory."""
    with logfire.span("Scanning Directory", path=dir_path, source=source_type):
        files = [f for f in os.listdir(dir_path) if os.path.isfile(os.path.join(dir_path, f))]
        logfire.info(f"Found {len(files)} files in {dir_path}.")
        for filename in files:
            process_file(os.path.join(dir_path, filename), filename, source_type)
            # ✅ Processes each file sequentially
# ============================================================================
# MAIN INGESTION FUNCTION
# ============================================================================

def run_universal_ingestion(base_dir: str, explicit_source_type: str = None, wipe: bool = False):
    """
    Scan base_dir, map sub-folders to source types, and ingest all documents.
    Pass --wipe to drop and recreate the Qdrant collection before ingestion.
    """
    with logfire.span("Universal Ingestion Started", base_directory=base_dir):
        
        # ────────────────────────────────────────────────────────────────────
        # STEP 1: WIPE COLLECTION (if requested)
        # ────────────────────────────────────────────────────────────────────
        
        if wipe:
            with logfire.span("Wiping Collection"):
                if qdrant_client.collection_exists(settings.QDRANT_COLLECTION):
                    qdrant_client.delete_collection(settings.QDRANT_COLLECTION)
                    logfire.info(f"Collection '{settings.QDRANT_COLLECTION}' deleted.")
            # ✅ Wipe flag: Delete and recreate collection
            # ✅ Used for fresh start / model changes

        # ────────────────────────────────────────────────────────────────────
        # STEP 2: CREATE COLLECTION (if doesn't exist)
        # ────────────────────────────────────────────────────────────────────
        
        if not qdrant_client.collection_exists(settings.QDRANT_COLLECTION):
            dim = get_embedding_dim()
            # ✅ get_embedding_dim() returns 3072 (Gemini) or 768 (Fallback)
            # ✅ Dimension must match the embedding model
            
            qdrant_client.create_collection(
                collection_name=settings.QDRANT_COLLECTION,
                vectors_config=models.VectorParams(
                    size=dim,                                    # ✅ Vector dimension
                    distance=models.Distance.COSINE,             # ✅ Similarity metric
                ),
            )
            logfire.info(f"Created collection '{settings.QDRANT_COLLECTION}' ({dim}-dim, Cosine).")

        # ────────────────────────────────────────────────────────────────────
        # STEP 3: ROUTE TO FOLDERS
        # ────────────────────────────────────────────────────────────────────
        
        subdirs = [d for d in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, d))]

        if not subdirs:
            # No sub-folders → Process entire directory as one source type
            if explicit_source_type:
                source_type = explicit_source_type
            else:
                base_name = os.path.basename(os.path.normpath(base_dir)).lower()
                source_type = "true" if "true" in base_name else "noisy" if "noisy" in base_name else "general"
            logfire.info(f"No sub-folders found — processing '{base_dir}' as '{source_type}'.")
            process_directory(base_dir, source_type)
        else:
            # Sub-folders exist → Each sub-folder becomes a source type
            for subdir in subdirs:
                source_type = "true" if "true" in subdir.lower() else "noisy" if "noisy" in subdir.lower() else subdir
                process_directory(os.path.join(base_dir, subdir), source_type)
            # ✅ Folder name determines source_type:
            #   - "true_data" → source_type = "true"
            #   - "noisy_data" → source_type = "noisy"
            #   - Other → source_type = folder name


# ============================================================================
# SCRIPT ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    # Usage:
    #   python -m app.ingestion.processor DATA --wipe
    #   python -m app.ingestion.processor DATA/true_data true
    
    wipe_requested = "--wipe" in sys.argv
    clean_args = [a for a in sys.argv if a != "--wipe"]

    target_dir = clean_args[1] if len(clean_args) > 1 else "DATA"
    explicit_type = clean_args[2] if len(clean_args) > 2 else None

    if not os.path.exists(target_dir):
        print(f"Error: path '{target_dir}' does not exist.")
        sys.exit(1)

    run_universal_ingestion(target_dir, explicit_source_type=explicit_type, wipe=wipe_requested)
    logfire.info("Ingestion job completed.")
    # ✅ Entry point with CLI argument support
    # ✅ python -m app.ingestion.processor DATA --wipe
