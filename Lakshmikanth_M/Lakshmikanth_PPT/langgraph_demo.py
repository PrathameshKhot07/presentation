# langgraph_demo.py

from typing import TypedDict
from langgraph.graph import StateGraph

class State(TypedDict):
    input: str
    output: str

def planner(state):
    return {"output": f"Plan created for {state['input']}"}

def executor(state):
    return {"output": state["output"] + " → Executed"}

def reviewer(state):
    return {"output": state["output"] + " → Reviewed"}

graph = StateGraph(State)

graph.add_node("planner", planner)
graph.add_node("executor", executor)
graph.add_node("reviewer", reviewer)

graph.set_entry_point("planner")
graph.add_edge("planner", "executor")
graph.add_edge("executor", "reviewer")

app = graph.compile()

result = app.invoke({"input": "Ad campaign"})
print(result)