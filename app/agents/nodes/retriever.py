import logfire

from app.agents.state import AgentState
from app.services.retrival.qdrant_service import search_enterprise_knowledge
from app.services.retrival.ranking_service import rerank_documents


def retrieve_node(state: AgentState):
    """
    Performs vector search and semantic reranking for technical queries.
    
    Pipeline:
        1. Extract query from state
        2. Search Qdrant vector DB (Top 15)
        3. Re-rank with cross-encoder (Top 15 → Top 5)
        4. Format documents for LLM context
        5. Update state with results
    """
    
    # ================================================================
    # STEP 1: EXTRACT QUERY FROM STATE
    # ================================================================
    
    query = state["current_query"]
    # ← Gets the refined search query from planner
    # ← Example: "Kubernetes pod autoscaling best practices"
    # ← This is the TECHNICAL query (not "CONVERSATIONAL")
    
    # ================================================================
    # STEP 2: KNOWLEDGE RETRIEVAL (with observability span)
    # ================================================================
    
    with logfire.span("🔍 Knowledge Retrieval"):
        # ← Creates a trace span for monitoring
        # ← Measures search time
        # ← Tracks success/failure
        
        # ────────────────────────────────────────────────────────────
        # STEP 2A: SEARCH QDRANT VECTOR DB
        # ────────────────────────────────────────────────────────────
        
        logfire.info(f"Searching Qdrant for: {query}")
        # ← Logs the search query for debugging
        
        raw_results = search_enterprise_knowledge(query, limit=15)
        # ← Calls Qdrant service to find similar documents
        # ← limit=15: Retrieves top 15 most similar chunks
        # ← Uses cosine similarity on embeddings
        # ← Returns list of documents with content + metadata
        
        logfire.info(f"Retrieved {len(raw_results)} candidates from Vector DB")
        # ← Logs how many documents were retrieved
        
        # ────────────────────────────────────────────────────────────
        # STEP 2B: EXTRACT DOCUMENT CONTENTS
        # ────────────────────────────────────────────────────────────
        
        doc_contents = [doc["content"] for doc in raw_results]
        # ← Extracts only the text content from each document
        # ← Ignores metadata for re-ranking
        # ← Creates list of strings: ["doc1", "doc2", ...]
        
        # ────────────────────────────────────────────────────────────
        # STEP 2C: SEMANTIC RE-RANKING
        # ────────────────────────────────────────────────────────────
        
        with logfire.span("⚖️ Semantic Reranking"):
            # ← Nested span for re-ranking performance
            
            reranked_contents = rerank_documents(query, doc_contents, top_n=5)
            # ← Cross-encoder re-ranks documents
            # ← Query + each document processed as a pair
            # ← Token-level interaction for better relevance
            # ← top_n=5: Returns top 5 most relevant documents
            
            logfire.info("Reranking complete. Kept top 5 most relevant chunks.")
            # ← Logs successful re-ranking
        
        # ────────────────────────────────────────────────────────────
        # STEP 2D: FORMAT DOCUMENTS FOR LLM CONTEXT
        # ────────────────────────────────────────────────────────────
        
        formatted_docs = [f"CONTENT: {doc}" for doc in reranked_contents]
        # ← Adds "CONTENT: " prefix to each document
        # ← Helps LLM distinguish context from instructions
        # ← Example: ["CONTENT: Kubernetes pods can be scaled...", ...]
        
        # ← NOTE: Documents are now ready to be used as LLM context
        # ← They will be combined in the generator node
    
    # ================================================================
    # STEP 3: RETURN UPDATED STATE
    # ================================================================
    
    return {
        "documents": formatted_docs,
        # ← Top 5 re-ranked documents with "CONTENT: " prefix
        # ← Will be used by generator node
        
        "status": "Found technical context.",
        # ← User-friendly status message
        # ← Tells user that documents were retrieved
        
        "plan": state["plan"] + ["Context Retrieved"],
        # ← Appends "Context Retrieved" to the plan
        # ← Shows the agent's progress
        # ← Previous: ["Intent: Technical", "Search Term: ..."]
        # ← New: ["Intent: Technical", "Search Term: ...", "Context Retrieved"]
    }