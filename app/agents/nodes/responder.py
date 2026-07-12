import logfire
from tenacity import before_sleep_log, retry, stop_after_attempt, wait_exponential

from app.agents.state import AgentState
from app.config import settings
from app.gateway import extract_cache_status, portkey_client


def generate_node(state: AgentState):
    """
    Synthesizes a response using both Documentation Context AND Conversation History.
    Uses the native Portkey client (not LangChain) so we can read the
    x-portkey-cache-status response header and surface Cache: Hit in the UI.
    """
    # ================================================================
    # STEP 1: EXTRACT STATE DATA
    # ================================================================
    
    query = state["current_query"]
    # ← Gets the query from state
    # ← Either "CONVERSATIONAL" or refined search query
    
    # ================================================================
    # STEP 2: BUILD CONVERSATION HISTORY
    # ================================================================
    
    history_str = ""
    for msg in state["messages"][:-1]:
        # ← Iterates through ALL messages EXCEPT the latest
        # ← This gives full conversation context
        role = "User" if msg["role"] == "user" else "Assistant"
        # ← Maps role: "user" → "User", "assistant" → "Assistant"
        history_str += f"{role}: {msg['content']}\n"
        # ← Builds: "User: What is RAG?\nAssistant: RAG is...\n"
    
    user_msg = state["messages"][-1]["content"] if state["messages"] else ""
    # ← Extracts the LATEST user message (the current question)
    
    # ================================================================
    # STEP 3: BUILD PROMPT (CONVERSATIONAL vs TECHNICAL)
    # the planner.py or node tell if it is CONVERSATIONAL by state
    # Where we get it? from planner.py, when all the nodes are complie then these nodes
    # will be connected there
    if query == "CONVERSATIONAL":
        # ────────────────────────────────────────────────────────────
        # CASE A: CONVERSATIONAL QUERY (No vector DB needed)
        # ────────────────────────────────────────────────────────────
        
        logfire.info("Generating conversational response using memory.")
        # ← Log for observability
        
        prompt = f"""
        You are a friendly and helpful Enterprise AI Assistant.
        Answer the user's latest message using the CONVERSATION HISTORY below.

        CONVERSATION HISTORY:
        {history_str}

        LATEST MESSAGE:
        "{user_msg}"
        """
        # ← Uses ONLY conversation history
        # ← No technical context (no documents)
        # ← Friendly, conversational tone
        
    else:
        # ────────────────────────────────────────────────────────────
        # CASE B: TECHNICAL QUERY (Vector DB results available)
        # ────────────────────────────────────────────────────────────
        
        logfire.info("Generating technical RAG response.")
        # ← Log for observability
        
        # ────────────────────────────────────────────────────────────
        # STEP 3A: COMBINE DOCUMENTS (with token limit safety)
        # ────────────────────────────────────────────────────────────
        
        max_context_chars = 25000
        # ← Safety limit: Prevents exceeding LLM context window
        # ← Groq/LLM TPM (tokens per minute) limit
        
        full_context = ""
        for doc in state["documents"]:
            # ← Iterates through retrieved documents (top 5)
            if len(full_context) + len(doc) < max_context_chars:
                full_context += doc + "\n\n"
                # ← Adds document with double newline separator
            else:
                logfire.warning("Context truncated to fit Groq TPM limits.")
                # ← Warns if context is too large
                break
                # ← Stops adding more documents if limit reached
        
        # ────────────────────────────────────────────────────────────
        # STEP 3B: BUILD TECHNICAL PROMPT
        # ────────────────────────────────────────────────────────────
        
        prompt = f"""
        You are a Senior Technical Architect.
        Answer the question using the TECHNICAL CONTEXT provided.

        TECHNICAL CONTEXT:
        {full_context}
        # ← Retrieved documents from vector DB (top 5)

        CONVERSATION HISTORY:
        {history_str}
        # ← Previous conversation for context

        USER QUESTION:
        "{user_msg}"
        """
        # ← Uses BOTH technical context AND conversation history
        # ← Technical, authoritative tone
        # ← Comprehensive answer expected
    
    # ================================================================
    # STEP 4: GENERATE RESPONSE (with observability span)
    # ================================================================
    
    with logfire.span("✍️ LLM Synthesis"):
        # ← Creates a trace span for performance monitoring
        # ← Measures LLM generation time
        # ← Tracks success/failure
        
        try:
            # ────────────────────────────────────────────────────────
            # STEP 4A: CALL LLM (with retry logic)
            # ────────────────────────────────────────────────────────
            
            response = _generate_response(prompt)
            # ← Calls Portkey LLM gateway with retry logic
            # ← Handles transient failures automatically
            
            # ────────────────────────────────────────────────────────
            # STEP 4B: EXTRACT RESPONSE
            # ────────────────────────────────────────────────────────
            
            content = response.choices[0].message.content
            # ← Extracts the generated text from LLM response
            
            # ────────────────────────────────────────────────────────
            # STEP 4C: CHECK CACHE STATUS
            # ────────────────────────────────────────────────────────
            
            cache_status = extract_cache_status(response)
            # ← Reads x-portkey-cache-status header
            # ← Returns "HIT", "MISS", or "N/A"
            
            is_cache_hit = cache_status == "HIT"
            # ← Boolean flag for cache hit
            
            # ────────────────────────────────────────────────────────
            # STEP 4D: UPDATE STATE WITH CACHE INFO
            # ────────────────────────────────────────────────────────
            
            if is_cache_hit:
                logfire.info("⚡ Gateway Cache Hit — response served from Portkey cache.")
                # ← Logs cache hit for observability
                
                plan_update = state["plan"] + ["Cache: Hit ⚡"]
                # ← Adds cache hit to plan for UI display
                
                status = "Cache hit — instant response."
                # ← User-friendly status message
            else:
                logfire.info("✅ Response synthesised via LLM.")
                # ← Logs normal generation
                
                plan_update = state["plan"]
                # ← Keeps existing plan
                
                status = "Response generated."
                # ← Standard status message
            
            # ────────────────────────────────────────────────────────
            # STEP 4E: RETURN UPDATED STATE
            # ────────────────────────────────────────────────────────
            
            return {
                "final_answer": content,
                # ← The generated answer
                
                "status": status,
                # ← Status message with cache info
                
                "plan": plan_update,
                # ← Updated plan with cache status
                
                "messages": [{"role": "assistant", "content": content}],
                # ← Appends assistant response to messages
                # ← With operator.add, this will be appended to history
            }
            
        except Exception as e:
            logfire.error(f"LLM Generation failed after retries: {e}")
            # ← Logs the error with details
            raise e
            # ← Re-raises the exception to be handled upstream


