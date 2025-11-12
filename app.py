from typing import Any, Dict, Optional, TypedDict
from langgraph.graph import START, StateGraph

from src.validator.runner import run_check
from src.validator.router import route_check

class State(TypedDict, total=False):
    check: str
    intent: Dict[str, Any]
    result: Dict[str, Any]


def build_graph(datasets: Optional[Dict[str, Any]] = None, metadata_text: Optional[str] = None):
    def route_node(state: State):
        check = state.get("check")
        if not check and "input" in state:  # langgraph may inject 'input' key
            state["check"] = state["input"]  # type: ignore
            check = state["check"]
        intent = route_check(check, metadata=metadata_text)  # single LLM decision
        state["intent"] = intent  # type: ignore
        return state

    def act_node(state: State):
        check = state["check"]
        print("Acting on check:########", check)
        intent = state.get("intent")
        print("With intent:##########", intent)
        result = run_check(
            check,
            datasets=datasets,
            metadata_text=metadata_text,
            intent=intent,  # use routed intent; no second LLM call
        )
        
        state["result"] = result
        return state

    g = StateGraph(State)
    g.add_node("route", route_node)
    g.add_node("act", act_node)
    g.add_edge(START, "route")
    g.add_edge("route", "act")
    return g.compile()


