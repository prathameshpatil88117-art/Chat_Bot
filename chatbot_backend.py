import os
from typing import Annotated, TypedDict

import streamlit as st
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

from database import pool  # also runs load_dotenv() for local use


# NEW: read secrets from Streamlit Cloud first, then .env
def _secret(name):
    try:
        return st.secrets[name]
    except Exception:
        return os.getenv(name)


model = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    google_api_key=_secret("GOOGLE_API_KEY"),  # CHANGED: passed explicitly
)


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