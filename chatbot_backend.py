import os
from typing import Annotated, TypedDict

import streamlit as st
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import StateGraph, START
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from database import checkpoint_pool  # also runs load_dotenv() for local use
from tools import tools


def _secret(name):
    """Find a secret case-insensitively: Streamlit Secrets first, then env vars."""
    wanted = name.lower()
    try:
        for key in st.secrets.keys():
            if str(key).lower() == wanted:
                return st.secrets[key]
    except Exception:
        pass
    for key, value in os.environ.items():
        if key.lower() == wanted:
            return value
    return None


GOOGLE_API_KEY = _secret("GOOGLE_API_KEY")

if not GOOGLE_API_KEY:
    st.error("GOOGLE_API_KEY is missing from Streamlit Secrets or local .env")
    st.stop()

model = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    google_api_key=GOOGLE_API_KEY,
)

model_with_tools = model.bind_tools(tools)


class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def chat_node(state: ChatState):
    response = model_with_tools.invoke(state["messages"])
    return {"messages": [response]}


tool_node = ToolNode(tools)


graph = StateGraph(ChatState)
graph.add_node("chat_node", chat_node)
graph.add_node("tools", tool_node)

graph.add_edge(START, "chat_node")
graph.add_conditional_edges("chat_node", tools_condition)
graph.add_edge("tools", "chat_node")


checkpointer = PostgresSaver(checkpoint_pool)
checkpointer.setup()

chatbot = graph.compile(checkpointer=checkpointer)