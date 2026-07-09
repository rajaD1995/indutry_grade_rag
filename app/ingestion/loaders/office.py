import logfire
from unstructured.partition.auto import partition


def parse_office(file_path: str):
    """
    Parses Office documents (.docx, .pptx) using the Unstructured library.
    Unlike PDFs, these formats are structured and lightweight, so they are processed locally.
    """
    # START: Begin tracing span for performance monitoring
    # logfire.span() creates a telemetry span to measure execution time
    # The span will automatically close when the 'with' block exits
    with logfire.span("Office Document Parsing", filename=file_path):
        try:
            # STEP 1: Auto-detect and parse the office document
            # partition() is a smart function from Unstructured library that:
            # - Automatically detects file type (docx, pptx, xlsx, etc.)
            # - Extracts all text content including:
            #   * Paragraphs
            #   * Headings
            #   * Tables (converts to text)
            #   * List items
            #   * Speaker notes (for PPTX)
            # - Returns a list of Element objects (each represents a piece of content)
            elements = partition(filename=file_path)
            
            # STEP 2: Convert elements to plain text
            # Each element can be a Title, NarrativeText, ListItem, Table, etc.
            # str(el) converts each element to its text representation
            # Join all elements with newline to preserve document structure
            full_text = "\n".join([str(el) for el in elements])
            
            # STEP 3: Validate the extracted content
            # Check if we got any meaningful text
            # strip() removes whitespace from both ends - if empty after stripping, document had no text
            if not full_text.strip():
                # Log a warning (not error) because empty document might be valid
                logfire.warning(f"Unstructured returned empty text for {file_path}")
            else:
                # Log success with character count for monitoring
                # Useful for debugging and tracking extraction quality
                logfire.info(f"Successfully parsed {len(full_text)} characters")
            
            # STEP 4: Return the extracted text
            # This text is now ready for RAG (Retrieval-Augmented Generation) processing
            return full_text
            
        except Exception as e:
            # STEP 5: Handle any parsing errors
            # Log the error with file path for debugging
            logfire.error(f"Office Parse Failed: {e}")
            # Re-raise the exception so the caller knows the parsing failed
            raise e

# Flow Summary:
# 1. Function called with file_path (e.g., "document.docx")
# 2. Start telemetry span for monitoring
# 3. Unstructured library auto-detects file type
# 4. Extracts all text elements (paragraphs, tables, lists, etc.)
# 5. Converts elements to a single string with newlines
# 6. Validates content (warns if empty, logs success if not)
# 7. Returns clean text or raises exception