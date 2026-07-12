import operator
from typing import Annotated, List, TypedDict


class AgentState(TypedDict):
    # Using Annotated with operator.add ensures that messages
    # are appended to the history rather than replaced.
    # With operator.add, new messages are appended (added to the list)
    messages: Annotated[List[dict], operator.add]  # AI, human message, system prompts, tool
    current_query: str
    documents: List[str]   # Retrieved documents from vector database
    plan: List[str]   # The agent's planned steps/actions. where to go next
    status: str    # Current stage/phase of the agent
    final_answer: str

    """# Initial state
state = {"messages": [{"role": "user", "content": "What is RAG?"}]}

# After agent processes
state["messages"] = [{"role": "assistant", "content": "RAG is..."}]
# Without operator.add → ONLY assistant message remains ❌
# With operator.add → BOTH messages remain ✅

"plan is the agent's roadmap - it lists the steps the agent will take. 
This enables transparency and allows the user to see what the agent is doing at each stage."
    """