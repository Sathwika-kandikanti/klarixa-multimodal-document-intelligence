# Klarixa — Multimodal Document Intelligence

Klarixa is a multimodal PDF question-answering application that allows users to upload documents and ask questions about their contents.

It combines text extraction, visual page analysis, vector-based retrieval and large language models to answer questions using document-specific evidence.

The system is designed to work with text-based PDFs and documents containing scanned pages, tables, charts, diagrams and other visual elements.

## Key Features

- **PDF ingestion:** Upload and process PDF documents through a REST API.
- **Text extraction:** Extract page-level text using PyMuPDF.
- **Visual understanding:** Detect pages that may require visual analysis and use Gemini to interpret selected page images.
- **Table and chart understanding:** Extract numerical information and visual observations from document pages.
- **Semantic retrieval:** Retrieve relevant page-level evidence using Gemini embeddings and ChromaDB.
- **Document isolation:** Restrict retrieval to the currently selected document.
- **Context-aware follow-ups:** Maintain recent question-answer history within a conversation session.
- **Evidence-grounded answers:** Return source page references and supporting evidence.
- **Abstention:** Return an insufficient-evidence response when the document does not support a reliable answer.
- **Mathematical review:** Apply an additional LLM-based review to answers involving mathematical reasoning.

## Architecture

Klarixa uses a Streamlit frontend, FastAPI backend and a document-processing engine.

### High-level workflow

1. The user uploads a PDF through the Streamlit interface.
2. FastAPI validates the upload and assigns a unique document ID.
3. PyMuPDF validates the PDF and extracts page-level text.
4. The engine identifies pages that may need visual analysis using image, text-length and drawing-based heuristics.
5. Selected pages are rendered and analyzed using Gemini Vision.
6. Extracted text and visual observations are combined into page-level evidence records.
7. Gemini embeddings are generated and stored in ChromaDB with document and page metadata.
8. When a user asks a question, the engine retrieves relevant evidence from the selected document.
9. Gemini generates an answer using the retrieved evidence and conversation context.
10. The engine validates cited source pages and returns the answer, evidence status, supporting evidence and latency.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the architecture diagram, implementation details and design decisions.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application logic |
| Streamlit | User interface |
| FastAPI | REST API and backend |
| PyMuPDF | PDF validation, text extraction and page rendering |
| Google Gemini | Answer generation, visual analysis and mathematical review |
| Gemini Embeddings | Page-level vector embeddings |
| ChromaDB | Persistent vector storage |
| LangChain | Gemini and vector-store integrations |
| Pydantic | API request validation |
| uv | Dependency and environment management |

## Project Structure

```text
klarixa_assignment/
│
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── engine.py
│   └── main.py
│
├── data/
│   ├── uploads/
│   └── chroma/
│
├── evaluation/
│
├── tests/
│
├── ncert_rag_original/
│
├── streamlit_app.py
├── pyproject.toml
├── uv.lock
├── .env.example
├── .gitignore
├── ARCHITECTURE.md
├── TEST_REPORT.md
└── README.md
```

**Main files:**

- `app/engine.py` — PDF ingestion, visual analysis, embedding generation, retrieval, answer generation and session handling.
- `app/main.py` — FastAPI endpoints for document upload, question answering, health checks and deletion.
- `app/config.py` — Application paths and model configuration.
- `streamlit_app.py` — User-facing document upload and chat interface.
- `ARCHITECTURE.md` — Architecture and design decisions.
- `TEST_REPORT.md` — Recorded functional, multimodal and reliability test results.
- `ncert_rag_original/` — Original NCERT RAG project retained for reference.

## Setup and Installation

### Prerequisites

- Python 3.12
- `uv`
- A Google Gemini API key
- Internet access for Gemini API requests

