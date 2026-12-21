# Klarixa – Architecture and Design Decisions

## 1. Overview

Klarixa is a multimodal document intelligence application that allows a user to upload a PDF, ask questions about its contents, and receive answers supported by page-level evidence.

The application uses a Streamlit frontend, a FastAPI backend, a `DocumentEngine` orchestration layer, PyMuPDF for PDF processing, Google Gemini models for visual extraction, embeddings and answer generation, and ChromaDB for persistent vector storage.

The implementation is designed to handle text-based PDFs as well as PDFs containing scanned pages, tables, charts, diagrams and other visual information. It also supports document-scoped retrieval, follow-up questions, source-page validation, mathematical answer review, and explicit abstention when sufficient evidence cannot be found.

## 2. High-Level Architecture

```mermaid
flowchart TD
    U[User] --> UI[Streamlit Frontend]
    UI -->|HTTP requests| API[FastAPI Backend]

    API -->|Upload / question / delete| DE[DocumentEngine]

    subgraph Ingestion[PDF Ingestion]
        DE --> VAL[PDF Validation - PyMuPDF]
        VAL --> EXT[Page Text Extraction - PyMuPDF]
        EXT --> DET[Visual Page Detection]
        DET -->|Selected pages| VIS[Gemini Vision Extraction]
        DET -->|Other pages| SKIP[Skip Visual Analysis]
        VIS --> REC[Page Evidence Records]
        SKIP --> REC
        REC --> EMB[Gemini Embedding Model]
        EMB --> VDB[(ChromaDB)]
        REC --> MAN[(JSON Manifest)]
    end

    subgraph QuestionAnswering[Question Answering]
        API --> ASK[DocumentEngine.ask]
        ASK --> MEM[Session History]
        ASK --> EXACT[Exact Numbered-Question Lookup]
        ASK --> RET[Semantic Similarity Retrieval]
        EXACT --> EVID[Retrieved Page Evidence]
        RET --> EVID
        MAN --> EVID
        EVID --> LLM[Gemini Answer Generation]
        LLM --> CIT[Validate Source Page Citations]
        CIT --> REVIEW[Mathematical Review, When Applicable]
        REVIEW --> RESP[Structured Answer]
    end

    RESP --> API
    API --> UI
    UI --> U
```

### Main components

| Component | Responsibility |
|---|---|
| Streamlit frontend | PDF upload, chat interface, display of answers, evidence, source pages and latency |
| FastAPI backend | HTTP endpoints, request validation, upload handling and coordination with the engine |
| DocumentEngine | Coordinates PDF ingestion, visual analysis, embeddings, retrieval, answer generation and session handling |
| PyMuPDF | Opens and validates PDFs, extracts page text, detects images/drawings and renders pages |
| Gemini Vision-capable model | Interprets selected page images and extracts information from visual content |
| Gemini embedding model | Converts page-level evidence text into vectors |
| ChromaDB | Persists page vectors, text and metadata for similarity retrieval |
| JSON manifest | Stores per-document page records, extracted text, visual-analysis output and processing metadata |
| In-memory session store | Stores recent successful question-answer pairs for follow-up questions |

## 3. Technology Stack and Rationale

| Technology | How it is used | Design rationale |
|---|---|---|
| Python | Backend and processing implementation | Main application language and integration layer |
| Streamlit | User interface | Provides a straightforward interactive interface for document upload and question answering |
| FastAPI | REST API | Separates the frontend from document-processing and question-answering logic |
| PyMuPDF (`pymupdf`) | PDF validation, text extraction, page inspection and rendering | Provides page-level access to text, images, drawings and rendered page content |
| Google Gemini LLM | Answer generation and mathematical review | Generates responses from retrieved document evidence and can review mathematical reasoning |
| Google Gemini Vision capability | Visual analysis of selected PDF pages | Extracts information from scanned pages and visual elements such as tables, charts and diagrams |
| Google Gemini Embeddings | Vector generation | Converts page evidence into embeddings for semantic retrieval |
| LangChain integrations | Model and vector-store interfaces | Provides integrations for Gemini models and ChromaDB |
| ChromaDB | Persistent vector database | Stores page-level vectors with document and page metadata |
| JSON | Document manifests | Stores extracted page records and processing information |
| `uv` | Dependency and environment management | Reproducible project dependency management |

