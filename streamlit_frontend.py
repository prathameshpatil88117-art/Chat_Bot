import logging
import uuid

import streamlit as st
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage

import database as db
from chatbot_backend import chatbot, checkpointer


def get_text_content(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            item if isinstance(item, str) else item.get("text", "")
            for item in content
            if isinstance(item, str) or item.get("type") == "text"
        )
    return ""


def thread_config(tid):
    return {"configurable": {"thread_id": tid}}


def new_chat():
    st.session_state["thread_id"] = str(uuid.uuid4())


def generate(user_input, config):
    boxes = {}
    for mode, data in chatbot.stream(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
        stream_mode=["messages", "updates"],
    ):
        if mode == "messages":
            chunk = data[0]
            if isinstance(chunk, AIMessage):
                content = get_text_content(chunk.content)
                if content:
                    yield content
            continue

        # "updates" mode: complete messages from each node, including tool calls
        for update in data.values():
            for msg in (update or {}).get("messages", []):
                if isinstance(msg, AIMessage):
                    for call in msg.tool_calls:
                        box = st.status(f"Using {call['name']}...")
                        box.json(call["args"])
                        boxes[call["id"]] = box
                elif isinstance(msg, ToolMessage) and msg.tool_call_id in boxes:
                    box = boxes[msg.tool_call_id]
                    box.code(get_text_content(msg.content), language=None, wrap_lines=True)
                    box.update(label=f"Used {msg.name}", state="complete")


def show_history(messages):
    results = {
        m.tool_call_id: get_text_content(m.content)
        for m in messages
        if isinstance(m, ToolMessage)
    }
    for msg in messages:
        if not isinstance(msg, (HumanMessage, AIMessage)):
            continue
        text = get_text_content(msg.content)
        calls = msg.tool_calls if isinstance(msg, AIMessage) else []
        if not text and not calls:
            continue
        with st.chat_message("user" if isinstance(msg, HumanMessage) else "assistant"):
            if text:
                st.markdown(text)
            for call in calls:
                with st.expander(f"Used {call['name']}"):
                    st.json(call["args"])
                    st.code(results.get(call["id"], "No result"), language=None, wrap_lines=True)


def login_page():
    st.title("LangGraph ChatBot")
    login_tab, signup_tab = st.tabs(["Log in", "Sign up"])

    with login_tab, st.form("login"):
        username = st.text_input("Username").strip().lower()
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Log in"):
            user_id = db.verify_user(username, password)
            if user_id:
                st.session_state["user_id"] = user_id
                st.session_state["username"] = username
                new_chat()
                st.rerun()
            st.error("Wrong username or password.")

    with signup_tab, st.form("signup"):
        username = st.text_input("Choose a username").strip().lower()
        password = st.text_input("Choose a password", type="password")
        if st.form_submit_button("Create account"):
            if len(username) < 3 or not 8 <= len(password.encode()) <= 72:
                st.error("Use 3+ characters for the username and 8 to 72 for the password.")
            elif db.create_user(username, password):
                st.success("Account created. You can now log in.")
            else:
                st.error("That username is taken.")


if "user_id" not in st.session_state:
    login_page()
    st.stop()

user_id = st.session_state["user_id"]
threads = db.get_threads(user_id)
active_id = st.session_state["thread_id"]
active = next((t for t in threads if t["thread_id"] == active_id), None)


with st.sidebar:
    st.title("LangGraph ChatBot")
    st.caption(f"Signed in as {st.session_state['username']}")

    if st.button("New Chat", use_container_width=True):
        new_chat()
        st.rerun()

    if active:
        with st.expander("Rename or delete this chat"):
            title = st.text_input("Title", active["title"], key=f"title_{active_id}")
            if st.button("Rename") and title.strip():
                db.rename_thread(user_id, active_id, title.strip())
                st.rerun()
            if st.button("Delete"):
                if db.delete_thread(user_id, active_id):
                    checkpointer.delete_thread(active_id)
                new_chat()
                st.rerun()

    search = st.text_input("Search chats").strip().lower()
    st.header("Chat History")

    for thread in threads:
        tid = thread["thread_id"]
        if search in thread["title"].lower():
            if st.button(
                thread["title"],
                key=f"thread_{tid}",
                type="primary" if tid == active_id else "secondary",
                use_container_width=True,
            ):
                st.session_state["thread_id"] = tid
                st.rerun()

    if st.button("Log out"):
        st.session_state.clear()
        st.rerun()


config = thread_config(active_id)

if active:
    show_history(chatbot.get_state(config).values.get("messages", []))


user_input = st.chat_input("Type your message")

if user_input:
    db.save_thread(user_id, active_id, user_input.strip()[:40] or "New chat")

    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        try:
            st.write_stream(generate(user_input, config))
        except Exception:
            logging.exception("Chat request failed")
            st.error("The reply could not be completed. Please try again.")
            st.stop()

    st.rerun()
