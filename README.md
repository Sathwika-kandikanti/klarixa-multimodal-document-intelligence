# Klarixa — Multimodal Document Intelligence Engine

This implementation adapts the uploaded NCERT RAG project into a general PDF document QA service. It keeps the strongest reusable ideas (Gemini, Chroma, page-aware content, visual analysis) and adds an API, page-level multimodal evidence, structured chart/table extraction, cross-page retrieval, numerical reasoning instructions, and an evidence/abstention response contract.

## Architecture

1. `POST /documents`: stores a PDF and processes each page.
2. PyMuPDF extracts text in reading order and renders the entire page. Full-page rendering captures embedded images and vector-drawn charts/diagrams together.
3. Gemini Vision returns structured JSON for tables, charts, visual labels/relationships and page summary. Unreadable values must be null, not guessed.
4. Page-level evidence records are embedded and indexed in Chroma with document ID and page metadata.
5. `POST /questions`: retrieves relevant pages for that document, supplies evidence to Gemini for grounded reasoning, and validates that cited pages were actually retrieved.
6. The response contains answer, source pages, evidence locators, evidence status and latency.

## Setup (Windows / PowerShell)

```powershell
uv sync
Copy-Item .env.example .env
# Edit .env and add GOOGLE_API_KEY
uv run uvicorn app.main:app --reload
```

In another terminal:

```powershell
uv run streamlit run streamlit_app.py
```

API docs: http://localhost:8000/docs

## REST API

### Upload
`POST /documents` as multipart form-data with field `file` (PDF). Response includes `doc_id` and page count.

### Ask
`POST /questions`

```json
{"doc_id":"ID_FROM_UPLOAD","question":"Which quarter had the highest revenue?","top_k":8}
```

Response contract:

```json
{
  "answer":"Q4, with revenue of INR 24 lakhs.",
  "evidence_status":"sufficient",
  "source_pages":[7],
  "evidence":[{"page":7,"type":"chart","quote_or_observation":"Q4 bar labelled 24 lakhs","region_or_locator":"Figure on page 7"}],
  "reasoning":"Q4 is greater than the other labelled quarters.",
  "latency_seconds":1.23
}
```

## Evaluation
Use `evaluation/test_questions_template.json` to create a gold set from at least one complex PDF. Fill expected answers/pages/evidence, run each question, then fill actual outputs and pass/fail. The template covers text, tables, charts, calculations, diagrams, scanned pages, cross-page reasoning, ambiguity and abstention. Do not claim a pass until manually checking the cited source evidence.

## Reused from the uploaded NCERT project

- Gemini chat and embedding approach.
- Chroma vector storage.
- PyMuPDF extraction and page-aware indexing concept.
- Gemini vision analysis (extended from short captions to structured page observations).

The original project is retained under `ncert_rag_original/` for reference. The new API implementation is under `app/`.

## Important limitations / honest engineering notes

- The current first version analyses a rendered full page with Gemini Vision. It is not a deterministic table parser; complex merged cells and very dense charts can still be misread. Validate values against the original page.
- Page-level indexing preserves evidence context but can be less precise than region-level indexing. A production extension should crop individual detected tables/charts and store bounding boxes.
- The current abstention mechanism combines retrieval relevance with model-declared sufficiency and citation-page validation. It is not a formal proof of entailment; add a separate verifier and calibrated thresholds after evaluation.
- Multi-page tables are not yet stitched into a canonical table object. Page evidence is retrieved together and can be reasoned over, but explicit table continuation detection is a future improvement.
- Scanned PDFs are processed through the rendered page vision path. A dedicated OCR fallback (Tesseract/Docling) should be added for low-resolution scans or when vision extraction fails.
- Observability currently returns processing/answer latency. Token-based cost accounting and persistent structured logs should be added for deployment.
- Secure production deployment needs authentication, file-size/page limits, malware scanning, retention controls and background jobs.
- PyMuPDF is AGPL-3.0; review licensing before commercial distribution.

## Tests

```powershell
uv run python -m compileall app
```

The app needs a valid Gemini API key and network access for ingestion and QA. No claim of passing the 20-question evaluation is made until you run it on representative PDFs.