Model names are configurable through environment variables. The configuration defaults are `gemini-2.5-flash` for `GEMINI_MODEL` and `models/gemini-embedding-001` for `GEMINI_EMBED_MODEL`. A local `.env` file can override these defaults. API keys should be kept in environment variables and must not be committed to the repository.

## 4. PDF Ingestion Workflow

The ingestion workflow is implemented in `DocumentEngine.ingest()`.

1. **Receive and identify the PDF.** The FastAPI `/documents` endpoint checks that a filename is present and has a `.pdf` extension, generates a document UUID, and saves the uploaded file.
2. **Validate the PDF.** PyMuPDF checks that the file exists, is not empty, can be opened, is not password-protected, contains pages and has usable text, images or drawings.
3. **Extract page text.** Each page is processed independently. Text is extracted using `page.get_text("text", sort=True)`.
4. **Decide whether visual analysis is needed.** `_should_visual_analyze()` checks for embedded or inline images, low extracted-text length, multiple vector drawings and significant drawing coverage. If detection itself fails, the implementation uses visual analysis as a fallback.
5. **Analyze selected page images.** Selected pages are rendered to PNG and sent to the Gemini model. The model is asked to return structured information such as page summaries, tables, charts, visuals and visible text not present in the PDF text layer.
6. **Create page-level evidence.** The extracted text and visual-analysis output are combined into a page-specific content record. The content used for embedding is truncated to a maximum of 45,000 characters per page.
7. **Generate embeddings.** Page records are embedded in batches. The implementation tracks an approximate local token budget, waits when that budget is reached, and retries failed embedding requests.
8. **Store vectors in ChromaDB.** Each vector receives a deterministic ID in the form `doc_id:page:page_number`. Metadata includes the document ID, filename, page number, record kind and whether visual analysis was performed.
9. **Save the JSON manifest.** A manifest stores the extracted page records, visual-analysis results, page counts and processing-time information. It is written through a temporary file and then replaced into its final path.
10. **Clean up stale vectors and sessions.** If the same document ID is re-ingested with a different page set, outdated vector IDs are removed. Existing in-memory sessions for that document are cleared.
11. **Return processing metadata.** The API returns the document ID, filename, page count and processing duration.

### Page-level storage design

Klarixa indexes one evidence record per PDF page rather than combining the entire PDF into one vector. This preserves page identity and allows retrieved evidence to be cited at page level.

The ChromaDB record contains:
- A stable page-specific ID.
- The combined text used for embedding.
- The document ID and filename.
- The page number.
- The record type.
- A flag indicating whether visual analysis was performed.

The JSON manifest separately preserves the extracted page text and visual-analysis result. During question answering, the manifest is used to restore the full page record for pages returned by vector retrieval.

## 5. Question-Answering Workflow

Question answering is implemented in `DocumentEngine.ask()` and exposed through the FastAPI `/questions` endpoint.

1. **Validate document availability.** The API checks for the document's JSON manifest before calling the engine.
2. **Load session history.** The engine identifies the conversation using the pair `(doc_id, session_id)`.
3. **Interpret follow-up questions.** Recent successful exchanges are included when constructing a contextual version of the current question. The engine keeps up to 12 successful exchanges in its in-memory session history and uses up to the last 6 when preparing context.
4. **Detect numbered questions.** Regular expressions identify question references such as `Question 3`, `Q3` or `solve 3`.
5. **Attempt exact question lookup.** For numbered questions, the engine searches the manifest's extracted text and visual-analysis output for a matching question heading.
6. **Perform semantic retrieval.** The engine searches ChromaDB using the original and contextual questions, plus numbered-question queries when applicable. Each search is filtered by `doc_id` so evidence from another document is excluded. The default retrieval count is `k=8`.
7. **Restore full page evidence.** Retrieved page numbers are matched to manifest records so that the answer-generation stage receives the stored page text and visual-analysis data.
8. **Generate an answer.** The Gemini model receives the system grounding rules, current question, contextual interpretation, recent conversation and retrieved page evidence. It is instructed to return JSON containing the answer, evidence status, source pages and reasoning.
9. **Validate citations.** Source pages returned by the model are checked against the pages actually retrieved. Invalid or unsupported page references are discarded. If the answer does not have a valid supporting page, the engine abstains.
10. **Build supporting evidence.** The engine prepares text excerpts and visual-analysis observations for the cited pages.
11. **Review mathematical answers.** Questions matching the implementation's mathematical-keyword check receive an additional Gemini review. If the review cannot confirm the answer with high confidence, a verification warning is appended.
12. **Save successful conversation history.** Only responses marked sufficient are added to the session history.
13. **Return response metadata.** The response includes the answer, evidence status, source pages, supporting evidence, reasoning, document name, latency and, where applicable, mathematical verification status.

