
import streamlit as st
import requests
import uuid


# ======================================================
# PAGE CONFIGURATION
# ======================================================

st.set_page_config(
    page_title="Klarixa Document Intelligence",
    page_icon="📄",
    layout="wide"
)

st.title("Klarixa – Multimodal Document Intelligence")

st.caption(
    "Upload a PDF, ask questions, and explore your document "
    "through context-aware conversations."
)


# ======================================================
# API CONFIGURATION
# ======================================================

api = st.sidebar.text_input(
    "API URL",
    "http://localhost:8000"
)


# ======================================================
# SESSION STATE
# ======================================================

if "doc_id" not in st.session_state:
    st.session_state.doc_id = None

if "doc_name" not in st.session_state:
    st.session_state.doc_name = None

if "session_id" not in st.session_state:
    st.session_state.session_id = None

if "messages" not in st.session_state:
    st.session_state.messages = []


# ======================================================
# BACKEND STATUS
# ======================================================

with st.sidebar:

    st.subheader("Backend status")

    try:
        health = requests.get(
            api + "/health",
            timeout=5
        )

        if health.ok:
            st.success("API connected")
        else:
            st.error("API unavailable")

    except requests.RequestException:
        st.error("Cannot connect to API")


# ======================================================
# DOCUMENT PROCESSING
# ======================================================

def process_document(uploaded_file):

    response = requests.post(
        api + "/documents",
        files={
            "file": (
                uploaded_file.name,
                uploaded_file.getvalue(),
                "application/pdf"
            )
        },
        timeout=900
    )

    if not response.ok:
        raise Exception(
            f"Document processing failed: {response.text}"
        )

    data = response.json()

    # Switch to the newly uploaded document.
    st.session_state.doc_id = data["doc_id"]
    st.session_state.doc_name = uploaded_file.name

    # Start a completely new conversation.
    st.session_state.session_id = str(uuid.uuid4())

    # Remove previous document conversation.
    st.session_state.messages = []

    return data


# ======================================================
# DOCUMENT CONVERSATION
# ======================================================

if st.session_state.doc_id:

    st.divider()

    st.subheader("Document conversation")

    st.write(
        f"**Currently loaded:** {st.session_state.doc_name}"
    )

    col1, col2 = st.columns([1, 5])

    with col1:

        if st.button("＋ New conversation"):

            st.session_state.session_id = str(uuid.uuid4())
            st.session_state.messages = []

            st.rerun()

    # --------------------------------------------------
    # DISPLAY CHAT HISTORY
    # --------------------------------------------------

    for message in st.session_state.messages:

        with st.chat_message(message["role"]):

            st.markdown(message["content"])

            if message["role"] == "assistant":

                if "evidence_status" in message:

                    st.write(
                        "**Evidence status:**",
                        message["evidence_status"]
                    )

                    st.write(
                        "**Source pages:**",
                        message.get("source_pages", [])
                    )

                    with st.expander("Supporting evidence"):

                        st.json(
                            message.get("evidence", [])
                        )

                    if message.get("rewritten_question"):

                        with st.expander(
                            "Retrieved question interpretation"
                        ):

                            st.write(
                                message["rewritten_question"]
                            )

                    if message.get("latency") is not None:

                        st.caption(
                            f"Latency: {message['latency']} seconds"
                        )


else:

    st.info(
        "Attach a PDF using the + button below to start "
        "your document conversation."
    )


# ======================================================
# CHAT INPUT WITH PDF ATTACHMENT
# ======================================================

prompt = st.chat_input(
    "Ask a question or attach a PDF...",
    accept_file=True,
    file_type=["pdf"]
)


# ======================================================
# HANDLE USER SUBMISSION
# ======================================================

if prompt is not None:

    question = prompt.text.strip()
    attached_files = prompt.files

    # --------------------------------------------------
    # PROCESS ATTACHED PDF
    # --------------------------------------------------

    if attached_files:

        uploaded_file = attached_files[0]

        try:

            with st.spinner(
                f"Processing {uploaded_file.name}..."
            ):

                data = process_document(uploaded_file)

            st.success(
                f"Successfully processed {uploaded_file.name} "
                f"({data['pages']} pages)."
            )

        except Exception as e:

            st.error(str(e))
            st.stop()

    # --------------------------------------------------
    # IF ONLY PDF WAS UPLOADED
    # --------------------------------------------------

    if not question:

        if attached_files:
            st.rerun()

        else:
            st.warning("Please enter a question.")
            st.stop()

    # --------------------------------------------------
    # CHECK ACTIVE DOCUMENT
    # --------------------------------------------------

    if not st.session_state.doc_id:

        st.warning(
            "Please attach and process a PDF before asking questions."
        )

        st.stop()

    # --------------------------------------------------
    # SAVE USER MESSAGE
    # --------------------------------------------------

    st.session_state.messages.append({
        "role": "user",
        "content": question
    })

    with st.chat_message("user"):
        st.markdown(question)

    # --------------------------------------------------
    # SEND QUESTION TO FASTAPI
    # --------------------------------------------------

    with st.chat_message("assistant"):

        with st.spinner(
            "Understanding your question and retrieving evidence..."
        ):

            try:

                response = requests.post(
                    api + "/questions",
                    json={
                        "doc_id": st.session_state.doc_id,
                        "session_id": st.session_state.session_id,
                        "question": question,
                        "top_k": 8
                    },
                    timeout=180
                )

                if response.ok:

                    data = response.json()

                    if data.get("evidence_status") == "sufficient":

                        answer = data.get(
                            "answer",
                            "No answer was returned."
                        )

                        st.markdown(answer)

                    else:

                        answer = (
                            "Insufficient evidence in the "
                            "document to answer reliably."
                        )

                        st.warning(answer)

                        if data.get("reasoning"):
                            st.caption(data["reasoning"])

                    # Evidence status
                    st.write(
                        "**Evidence status:**",
                        data.get("evidence_status")
                    )

                    # Source pages
                    st.write(
                        "**Source pages:**",
                        data.get("source_pages", [])
                    )

                    # Supporting evidence
                    with st.expander("Supporting evidence"):

                        st.json(
                            data.get("evidence", [])
                        )

                    # Rewritten question
                    if data.get("rewritten_question"):

                        with st.expander(
                            "Retrieved question interpretation"
                        ):

                            st.write(
                                data["rewritten_question"]
                            )

                    latency = data.get("latency_seconds")

                    if latency is not None:

                        st.caption(
                            f"Latency: {latency} seconds"
                        )

                    # Save assistant response
                    st.session_state.messages.append({

                        "role": "assistant",
                        "content": answer,

                        "evidence_status": data.get(
                            "evidence_status"
                        ),

                        "source_pages": data.get(
                            "source_pages", []
                        ),

                        "evidence": data.get(
                            "evidence", []
                        ),

                        "rewritten_question": data.get(
                            "rewritten_question"
                        ),

                        "latency": latency
                    })

                else:

                    error_message = (
                        f"API error: {response.status_code} "
                        f"- {response.text}"
                    )

                    st.error(error_message)

                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": error_message
                    })

            except requests.RequestException as e:

                error_message = f"Request failed: {str(e)}"

                st.error(error_message)

                st.session_state.messages.append({
                    "role": "assistant",
                    "content": error_message
                })

    # Refresh conversation
    st.rerun()
