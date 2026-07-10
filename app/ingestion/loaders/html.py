from bs4 import BeautifulSoup
import logfire  # Python observability/telemetry library from Pydantic

def parse_html(file_path: str):
    """
    Parse html content using BeautifulSoup
    clean scripts, styles, and extract readable text for RAG
    """
    with logfire.span("HTML Parsing", filename=file_path):
        try:
            # Step 1: Read the file
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                # content = "<html><head><script>alert('hi')</script></head><body><p>Hello  World</p></body></html>"

                # Step 2: Create BeautifulSoup object
                soup = BeautifulSoup(content, "html.parser")
                # soup is a parsed tree object

                # Step 3: Remove junk elements
                for script in soup(["script", "style", "meta", "noscript"]):
                    script.decompose()
                # This MODIFIES the soup object IN-PLACE
                # The <script> tag is removed from the soup tree
                # soup is now updated: "<html><head></head><body><p>Hello  World</p></body></html>"

                # Step 4: Extract text
                text = soup.get_text(separator="\n")
                # This uses the MODIFIED soup (scripts removed)
                # text = "\n\nHello  World\n\n"  (newlines from tags)

                # Step 5: Clean whitespace
                lines = (line.strip() for line in text.splitlines())
                # lines = ["", "", "Hello  World", "", ""] (generator)

                chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
                # This double-splits on double spaces:
                # For "Hello  World":
                #   - line.split("  ") -> ["Hello", "World"]
                #   - yields "Hello", "World"

                text_clean = "\n".join(chunk for chunk in chunks if chunk)
                # Skips empty chunks, joins with newline
                # text_clean = "Hello\nWorld"

            return text_clean
        except Exception as e:
            logfire.error(f"HTML Parse Failed: {e}")
            raise e