### Response contract

A successful answer includes:
- `answer`: generated response text.
- `evidence_status`: `sufficient`.
- `source_pages`: validated, one-based PDF page numbers.
- `evidence`: supporting text excerpts and/or visual-analysis observations.
- `reasoning`: explanation of why the evidence supports the response.
- `document_name`: uploaded filename.
- `latency_seconds`: measured question-answering duration.
- `verification_status`: mathematical review status when applicable.

When evidence is insufficient, the engine returns a null answer, `evidence_status` set to `insufficient`, an empty source-page list and a reason explaining the limitation.

## 6. Document Isolation and Session Management

### Document isolation

Every uploaded document receives a UUID. That ID is:
- Used in the uploaded PDF filename.
- Stored in the JSON manifest filename.
- Added to ChromaDB metadata.
- Used as a mandatory filter during semantic retrieval.

This design prevents semantic searches for one uploaded document from returning vectors belonging to another document.

### Session management

The frontend maintains a session ID for the active conversation. The backend uses `(doc_id, session_id)` as the session key, so conversation history is scoped to both a document and a conversation.

Starting a new conversation creates a new session ID. Uploading another PDF in the frontend creates a new document session and clears the displayed chat history.

The backend session store is in memory. It is not a persistent conversation database.

## 7. Reliability, Validation and Failure Handling

The implementation includes several defensive measures:

- **File validation:** rejects missing, empty, unreadable, zero-page and password-protected PDFs, as well as PDFs with no usable text, images or drawings.
- **Upload cleanup:** the API removes an incomplete uploaded file when ingestion fails.
- **Visual extraction errors:** failures are logged and raised rather than silently treating a failed visual extraction as successful.
- **Embedding retries:** failed embedding calls are retried, with delays based on retry information where available and exponential backoff otherwise.
- **Embedding rate control:** an approximate rolling token budget is used to limit embedding requests.
- **Embedding failure simulation:** setting `KLARIXA_SIMULATE_EMBEDDING_FAILURE=1` causes embedding generation to raise a simulated failure. This supports failure-path testing.
- **Manifest writes:** a temporary JSON file is replaced into the final manifest path to reduce the risk of leaving a partially written manifest.
- **Answer parsing:** model output is parsed as JSON, with a fallback for JSON wrapped in Markdown fences or surrounded by extra text.
- **Citation validation:** the engine only accepts source pages that were actually retrieved.
- **Abstention:** missing manifests, missing retrieval results, invalid model output, insufficient evidence and invalid citations lead to an insufficient-evidence response.
- **Diagnostic logging:** ingestion stages, page selection, embedding retries, retrieval results, citation validation and processing durations are logged.

The health endpoint reports API status and whether the engine has been initialized. It does not independently verify the availability of every external model or database dependency.

## 8. Observability and Performance

The ingestion pipeline measures the duration of:
- PDF validation.
- Page extraction and visual analysis.
- Embedding generation.
- ChromaDB insertion.
- Manifest saving.

It also reports total processing duration, page count, pages sent for visual analysis and pages skipped.

Question answering reports total latency. Diagnostic logs expose the detected question number, retrieved page numbers, model evidence status and final validated source pages.

### Observed large-document test

In the measured 50-page reliability test, the latest recorded run took approximately **634.75 seconds (10 minutes 35 seconds)**. The run sent 45 pages to Gemini Vision and skipped visual analysis for 5 pages. Embedding generation took approximately 321.38 seconds and extraction approximately 312.67 seconds.

This is an observed test result, not a guaranteed processing time. API rate limits, model response times, document complexity and network conditions can change the result. Large PDFs therefore remain a latency limitation.

## 9. Key Design Decisions and Trade-offs

