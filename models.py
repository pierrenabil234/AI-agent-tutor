from langchain_ollama import ChatOllama

# Local model served by Ollama. Run `ollama pull qwen2` once before starting.

# Used by the agent for conversation and tool calls.
model = ChatOllama(model="qwen2", temperature=0.3)

# Used for writing syllabi and quizzes as JSON.
json_model = ChatOllama(model="qwen2", temperature=0.2, format="json")