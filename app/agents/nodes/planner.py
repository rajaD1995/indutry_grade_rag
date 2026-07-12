from app.agents.state import AgentState
from app.config import settings
from langchain_groq import ChatGroq
import logfire

llm = ChatGroq(api_key=settings.GROQ_API_KEY,model=settings.GROQ_MODEL,temperature=0)

def planner_node(state: AgentState):
    """
    The Planner determines if a search is needed based on the ENTIRE conversation.
    """
    
    # ================================================================
    # STEP 1: EXTRACT CONVERSATION HISTORY
    # ================================================================
    
    history = ""
    for msg in state["messages"][:-1]:
        # ← Iterates through ALL messages EXCEPT the latest
        # ← This gives full conversation context
        role = "User" if msg["role"] == "user" else "Assistant"
        history += f"{role}: {msg['content']}\n"
    # ← Builds a conversation history string
    # ← Example: "User: What is RAG?\nAssistant: RAG is...\n"
    
    user_message = state["messages"][-1]["content"] if state["messages"] else ""
    # ← Extracts the LATEST user message (the current query)
    # ← This is what the agent needs to respond to

    # ================================================================
    # STEP 2: BUILD PROMPT FOR PLANNER
    # ================================================================
    
    prompt = f"""
    You are an intelligent Assistant Planner.
    Analyze the conversation history and the latest user message.

    CONVERSATION HISTORY:
    {history}

    LATEST MESSAGE:
    "{user_message}"

    Task:
    1. If the latest message is a greeting (hi, hello) or a question that can be answered 
       using ONLY the conversation history above (e.g., "what is my name"), 
       respond with 'CONVERSATIONAL'.
    2. If it is a technical question about Kubernetes, Intel, or Networking that requires 
       fresh documentation, output a refined search query.

    Output ONLY 'CONVERSATIONAL' or the search query.
    """
    # ← The prompt guides the LLM to make a decision
    # ← Option 1: CONVERSATIONAL → No vector DB needed
    # ← Option 2: Search query → Technical → Use vector DB

    # ================================================================
    # STEP 3: LLM DECISION
    # ================================================================
    
    with logfire.span("🧠 Planner Decision"):
        # ← Creates a trace span for monitoring
        # ← Measures decision-making time
        # ← Logs the decision for debugging
        
        decision = llm.invoke(prompt).content.strip()
        # ← Invokes the LLM with the prompt
        # ← Returns either "CONVERSATIONAL" or a search query
        
        logfire.info(f"Intent identified: {decision}")
        # ← Logs the decision for observability

    # ================================================================
    # STEP 4: ROUTE BASED ON DECISION
    # ================================================================
    
    if decision == "CONVERSATIONAL":
        # ← CONDITION: Query is conversational
        # ← ACTION: Skip vector retrieval entirely
        return {
            "current_query": "CONVERSATIONAL",
            # ← Special flag that tells next node to skip search
            "status": "Handling conversationally (using memory)...",
            # ← User-friendly status message
            "plan": ["Intent: Conversational/Memory", "Retrieval: Skipped"],
            # ← Shows what the agent is doing
        }
        # ← Flow goes directly to RESPONDER NODE

    # ← CONDITION: Query is technical
    return {
        "current_query": decision,
        # ← The refined search query (e.g., "Kubernetes pod autoscaling")
        "status": f"Technical research needed. Searching for: {decision}",
        # ← Status showing what's happening
        "plan": ["Intent: Technical", f"Search Term: {decision}"],
        # ← Plan showing the next steps
    }
    # ← Flow goes to RETRIEVER NODE → Qdrant → Re-ranker → Generator