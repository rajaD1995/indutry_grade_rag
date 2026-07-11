import logfire
import time
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from app.config import settings


BATCH_SIZE = 50
# In new embedding model with mrl the dimension can be changed
_GEMINI_DIM = 3072  # If it gives rate limit then we use fallback. gemini-embedding-001
_FALLBACK_DIM = 768  # all-mpnet-base-v2

# later need to redefine it.
_active_model = None
_model_type:str | None= None  # Gemini or fallback

# 1. calling prime 1 embedding call. health check call to gemini model. 
def _probe_gemini():
    """Try to call embed model call to verify gemini is reachcable. Return model or none"""
    try:
        # model fetching for embedding
        model = GoogleGenerativeAIEmbeddings(
            model = "models/gemini-embedding-2-preview", # input: Text, image, video, audio, PDF, output:Text embeddings
            api_key = settings.GEMINI_API_KEY,
        )
        model.embed_query("probe")
        # observability
        logfire.info("gemini embedding is ready (gemini-embedding-2-preview - dim-3072)")
        return model
    except Exception as e:
        logfire.info(f"Gemini embedding model fail {e}. use fallback - sentence-transformer")
        return None
# 2. calling fallback embedding model
def _load_fallback():
    from sentence_transformers import SentenceTransformer
    logfire.info("Loading sentence tranformer as fallback model - all-mpnet-base-v2 (768 - dim)")
    return SentenceTransformer("all-mpnet-base-v2")

# 3. Initialisation of model or selection of model as per fallback rule
# Singleton pattern - Only runs once
def _init():
    # redefining these two variable as initialy we assign them "None"
    # So declearing them as global variable so that it do not start with None
    # Rather start with the model it was assigned previously
    global _active_model, _model_type

    # If _active_model has already an Model not "None" then it will not enter in the upcoming if-else loop
    # Checks if already initialized - avoids repeated probes
    if _active_model is not None:
        return
    
    # If _active_model, _model_type is not declear here, global then
    # the gemini it start again and again (Cost of Re-initializing Without the Check)
    # In case of fallback as local model is used, time and again the 500mb or more will download again
    # For the first time when _active_model is None. To select a model
    gemini = _probe_gemini()
    if gemini:
        _active_model = gemini
        _model_type = 'gemini'
    else:
        _active_model = _load_fallback()
        _model_type = "fallback"


# 4. Why we need it:
# Vector DB Creation: Qdrant collections need dimension specified upfront
# Validation: We verify every embedding before storage
# API Metadata: Clients need to know vector size
# Monitoring: We detect dimension mismatches immediately
# Testing: We validate embedding consistency
# Conditional Logic: Different dimensions may require different processing
def get_embedding_dim() -> int:
    """return the vector dimension of active model. call after _init"""
    _init()
    return _GEMINI_DIM if _model_type == 'gemini' else _FALLBACK_DIM

# 5. Batch Embedding - The Heart of the System
# What is list[list[float]]?
# Outer list: Contains 50 vectors (one per text)
# Inner list: Contains 3072 or 768 floats (the vector)
# Example: [[0.1, 0.2, ...], [0.3, 0.4, ...]]
def _embed_batch(batch: list[str]) -> list[list[float]]:
    """Embed a batch of texts with proper error handling"""
    global _active_model, _model_type  # ✅ CRITICAL: Declare global!
    # Ensure model is initialized
    if _active_model is None:
        _init()
    
    # Gemini path
    if _model_type == 'gemini':
        for attempt in range(4):
            try:
                # ✅ Use correct method for Gemini
                return _active_model.embed_documents(batch)
            except Exception as e:
                err = str(e).lower()
                is_rate_limit = any(x in err for x in ("429", "rate", "quota", "resource_exhausted"))
                if is_rate_limit and attempt < 3:
                    wait = 2 ** attempt
                    logfire.warning(f"⚠️ Rate limit - retry in {wait}s")
                    time.sleep(wait)
                else:
                    logfire.error(f"❌ Gemini embedding failed: {e}")
                    # ✅ Fallback to local model
                    logfire.warning("⚠️ Switching to fallback model")
                    _active_model = _load_fallback()
                    _model_type = "fallback"
                    return _active_model.encode(batch, show_progress_bar=False).tolist()
        raise RuntimeError("Gemini rate limit exceeded")
    
    # Fallback path
    else:
        # ✅ Ensure we have the actual model, not the function
        if callable(_active_model) and not hasattr(_active_model, 'encode'):
            _active_model = _load_fallback()
        return _active_model.encode(batch, show_progress_bar=False).tolist()

# 6. for retirval when query is passed from stremlit via fastapi to here
def embed_query(query:str) -> list[float]:
    global _active_model, _model_type  # ✅ Declare global
    
    if _active_model is None:
        _init()

    if _model_type =="gemini":
        return _active_model.embed_query(query)
    return _active_model.encode([query])[0].tolist()


# 7. Main Batch Embedding Function
def embed_texts(texts: list[str]) -> list[list[float]]:
    global _active_model, _model_type  # ✅ Declare global
    # ✅ Ensure initialized
    if _active_model is None:
        _init()
    all_embedding: list[list[float]] = []
    for i in range(0,len(texts),BATCH_SIZE):
        batch = texts[i:i+BATCH_SIZE]
        with logfire.span("EMBED BATCH", model = _model_type,start=i,size=len(batch)):
            all_embedding.extend(_embed_batch(batch))
    return all_embedding