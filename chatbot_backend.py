import os
from typing import Annotated, TypedDict

import streamlit as st
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

from database import pool  # also runs load_dotenv() for local use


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

try:
    model = ChatGoogleGenerativeAI(
        model="gemini-3.5-flash-lite",
        google_api_key=GOOGLE_API_KEY,
    )
except Exception as e:
    # Show the error type and message only (never the key itself)
    st.error(f"Gemini setup failed: {type(e).__name__}")
    st.code(str(e).replace(GOOGLE_API_KEY, "***"))
    st.stop()


class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def chat_node(state: ChatState):
    response = model.invoke(state["messages"])
    return {"messages": [response]}


graph = StateGraph(ChatState)
graph.add_node("chat_node", chat_node)
graph.add_edge(START, "chat_node")
graph.add_edge("chat_node", END)

checkpointer = PostgresSaver(pool)
checkpointer.setup()

chatbot = graph.compile(checkpointer=checkpointer)