@retry(
    # ──────────────────────────────────────────────────────────────────
    # RETRY CONFIGURATION
    # ──────────────────────────────────────────────────────────────────
    
    stop=stop_after_attempt(3),
    # ← Max 3 attempts total (1 initial + 2 retries)
    # ← After 3 failures, raises the exception
    
    wait=wait_exponential(multiplier=1, min=1, max=5),
    # ← Exponential backoff between retries
    # ← Attempt 1: wait 1 second
    # ← Attempt 2: wait 2 seconds
    # ← Attempt 3: wait 4 seconds (capped at 5)
    # ← Prevents overwhelming the API
    
    reraise=True,
    # ← If all retries fail, re-raise the original exception
    # ← Ensures caller knows about the failure
    
    before_sleep=before_sleep_log(logfire, "warning"),
    # ← Logs a warning before each retry attempt
    # ← Example: "Retrying in 2 seconds..."
)
def _generate_response(prompt: str):
    """Call the LLM gateway with retry logic for transient failures."""
    return portkey_client.chat.completions.create(
        model=f"@{settings.PORTKEY_PRIMARY_SLUG}/gpt-5-mini",
        # ← Model endpoint via Portkey gateway
        # ← PORTKEY_PRIMARY_SLUG: e.g., "openai" or "azure"
        # ← /gpt-5-mini: The actual model name
        
        messages=[{"role": "user", "content": prompt}],
        # ← Standard OpenAI-compatible messages format
    )