| Decision | Benefit | Trade-off or limitation |
|---|---|---|
| One vector per PDF page | Preserves page-level retrieval and citations | A page may contain multiple unrelated topics or a large amount of content |
| Selective visual analysis | Avoids sending every page image to the vision model | Detection heuristics can miss visual content or analyze pages unnecessarily |
| Store full extracted records in JSON manifests | Makes it possible to restore page text and visual output after vector retrieval | Manifest and vector database must remain consistent |
| Use ChromaDB metadata filtering by document ID | Separates evidence across uploaded PDFs | Correctness depends on every stored record having the right metadata |
| Combine exact lookup with semantic retrieval | Helps locate numbered problem statements and conceptually relevant pages | Exact lookup depends on recognizable question-number formatting |
| Keep conversation history by document and session | Supports contextual follow-up questions | In-memory history is lost when the backend restarts |
| Ask the model for structured JSON | Makes responses easier for the API and frontend to process | Model output can still be malformed or incomplete |
| Validate model-provided source pages | Prevents citations to pages that were not retrieved | A retrieved page can still be insufficient to support a particular claim |
| Use a second model call for mathematical review | Adds an independent review step | Adds latency and is not a formal proof or deterministic calculation |
| Batch embeddings with local rate limiting and retries | Helps manage API limits and transient failures | Token estimates are approximate and waiting can make ingestion slow |

## 10. Known Limitations

1. **Long-document latency:** visual extraction and embedding generation can take several minutes for large PDFs. The measured 50-page run took approximately 10 minutes and 35 seconds.
2. **Retrieval coverage:** semantic retrieval uses a bounded number of results per query. Broad questions requiring evidence spread across many pages may not retrieve all relevant pages.
3. **Visual detection heuristics:** page selection is based on text length, image presence and vector drawing characteristics. These rules are not a guarantee that every chart, table or diagram will be detected.
4. **Scanned-content retrieval:** visual extraction may successfully identify content that semantic retrieval later fails to retrieve for a particular wording of the question.
5. **Table structure:** extracted table information may be represented as text or model-generated descriptions; merged cells and complex multi-level headers may not retain their original visual structure.
6. **Session persistence:** conversation history is held in process memory and is lost on backend restart.
7. **Manifest/vector consistency:** the manifest and ChromaDB are separate stores. A failure between updates can leave them inconsistent. The API's document deletion path also removes the manifest before deleting ChromaDB records, so a vector-deletion failure can leave orphaned vectors.
8. **Approximate token accounting:** the embedding token budget uses a character-based estimate and may differ from actual provider token accounting.
9. **LLM-based mathematical review:** the review model can miss errors or incorrectly flag correct reasoning. It should be treated as an additional check, not a guarantee.
10. **Cost visibility:** the current implementation records processing time and operational stages but does not calculate an exact monetary cost per document or question.
11. **Single-process session state:** in-memory session history is not shared across multiple backend workers or instances.
12. **No password-based PDF processing:** password-protected PDFs are explicitly rejected.

## 11. Security and Configuration Notes

- Keep Gemini API credentials in environment variables or a local `.env` file.
- Do not commit `.env`, API keys or other secrets to source control.
- Use `.env.example` to document required configuration variable names without including real credentials.
- Uploaded PDFs and extracted manifests contain user-provided document data. Their storage location and retention should be considered when deploying the application.
- The current implementation uses generated document IDs, but production deployment would also require appropriate authentication, authorization, upload-size limits and operational access controls.

## 12. Running the Application

From the project root, install dependencies using the project's `uv` configuration and start the backend:

```bash
uv sync
uv run uvicorn app.main:app --reload
```

In a separate terminal, start the Streamlit frontend:

```bash
uv run streamlit run streamlit_app.py
```

The frontend's default API address is `http://localhost:8000`. The API exposes:
- `GET /health` – service health and engine initialization status.
- `POST /documents` – upload and ingest a PDF.
- `POST /questions` – ask a question about an ingested document.
- `DELETE /documents/{doc_id}` – delete a document's stored data.

## 13. Summary

Klarixa uses a page-oriented multimodal retrieval architecture. PyMuPDF extracts text and inspects PDF pages, Gemini Vision analyzes selected visual pages, Gemini embeddings represent page evidence as vectors, and ChromaDB retrieves relevant pages. The Gemini language model generates answers from retrieved evidence, while the engine validates cited page numbers and abstains when sufficient evidence is unavailable.

The architecture prioritizes page-level evidence, document isolation and support for mixed text-and-visual PDFs. Its main current trade-offs are large-document processing latency, heuristic visual-page detection, bounded semantic retrieval, in-memory session history and the consistency requirements of maintaining both JSON manifests and ChromaDB records.
