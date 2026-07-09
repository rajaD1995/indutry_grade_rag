import logfire
from pypdf import PdfReader


def parse_pdf(file_path: str) -> str:
    """
    Extract text from a PDF locally using pypdf.
    Falls back to pdfplumber for pages that yield no text (e.g. image-heavy pages).
    """
    # Start telemetry span for performance monitoring
    with logfire.span("PDF Parsing (local)", filename=file_path):
        try:
            # STEP 1: Open PDF and get page count
            reader = PdfReader(file_path)
            total_pages = len(reader.pages)
            logfire.info(f"PDF has {total_pages} pages.")

            # STEP 2: Initialize containers for extracted text
            text_parts: list[str] = []  # Stores all extracted text
            blank_pages: list[int] = []  # Tracks pages with no text

            # STEP 3: Extract text from each page using pypdf
            for i, page in enumerate(reader.pages):
                text = page.extract_text() or ""  # Returns empty string if no text
                if text.strip():  # If page has text content
                    text_parts.append(text)
                else:  # If page is blank (likely image-based)
                    blank_pages.append(i + 1)  # Store 1-based page number

            # STEP 4: Fallback for blank pages using pdfplumber
            # pdfplumber is better at extracting text from complex layouts
            if blank_pages:
                logfire.info(f"pypdf returned blank on pages {blank_pages} — retrying with pdfplumber.")
                try:
                    import pdfplumber  # Import only when needed (lazy import)
                    
                    with pdfplumber.open(file_path) as pdf:  # Open PDF with pdfplumber
                        for page_num in blank_pages:
                            page = pdf.pages[page_num - 1]  # Convert to 0-based index
                            fallback_text = page.extract_text() or ""
                            if fallback_text.strip():
                                text_parts.append(fallback_text)  # Add fallback text
                except Exception as plumber_err:
                    # Log but don't fail - we already have some text from pypdf
                    logfire.warning(f"pdfplumber fallback failed: {plumber_err}")

            # STEP 5: Combine all extracted text
            full_text = "\n".join(text_parts)  # Join pages with newline separators

            # STEP 6: Validate final output
            if not full_text.strip():
                logfire.warning(f"No text extracted from {file_path}. File may be fully image-based.")
            else:
                logfire.info(f"Extracted {len(full_text)} characters from {file_path}.")

            # STEP 7: Return extracted text
            return full_text

        except Exception as e:
            # Handle any parsing errors (file corruption, permission issues, etc.)
            logfire.error(f"PDF Parse Failed for {file_path}: {e}")
            raise  # Re-raise for caller to handle

# Flow Summary:
# 1. Open PDF with pypdf
# 2. Extract text page by page
# 3. Track blank pages (likely images/scans)
# 4. Retry blank pages with pdfplumber (better OCR-like extraction)
# 5. Combine all text with newlines
# 6. Log results and return text