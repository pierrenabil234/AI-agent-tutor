from uuid import uuid4

from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from models import model
from prompts import tutor_system_prompt
from tools import ALL_TOOLS
from tutor_core import startup_summary


agent = create_agent(
    model=model,
    system_prompt=tutor_system_prompt,
    tools=ALL_TOOLS,
    checkpointer=InMemorySaver(),
)


def new_session_config() -> dict:
    """Each session gets its own thread. Progress lives on disk, so it survives restarts."""
    return {"configurable": {"thread_id": str(uuid4())}}


def startup_message(learner_text: str) -> str:
    """The first message of a session carries the saved state read straight from disk."""
    return (
        "[Session start. Saved state from disk:\n"
        f"{startup_summary()}\n]\n"
        f"Learner: {learner_text}"
    )


def ask(message: str, config: dict) -> str:
    response = agent.invoke({"messages": [HumanMessage(content=message)]}, config=config)
    last = next(
        (m for m in reversed(response["messages"]) if isinstance(m, AIMessage) and m.content),
        None,
    )
    return last.content if last else "No response generated."


if __name__ == "__main__":
    # Retired: this chat agent got stuck repeating lessons because progress lived only in the model's
    # conversation memory. Use the button-driven app instead; it keeps progress on disk.
    raise SystemExit("tutor_agent.py is retired. Run: python app.py")