### 1. Clone the repository

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
cd klarixa_assignment
```

Replace the repository URL with your actual GitHub repository URL.

### 2. Install dependencies

```bash
uv sync
```

### 3. Configure environment variables

Create a local `.env` file from the example:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**Windows Command Prompt:**

```cmd
copy .env.example .env
```

Open `.env` and configure your Gemini API key:

```env
GOOGLE_API_KEY=your_gemini_api_key
```

The application also supports model configuration through:

```env
GEMINI_MODEL=gemini-2.5-flash
GEMINI_EMBED_MODEL=models/gemini-embedding-001
```

These are the defaults in `app/config.py`. A local `.env` file can override them.

**Important:** Never commit `.env` or expose your API key on GitHub.

### 4. Start the FastAPI backend

Open a terminal in the project root:

```bash
uv run uvicorn app.main:app --reload
```

The backend will be available at:

```text
http://localhost:8000
```

### 5. Start the Streamlit frontend

Open a second terminal in the project root:

```bash
uv run streamlit run streamlit_app.py
```

Open the local Streamlit URL displayed in the terminal.

### 6. Access API documentation

FastAPI automatically provides interactive API documentation at:

http://localhost:8000/docs

## REST API

### 1. Health Check

**Endpoint:** `GET /health`

Returns the service status and whether the document engine has been initialized.

### 2. Upload a PDF

**Endpoint:** `POST /documents`

Upload a PDF using multipart form-data with the field name `file`.

A successful response includes:

- Processing status
- Generated document ID
- Original filename
- Number of pages
- Processing time

Example response:

```json
{
  "status": "processed",
  "doc_id": "generated-document-id",
  "filename": "report.pdf",
  "pages": 10,
  "processing_seconds": 12.5
}
```

### 3. Ask a Question

**Endpoint:** `POST /questions`

Example request:

```json
{
  "doc_id": "ID_FROM_UPLOAD",
  "session_id": "conversation-123",
  "question": "Which quarter had the highest revenue?",
  "top_k": 8
}
```

`session_id` is optional and supports conversation-level follow-up context.

The `top_k` parameter controls the number of retrieved evidence results, subject to API validation.

The response includes:

- Generated answer
- Evidence status
- Source page references
- Supporting evidence
- Reasoning information
- Verification status
- Document name
- Answer latency

### 4. Delete a Document

**Endpoint:** `DELETE /documents/{doc_id}`

Deletes the stored document manifest, uploaded PDF and associated ChromaDB records.

## Evaluation and Testing

Klarixa was tested using multiple PDF types:

1. **Synthetic multimodal PDF:** Text, tables, charts, diagrams and follow-up questions.
2. **Complex-layout PDF:** Department tables, sidebars, monthly charts, tariffs and electrical-system diagrams.
3. **Scanned PDF:** Scanned maintenance records, numerical tables, handwritten dates and recommendations.
4. **Large PDF:** A 50-page document used for ingestion and latency testing.
5. **Reliability cases:** Corrupted, empty and password-protected PDFs, as well as unrelated questions.

The recorded test report contains 20 question-answering cases and additional reliability/performance checks.

See [TEST_REPORT.md](TEST_REPORT.md) for expected results, observed results, source evidence, latency and known failures.

### Basic code validation

Run:

```bash
uv run python -m compileall app
```

This checks Python syntax and compilation. It does not replace functional testing of the Gemini API or PDF-processing workflow.

## Known Limitations

The current implementation has several limitations:

1. **Large-document processing latency:** A recorded 50-page ingestion took approximately 634.75 seconds (10 minutes and 35 seconds) in the latest measured run.
2. **Bounded retrieval:** Semantic retrieval uses a limited number of results. Broad questions requiring information across many pages may not retrieve all relevant evidence.
3. **Visual detection:** Visual-page selection uses heuristics. Some pages containing important visual information may not be selected for Gemini Vision analysis.
4. **Scanned descriptive content:** Visual extraction may identify information that retrieval subsequently fails to retrieve for a particular question.
5. **Complex tables:** Merged cells and multi-level headers may lose their original structure during extraction.
6. **Session persistence:** Conversation history is stored in memory and does not persist across backend restarts.
7. **Mathematical verification:** The additional LLM review is not a formal mathematical proof and may miss or incorrectly flag errors.
8. **Cost tracking:** Processing and answer latency are recorded, but exact monetary API cost is not calculated.
9. **Password-protected PDFs:** These are currently rejected rather than processed.
10. **Production security:** Authentication, authorization, upload-size limits, malware scanning and retention controls would be needed before production deployment.

## Future Improvements

- Improve retrieval for broad, multi-page questions.
- Improve extraction and retrieval of descriptive content from scanned pages.
- Preserve complex table structures and merged headers.
- Add region-level indexing for tables, charts and diagrams.
- Improve cross-page evidence validation.
- Add persistent session storage.
- Add token usage and API cost tracking.
- Add automated tests for embedding API failures and backend recovery.
- Introduce background processing for large PDF uploads.

## Security and Licensing

- Keep API credentials in environment variables or a local `.env` file.
- Do not commit secrets or uploaded private documents to source control.
- Uploaded documents and generated manifests may contain sensitive information; consider retention and access controls when deploying.
- Review the PyMuPDF AGPL-3.0 licensing requirements before commercial distribution.

## Acknowledgements

Klarixa adapts reusable ideas from an earlier NCERT Retrieval-Augmented Generation project, including Gemini integration, ChromaDB vector storage, page-aware PDF processing and visual document analysis.

The original project is retained in `ncert_rag_original/` for reference. The new document intelligence API and application are implemented separately under `app/`.

---

**Klarixa — Multimodal Document Intelligence Engine**
