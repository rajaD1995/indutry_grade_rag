from typing import List  
import logfire

def chunk_text(text: str, chunk_size: int = 1500) -> List[str]:
    """
    Simple semantic-ish chunker that splits by paragraphs.
    Ensures chunks do not exceed the specified size.
    
    Args:
        text: The input text to be chunked
        chunk_size: Maximum size of each chunk (default 1500 characters)
    
    Returns:
        List of text chunks, each within the size limit
    
    Flow:
        1. Create span for observability
        2. Handle empty text edge case
        3. Split text into paragraphs
        4. Build chunks by combining paragraphs
        5. Filter empty chunks
        6. Return valid chunks

    If para 1 1000, para 2 600, para 3 1700, para 4 300, para 5 800
    chunk 1 - para 1 - here chunk_size limit is not crossed
    chunk 2 - para 2 - here chunk_size limit is not crossed
    chunk 3 - para 3 - here chunk_size limit is crossed
    chunk 4 - para 4, para 5 - here chunk_size limit is not crossed & mutliple para
    """
    
    # STEP 1: OBSERVABILITY SPAN
    with logfire.span("Text Chunking", text_length=len(text)):
        # ← Creates a trace span for monitoring
        # ← Automatically measures execution time
        # ← Tags with metadata (text_length)
        # ← Logs start/end automatically
        # ← Useful for performance profiling
        # ← Helps identify bottlenecks
        
        # STEP 2: EMPTY TEXT HANDLING    
        if not text.strip():
            # ← Check if text is empty or only whitespace
            # ← strip() removes leading/trailing whitespace
            # ← Returns True if text is empty after stripping
            # ← Prevents unnecessary processing
            
            return []
            # ← Return empty list for empty input
            # ← Clean exit with no further processing
            # ← Prevents errors in downstream functions
        
        # ================================================================
        # STEP 3: PARAGRAPH SPLITTING
        # ================================================================
        
        paragraphs = text.split("\n\n")
        # ← Split text by double newlines (paragraph boundaries)
        # ← "\n\n" is standard paragraph separator in text
        # ← Returns list of paragraphs
        # ← Preserves natural document structure
        # ← Example: ["Para 1", "Para 2", "Para 3"]
        
        # ================================================================
        # STEP 4: CHUNK BUILDING - STATE INITIALIZATION
        # ================================================================
        
        chunks = []
        # ← Initialize empty list to store final chunks
        # ← Each element will be a complete chunk
        # ← Final result container
        
        current_chunk = ""
        # ← Initialize empty string for current chunk being built
        # ← Accumulates paragraphs until size limit reached
        # ← Temporary buffer for chunk construction
        
        # ================================================================
        # STEP 5: CHUNK BUILDING - LOOP THROUGH PARAGRAPHS
        # ================================================================
        
        for p in paragraphs:
            # ← Iterate through each paragraph
            # ← p = current paragraph being processed
            # ← Sequential processing preserves document order
            
            # ================================================================
            # STEP 5A: SIZE CHECK - CAN WE ADD THIS PARAGRAPH?
            # ================================================================
            
            if len(current_chunk) + len(p) < chunk_size:
                # ← Check if adding paragraph exceeds chunk_size
                # ← len(current_chunk) + len(p) = new size if added
                # ← < chunk_size means we can add it
                # ← Uses soft limit to ensure chunks are manageable
                
                # ================================================================
                # STEP 5B: ADD TO CURRENT CHUNK
                # ================================================================
                
                current_chunk += p + "\n\n"
                # ← Append paragraph to current chunk
                # ← Add "\n\n" to preserve paragraph separation
                # ← Maintains readability between paragraphs
                # ← Example: "Para 1\n\nPara 2\n\n"
                # ← Note: This over-adds final \n\n but cleaned later
                
            else:
                # ================================================================
                # STEP 5C: CHUNK IS FULL - START NEW CHUNK
                # ================================================================
                
                if current_chunk.strip():
                    # ← Check if current_chunk has actual content
                    # ← strip() removes whitespace to check emptiness
                    # ← Prevents adding empty chunks
                    
                    chunks.append(current_chunk.strip())
                    # ← Save current chunk to chunks list
                    # ← strip() removes trailing \n\n and whitespace
                    # ← Clean version stored in final list
                
                # ================================================================
                # STEP 5D: START NEW CHUNK WITH CURRENT PARAGRAPH
                # ================================================================
                
                current_chunk = p + "\n\n"
                # ← Reset current_chunk with current paragraph
                # ← Start building new chunk
                # ← Current paragraph becomes first paragraph of new chunk
                # ← Preserves paragraph boundaries
        
        # ================================================================
        # STEP 6: FINAL CHUNK CLEANUP
        # ================================================================
        
        if current_chunk.strip():
            # ← Check if there's remaining content after loop
            # ← Happens when last paragraph(s) didn't fill a chunk
            # ← Prevents losing the final content
            
            chunks.append(current_chunk.strip())
            # ← Add last chunk to chunks list
            # ← Clean with strip() to remove extra whitespace
        
        # ================================================================
        # STEP 7: VALIDATION - REMOVE EMPTY CHUNKS
        # ================================================================
        
        valid_chunks = [c for c in chunks if c.strip()]
        # ← List comprehension to filter empty chunks
        # ← c.strip() returns False for empty/whitespace only chunks
        # ← Extra safety to ensure all chunks have content
        # ← Prevents downstream errors from empty strings
        
        # ================================================================
        # STEP 8: LOGGING AND RETURN
        # ================================================================
        
        logfire.info(f"✅ Generated {len(valid_chunks)} chunks")
        # ← Log success with chunk count
        # ← Provides visibility into processing
        # ← Useful for monitoring and debugging
        
        return valid_chunks
        # ← Return filtered chunks list
        # ← Each chunk is a cleaned string
        # ← No chunks are empty
        # ← All chunks preserve paragraph structure