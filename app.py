import gradio as gr

from tutor_agent import ask, new_session_config, startup_message


config = new_session_config()
state = {"started": False}


def respond(message: str, history: list) -> str:
    if not state["started"]:
        state["started"] = True
        message = startup_message(message)
    return ask(message, config)


demo = gr.ChatInterface(
    respond,
    title="AI Tutor",
    description="Say hi to start. The tutor reads your saved subjects and picks up where you left off.",
)


if __name__ == "__main__":
    demo.launch()