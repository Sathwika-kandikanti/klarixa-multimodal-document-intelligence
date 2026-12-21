
"""
Klarixa - Multimodal Document Intelligence

Features:
- PDF text and visual extraction
- Scanned PDF visual analysis
- Page-aware ChromaDB retrieval
- Gemini embedding rate limiting and retries
- Simulated embedding API failures
- Document-isolated vector storage
- Exact numbered-question lookup
- Context-aware follow-up questions
- Mathematical reasoning and review
- Source-grounded page citations
- PDF validation and failure handling
- Diagnostic logging and processing latency
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import time
import uuid

from collections import deque
from pathlib import Path
from typing import Any

import pymupdf

from app.config import DATA_DIR, CHROMA_DIR, MODEL, EMBED_MODEL


SYSTEM = """
You are Klarixa, a multimodal document intelligence assistant.

Answer questions using the uploaded PDF and relevant conversation
history.

GROUNDING RULES:

1. Use PDF evidence for document facts, numbers and definitions.
2. You may use mathematical knowledge to solve problems explicitly
   present in the PDF.
3. The PDF does not need to contain the final solution.
4. Never invent document facts or problem statements.
5. If a question is unrelated to the document, return insufficient
   evidence.
6. Use conversation history for genuine follow-up questions.
7. Distinguish document evidence from your own reasoning.

MATHEMATICAL RULES:

1. Show calculations step by step.
2. Check arithmetic carefully.
3. For continued fractions, use the Euclidean algorithm.
4. Verify finite continued fractions backwards.
5. Do not invent irrational continued fraction expansions.

CITATION RULES:

1. Cite only supplied PDF page numbers.
2. Use 1-based page numbering.
3. Cite the pages that support the answer.
4. Do not invent quotations.

Return JSON only:

{
    "answer": "Your answer",
    "evidence_status": "sufficient",
    "source_pages": [2],
    "reasoning": "Why the evidence supports the answer."
}

For insufficient evidence:

{
    "answer": null,
    "evidence_status": "insufficient",
    "source_pages": [],
    "reasoning": "Explain what information is missing."
}
"""


class DocumentEngine:

    def __init__(self):

        from langchain_google_genai import (
            ChatGoogleGenerativeAI,
            GoogleGenerativeAIEmbeddings
        )

        from langchain_chroma import Chroma

        print(f"Initialising Gemini model: {MODEL}")
        print(f"Initialising embedding model: {EMBED_MODEL}")

        self.llm = ChatGoogleGenerativeAI(
            model=MODEL,
            temperature=0
        )

        self.embeddings = GoogleGenerativeAIEmbeddings(
            model=EMBED_MODEL
        )

        self.vs = Chroma(
            collection_name="klarixa_documents",
            persist_directory=str(CHROMA_DIR),
            embedding_function=self.embeddings
        )

        # Session memory is isolated by document and session.
        self.sessions: dict[
            tuple[str, str],
            list[dict]
        ] = {}

        # Conservative local embedding quota configuration.
        # Gemini's actual quota is enforced by Google.
        self.embedding_token_budget = 20000
        self.embedding_window_seconds = 60.5

        print("DocumentEngine initialised successfully.")

    # ==================================================
    # JSON PARSING
    # ==================================================

    @staticmethod
    def _parse_json(raw: Any) -> dict:

        if isinstance(raw, list):

            parts = []

            for item in raw:

                if isinstance(item, dict):
                    parts.append(item.get("text", ""))
                else:
                    parts.append(str(item))

            raw = " ".join(parts)

        if not isinstance(raw, str):
            raw = str(raw)

        raw = raw.strip()

        raw = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            raw,
            flags=re.IGNORECASE
        ).strip()

        try:

            parsed = json.loads(raw)

            if isinstance(parsed, dict):
                return parsed

        except json.JSONDecodeError:
            pass

        match = re.search(
            r"\{.*\}",
            raw,
            re.DOTALL
        )

        if match:

            try:

                parsed = json.loads(match.group())

                if isinstance(parsed, dict):
                    return parsed

            except json.JSONDecodeError:
                pass

        return {
            "answer": None,
            "evidence_status": "insufficient",
            "source_pages": [],
            "reasoning": "Invalid model response."
        }

    # ==================================================
    # VISUAL EXTRACTION
    # ==================================================

    def _visual_extract(
        self,
        png: bytes,
        page_num: int
    ) -> dict:

        from langchain_core.messages import HumanMessage

        prompt = f"""
Analyse PDF page {page_num}.

Extract information useful for document question answering.

Return JSON with:

- page_summary
- tables
- charts
- visuals
- visible_text_not_in_text_layer

Preserve exact numbers, mathematical expressions and units.

For scanned pages, read visible text carefully.

Do not guess unreadable values.
Use null for unreadable information.
"""

        image_data = base64.b64encode(png).decode("utf-8")

        message = HumanMessage(
            content=[
                {
                    "type": "text",
                    "text": prompt
                },
                {
                    "type": "image_url",
                    "image_url": (
                        f"data:image/png;base64,{image_data}"
                    )
                }
            ]
        )

        try:

            response = self.llm.invoke([message])

            return self._parse_json(response.content)

        except Exception as e:

            print(
                f"Visual extraction failed on page "
                f"{page_num}: {repr(e)}"
            )

            raise RuntimeError(
                f"Visual extraction failed on page "
                f"{page_num}: {str(e)}"
            ) from e

    # ==================================================
    # EMBEDDING TOKEN ESTIMATION
    # ==================================================

    @staticmethod
    def _estimate_tokens(text: str) -> int:

        # Conservative character-based estimate.
        # This is not an exact Gemini tokenizer.
        return max(
            1,
            math.ceil(len(text) / 3)
        )

    # ==================================================
    # RETRY DELAY EXTRACTION
    # ==================================================

    @staticmethod
    def _get_retry_delay(error: Exception) -> float | None:

        error_text = str(error)

        patterns = [
            r"retryDelay['\"]?\s*:\s*['\"]?"
            r"(\d+(?:\.\d+)?)s",

            r"retry in\s+(\d+(?:\.\d+)?)s",

            r"retry after\s+(\d+(?:\.\d+)?)s"
        ]

        for pattern in patterns:

            match = re.search(
                pattern,
                error_text,
                re.IGNORECASE
            )

            if match:
                return float(match.group(1))

        return None

    # ==================================================
    # EMBEDDING GENERATION WITH RATE LIMITING
    # ==================================================

    def _generate_embeddings(
        self,
        texts: list[str],
        batch_size: int = 1,
        max_retries: int = 5
    ) -> list[list[float]]:

        all_embeddings = []

        # Only one environment variable controls simulation.
        if os.getenv(
            "KLARIXA_SIMULATE_EMBEDDING_FAILURE", ""
        ).strip() == "1":

            raise RuntimeError(
                "SIMULATED EMBEDDING API FAILURE"
            )

        usage_window = deque()

        if batch_size < 1:
            raise ValueError(
                "Embedding batch size must be at least 1."
            )

        print(
            f"Starting embedding generation for "
            f"{len(texts)} documents."
        )

        print(
            f"Local token budget: {self.embedding_token_budget} "
            f"estimated tokens per "
            f"{self.embedding_window_seconds} seconds."
        )

        for start in range(0, len(texts), batch_size):

            batch = texts[start:start + batch_size]

            estimated_tokens = sum(
                self._estimate_tokens(text)
                for text in batch
            )

            if estimated_tokens > self.embedding_token_budget:

                raise RuntimeError(
                    "An embedding batch exceeds the configured "
                    "local token budget."
                )

            # Rolling-window token budget.
            while True:

                now = time.monotonic()

                while (
                    usage_window
                    and now - usage_window[0][0]
                    >= self.embedding_window_seconds
                ):

                    usage_window.popleft()

                tokens_used = sum(
                    item[1]
                    for item in usage_window
                )

                if (
                    tokens_used + estimated_tokens
                    <= self.embedding_token_budget
                ):

                    break

                oldest_timestamp = usage_window[0][0]

                wait_seconds = max(
                    1,
                    self.embedding_window_seconds
                    - (now - oldest_timestamp) + 1
                )

                print(
                    f"Embedding quota reached. "
                    f"Waiting {wait_seconds:.1f}s."
                )

                time.sleep(wait_seconds)

            batch_embeddings = None

            for attempt in range(1, max_retries + 1):

                try:

                    print(
                        f"Embedding documents "
                        f"{start + 1}-{start + len(batch)}, "
                        f"attempt {attempt}/{max_retries}"
                    )

                    batch_embeddings = (
                        self.embeddings.embed_documents(batch)
                    )

                    if len(batch_embeddings) != len(batch):

                        raise RuntimeError(
                            "Embedding count does not match "
                            "input text count."
                        )

                    usage_window.append(
                        (time.monotonic(), estimated_tokens)
                    )

                    print(
                        f"Embedding batch successful. "
                        f"Estimated tokens: {estimated_tokens}"
                    )

                    break

                except Exception as e:

                    print(
                        f"Embedding attempt {attempt} failed: "
                        f"{repr(e)}"
                    )

                    if attempt == max_retries:

                        raise RuntimeError(
                            f"Gemini embedding generation failed "
                            f"after {max_retries} attempts: {e}"
                        ) from e

                    retry_delay = self._get_retry_delay(e)

                    error_text = str(e).upper()

                    if retry_delay is not None:

                        wait_seconds = retry_delay + 5

                    elif (
                        "429" in error_text
                        or "RESOURCE_EXHAUSTED" in error_text
                    ):

                        wait_seconds = 65

                    else:

                        wait_seconds = min(
                            2 ** attempt,
                            30
                        )

                    print(
                        f"Retrying in {wait_seconds:.1f} seconds."
                    )

                    time.sleep(wait_seconds)

            if batch_embeddings is None:

                raise RuntimeError(
                    "Embedding generation returned no results."
                )

            all_embeddings.extend(batch_embeddings)

        if len(all_embeddings) != len(texts):

            raise RuntimeError(
                "Some page embeddings are missing."
            )

        print(
            f"Embedding generation completed: "
            f"{len(all_embeddings)} vectors."
        )

        return all_embeddings

    # ==================================================
    # PDF VALIDATION
    # ==================================================

    @staticmethod
    def _validate_pdf(pdf_path: Path) -> None:

        if not pdf_path.exists():

            raise FileNotFoundError(
                f"PDF not found: {pdf_path}"
            )

        if pdf_path.stat().st_size == 0:

            raise ValueError(
                "The uploaded PDF file is empty."
            )

        try:

            with pymupdf.open(pdf_path) as pdf:

                if pdf.needs_pass:

                    raise ValueError(
                        "This PDF is password-protected. "
                        "Password-protected PDFs are not "
                        "currently supported."
                    )

                if len(pdf) == 0:

                    raise ValueError(
                        "The PDF contains no pages."
                    )

                usable_pages = 0

                for page in pdf:

                    text = page.get_text(
                        "text",
                        sort=True
                    ).strip()

                    images = page.get_images(full=True)

                    drawings = page.get_drawings()

                    if text or images or drawings:
                        usable_pages += 1

                if usable_pages == 0:

                    raise ValueError(
                        "The PDF contains no usable text, "
                        "images or drawings."
                    )

        except ValueError:
            raise

        except Exception as e:

            raise ValueError(
                f"The uploaded file is not a valid readable PDF: {e}"
            ) from e

    # ==================================================
    # PDF INGESTION
    # ==================================================

    def ingest(
        self,
        pdf_path: str,
        doc_id: str | None = None
    ) -> dict:

        started = time.perf_counter()

        doc_id = doc_id or str(uuid.uuid4())

        pdf_path = Path(pdf_path)

        doc_name = pdf_path.name

        print(f"\nStarting ingestion: {doc_name}")

        # STEP 1: VALIDATE PDF

        self._validate_pdf(pdf_path)

        records = []
        texts = []
        ids = []
        metadatas = []

        # STEP 2: EXTRACT TEXT AND VISUAL EVIDENCE

        try:

            with pymupdf.open(pdf_path) as pdf:

                total_pages = len(pdf)

                for index, page in enumerate(pdf):

                    page_no = index + 1

                    print(
                        f"Processing page "
                        f"{page_no}/{total_pages}"
                    )

                    page_text = page.get_text(
                        "text",
                        sort=True
                    ).strip()

                    pix = page.get_pixmap(
                        matrix=pymupdf.Matrix(1.5, 1.5),
                        alpha=False
                    )

                    png = pix.tobytes("png")

                    visual = self._visual_extract(
                        png,
                        page_no
                    )

                    # Full content is retained in the manifest.
                    records.append({
                        "page": page_no,
                        "text": page_text,
                        "visual": visual
                    })

                    content = (
                        f"DOCUMENT: {doc_name}\n"
                        f"PAGE: {page_no}\n"
                        f"TEXT:\n{page_text}\n"
                        f"VISUAL_ANALYSIS:\n"
                        f"{json.dumps(visual, ensure_ascii=False)}"
                    )

                    # Prevent a single unusually large page
                    # from exceeding the local embedding budget.
                    # Full content remains in the manifest.
                    max_embedding_chars = 45000

                    if len(content) > max_embedding_chars:

                        print(
                            f"Page {page_no} embedding content "
                            f"truncated from {len(content)} "
                            f"to {max_embedding_chars} characters."
                        )

                        content = content[:max_embedding_chars]

                    texts.append(content)

                    ids.append(
                        f"{doc_id}:page:{page_no}"
                    )

                    metadatas.append({
                        "doc_id": doc_id,
                        "doc_name": doc_name,
                        "page": page_no,
                        "kind": "page_evidence"
                    })

                    print(
                        f"Page {page_no} extraction completed."
                    )

        except Exception as e:

            print(
                "PDF extraction failed:",
                repr(e)
            )

            raise RuntimeError(
                f"PDF processing failed during extraction: {e}"
            ) from e

        if not texts:

            raise ValueError(
                "No PDF page content was extracted."
            )

        # STEP 3: GENERATE EMBEDDINGS

        print(
            f"Generating embeddings for {len(texts)} pages..."
        )

        embeddings_list = self._generate_embeddings(
            texts=texts,
            batch_size=1,
            max_retries=5
        )

        print(
            f"Generated {len(embeddings_list)} embeddings."
        )

        # STEP 4: INSERT INTO CHROMADB

        DATA_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        print("Checking existing document vectors...")

        existing_result = self.vs.get(
            where={"doc_id": doc_id},
            include=["metadatas"]
        )

        existing_ids = set(
            existing_result.get("ids", [])
        )

        current_ids = set(ids)

        print(
            f"Existing vectors: {len(existing_ids)}"
        )

        print(
            f"New vectors: {len(current_ids)}"
        )

        print("Inserting embeddings into ChromaDB...")

        try:

            self.vs._collection.upsert(
                ids=ids,
                embeddings=embeddings_list,
                documents=texts,
                metadatas=metadatas
            )

        except Exception as e:

            print(
                "ChromaDB insertion failed:",
                repr(e)
            )

            raise RuntimeError(
                f"Could not insert embeddings into ChromaDB: {e}"
            ) from e

        print("ChromaDB insertion successful.")

        # STEP 5: SAVE MANIFEST

        processing_seconds = round(
            time.perf_counter() - started,
            3
        )

        manifest = {
            "doc_id": doc_id,
            "filename": doc_name,
            "pages": len(records),
            "records": records,
            "processing_seconds": processing_seconds
        }

        manifest_path = DATA_DIR / f"{doc_id}.json"

        temporary_manifest = DATA_DIR / (
            f"{doc_id}.tmp.json"
        )

        try:

            temporary_manifest.write_text(
                json.dumps(
                    manifest,
                    ensure_ascii=False,
                    indent=2
                ),
                encoding="utf-8"
            )

            # Atomic manifest replacement.
            temporary_manifest.replace(manifest_path)

        except Exception as e:

            print(
                "Manifest writing failed:",
                repr(e)
            )

            # Do not report successful ingestion if the
            # manifest could not be saved.
            #
            # Existing vectors are preserved. The new vectors
            # may remain in ChromaDB and can be overwritten
            # during a later retry using the same doc_id.
            raise RuntimeError(
                f"Could not save document manifest: {e}"
            ) from e

        # Remove outdated page vectors only after both
        # insertion and manifest writing have succeeded.
        stale_ids = list(
            existing_ids - current_ids
        )

        if stale_ids:

            print(
                f"Removing {len(stale_ids)} outdated vectors."
            )

            self.vs.delete(
                ids=stale_ids
            )

        self.clear_document_sessions(doc_id)

        processing_seconds = round(
            time.perf_counter() - started,
            3
        )

        print(
            f"Ingestion completed: {len(records)} pages"
        )

        print(
            f"Processing time: {processing_seconds} seconds"
        )

        return {
            "doc_id": doc_id,
            "filename": doc_name,
            "pages": len(records),
            "processing_seconds": processing_seconds
        }

    # ==================================================
    # MANIFEST
    # ==================================================

    def _load_manifest(
        self,
        doc_id: str
    ) -> dict | None:

        path = DATA_DIR / f"{doc_id}.json"

        if not path.exists():
            return None

        try:

            return json.loads(
                path.read_text(encoding="utf-8")
            )

        except Exception as e:

            print(
                f"Manifest loading failed: {repr(e)}"
            )

            return None

    # ==================================================
    # QUESTION NUMBER DETECTION
    # ==================================================

    @staticmethod
    def _extract_question_number(
        text: str
    ) -> int | None:

        patterns = [
            r"\bquestion\s*(?:no\.?\s*)?(\d+)\b",
            r"\bq\.?\s*(\d+)\b",
            r"\bsolve\s+(?:the\s+)?(?:problem\s+)?(\d+)\b"
        ]

        for pattern in patterns:

            match = re.search(
                pattern,
                text,
                re.IGNORECASE
            )

            if match:
                return int(match.group(1))

        return None

    # ==================================================
    # EXACT QUESTION LOOKUP
    # ==================================================

    def _get_question_page(
        self,
        doc_id: str,
        question_number: int
    ) -> dict | None:

        manifest = self._load_manifest(doc_id)

        if not manifest:

            print(
                "Exact lookup: manifest missing."
            )

            return None

        patterns = [
            re.compile(
                rf"^\s*(?:question\s*)?{question_number}"
                rf"\s*[\.\):\-]",
                re.IGNORECASE | re.MULTILINE
            ),
            re.compile(
                rf"\bq\.?\s*{question_number}"
                rf"\s*[\.\):\-]",
                re.IGNORECASE
            )
        ]

        for record in manifest.get("records", []):

            page_text = record.get("text", "")

            visual = record.get("visual", {})

            visual_text = json.dumps(
                visual,
                ensure_ascii=False
            )

            matched = any(
                pattern.search(page_text)
                for pattern in patterns
            )

            visual_matched = any(
                pattern.search(visual_text)
                for pattern in patterns
            )

            if matched or visual_matched:

                print(
                    f"Exact question {question_number} "
                    f"found on page {record['page']}"
                )

                return {
                    "page": int(record["page"]),
                    "document": manifest.get("filename"),
                    "content": page_text,
                    "visual": visual,
                    "retrieval_score": 1.0,
                    "exact_question_match": True
                }

        print(
            f"Exact question {question_number} not found."
        )

        return None

    # ==================================================
    # QUESTION BLOCK EXTRACTION
    # ==================================================

    @staticmethod
    def _extract_question_block(
        text: str,
        question_number: int
    ) -> str | None:

        start_pattern = re.compile(
            rf"^\s*(?:question\s*)?{question_number}"
            rf"\s*[\.\):\-]",
            re.IGNORECASE | re.MULTILINE
        )

        match = start_pattern.search(text)

        if not match:
            return None

        start = match.start()

        next_pattern = re.compile(
            r"^\s*(?:question\s*)?\d+\s*[\.\):\-]",
            re.IGNORECASE | re.MULTILINE
        )

        next_match = next_pattern.search(
            text,
            match.end()
        )

        end = (
            next_match.start()
            if next_match
            else len(text)
        )

        return text[start:end].strip()[:2500]

    # ==================================================
    # CONVERSATION MEMORY
    # ==================================================

    def _get_session_history(
        self,
        doc_id: str,
        session_id: str | None
    ):

        session_id = session_id or str(uuid.uuid4())

        key = (
            doc_id,
            session_id
        )

        history = self.sessions.setdefault(
            key,
            []
        )

        return key, history

    def clear_session(
        self,
        doc_id: str,
        session_id: str
    ) -> None:

        self.sessions.pop(
            (doc_id, session_id),
            None
        )

    def clear_document_sessions(
        self,
        doc_id: str
    ) -> None:

        for key in list(self.sessions.keys()):

            if key[0] == doc_id:
                self.sessions.pop(key, None)

    def _get_contextual_question(
        self,
        question: str,
        history: list[dict]
    ) -> str:

        if not history:
            return question

        previous = history[-6:]

        return f"""
CURRENT QUESTION:
{question}

PREVIOUS CONVERSATION:
{json.dumps(previous, ensure_ascii=False)}

Interpret the current question using the conversation.

Resolve references such as:
- it
- that
- the first quotient
- that step
- the previous answer

Do not answer an earlier question unless the current
question refers to it.

Use this interpretation to search the PDF.
"""

    # ==================================================
    # EVIDENCE EXTRACTION
    # ==================================================

    @staticmethod
    def _make_text_excerpt(
        text: str,
        question: str,
        question_number: int | None = None
    ) -> str:

        if not text:
            return ""

        if question_number is not None:

            block = DocumentEngine._extract_question_block(
                text,
                question_number
            )

            if block:
                return block

        lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip()
        ]

        if not lines:
            return ""

        terms = {
            term.lower()
            for term in re.findall(
                r"[A-Za-z0-9]+",
                question
            )
            if len(term) > 2
        }

        scored = []

        for index, line in enumerate(lines):

            score = sum(
                1
                for term in terms
                if term in line.lower()
            )

            if score > 0:
                scored.append((score, index))

        if not scored:
            return "\n".join(lines[:8])[:1000]

        scored.sort(
            key=lambda item: item[0],
            reverse=True
        )

        indices = set()

        for _, index in scored[:5]:

            indices.add(index)

            if index > 0:
                indices.add(index - 1)

            if index + 1 < len(lines):
                indices.add(index + 1)

        return "\n".join(
            lines[index]
            for index in sorted(indices)
        )[:1500]

    def _build_supporting_evidence(
        self,
        pages: list[int],
        retrieved: dict,
        question: str,
        question_number: int | None
    ) -> list[dict]:

        evidence = []

        for page_no in pages:

            item = retrieved.get(page_no)

            if not item:
                continue

            excerpt = self._make_text_excerpt(
                item.get("content", ""),
                question,
                question_number
            )

            if excerpt:

                evidence.append({
                    "page": page_no,
                    "type": "text",
                    "quote_or_observation": excerpt,
                    "region_or_locator": (
                        f"PDF page {page_no}, extracted text"
                    )
                })

            visual = item.get("visual", {})

            if visual:

                evidence.append({
                    "page": page_no,
                    "type": "visual_analysis",
                    "quote_or_observation": json.dumps(
                        visual,
                        ensure_ascii=False
                    )[:1200],
                    "region_or_locator": (
                        f"PDF page {page_no}, visual analysis"
                    )
                })

        return evidence

    # ==================================================
    # MATHEMATICAL REVIEW
    # ==================================================

    def _review_mathematical_answer(
        self,
        question: str,
        answer: str,
        evidence: list[dict]
    ) -> dict:

        from langchain_core.messages import HumanMessage

        prompt = f"""
Review this mathematical answer.

QUESTION:
{question}

DOCUMENT EVIDENCE:
{json.dumps(evidence, ensure_ascii=False)}

PROPOSED ANSWER:
{answer}

Check:
1. Arithmetic.
2. Logical steps.
3. Continued fraction calculations.
4. Final numerical values.
5. Whether different representations represent
   the same number.

Do not approve an unverified result.

Return JSON only:

{{
    "is_correct": true,
    "issues": [],
    "corrected_answer": null,
    "confidence": "high"
}}

If you cannot verify it, return false and low confidence.
"""

        try:

            response = self.llm.invoke([
                HumanMessage(content=prompt)
            ])

            return self._parse_json(response.content)

        except Exception as e:

            print(
                "Mathematical review failed:",
                repr(e)
            )

            return {
                "is_correct": False,
                "issues": ["Review failed."],
                "corrected_answer": None,
                "confidence": "low"
            }

    # ==================================================
    # QUESTION ANSWERING
    # ==================================================

    def ask(
        self,
        doc_id: str,
        question: str,
        k: int = 8,
        session_id: str | None = None
    ) -> dict:

        from langchain_core.messages import (
            SystemMessage,
            HumanMessage
        )

        started = time.perf_counter()

        print("\n========== KLARIXA DEBUG ==========")
        print("Question:", question)
        print("Document ID:", doc_id)

        session_key, history = self._get_session_history(
            doc_id,
            session_id
        )

        manifest = self._load_manifest(doc_id)

        if not manifest:

            print("ERROR: Manifest not found.")

            return {
                "answer": None,
                "evidence_status": "insufficient",
                "source_pages": [],
                "evidence": [],
                "reasoning": (
                    "The document manifest could not be found."
                ),
                "latency_seconds": round(
                    time.perf_counter() - started,
                    3
                )
            }

        print("Manifest found:", True)
        print("Total pages:", manifest.get("pages"))

        contextual_question = self._get_contextual_question(
            question,
            history
        )

        question_number = self._extract_question_number(
            question
        )

        # Inherit a question number for genuine follow-ups.
        if question_number is None and history:

            follow_up = bool(
                re.search(
                    r"\b(it|that|this|first|second|previous|"
                    r"above|why|how|explain|elaborate|"
                    r"quotient|remainder)\b",
                    question,
                    re.IGNORECASE
                )
            )

            if follow_up:

                for previous in reversed(history):

                    previous_number = (
                        self._extract_question_number(
                            previous.get("question", "")
                        )
                    )

                    if previous_number is not None:
                        question_number = previous_number
                        break

        print(
            "Detected question number:",
            question_number
        )

        retrieved = {}

        # A. EXACT QUESTION LOOKUP

        if question_number is not None:

            exact_page = self._get_question_page(
                doc_id,
                question_number
            )

            print(
                "Exact page found:",
                exact_page is not None
            )

            if exact_page:

                retrieved[exact_page["page"]] = exact_page

        # B. SEMANTIC RETRIEVAL

        queries = [
            question,
            contextual_question
        ]

        if question_number is not None:

            queries.extend([
                f"Question {question_number}",
                f"Question {question_number} problem statement"
            ])

        for query in dict.fromkeys(queries):

            try:

                hits = (
                    self.vs.similarity_search_with_relevance_scores(
                        query,
                        k=k,
                        filter={"doc_id": doc_id}
                    )
                )

                for document, score in hits:

                    page = document.metadata.get("page")

                    if page is None:
                        continue

                    page = int(page)

                    if (
                        page not in retrieved
                        or score > retrieved[page]["retrieval_score"]
                    ):

                        retrieved[page] = {
                            "page": page,
                            "document": document.metadata.get(
                                "doc_name"
                            ),
                            "content": document.page_content,
                            "visual": {},
                            "retrieval_score": float(score),
                            "exact_question_match": False
                        }

            except Exception as e:

                print(
                    "Semantic retrieval failed:",
                    repr(e)
                )

        # C. RESTORE FULL MANIFEST DATA

        manifest_records = {
            int(record["page"]): record
            for record in manifest.get("records", [])
        }

        for page_no, item in retrieved.items():

            record = manifest_records.get(page_no)

            if record:

                item["content"] = record.get(
                    "text",
                    item.get("content", "")
                )

                item["visual"] = record.get(
                    "visual",
                    {}
                )

        print(
            "Retrieved page numbers:",
            sorted(retrieved.keys())
        )

        # D. BUILD MODEL EVIDENCE

        evidence_for_model = sorted(
            retrieved.values(),
            key=lambda item: (
                not item.get("exact_question_match", False),
                item["page"]
            )
        )

        if not evidence_for_model:

            print("ERROR: No pages retrieved.")

            return {
                "answer": None,
                "evidence_status": "insufficient",
                "source_pages": [],
                "evidence": [],
                "reasoning": (
                    "No relevant pages could be retrieved."
                ),
                "latency_seconds": round(
                    time.perf_counter() - started,
                    3
                )
            }

        # E. GENERATE ANSWER

        prompt = f"""
CURRENT USER QUESTION:
{question}

CONTEXTUAL INTERPRETATION:
{contextual_question}

PREVIOUS CONVERSATION:
{json.dumps(history[-6:], ensure_ascii=False)}

RETRIEVED PDF PAGES:
{json.dumps(evidence_for_model, ensure_ascii=False)}

IMPORTANT:

If an exact numbered question is included in the evidence,
treat that problem statement as sufficient context to solve it.

Do not require the PDF to contain the solution.

For mathematical problems:
- Explain each step.
- Show calculations.
- Verify the final result.
- Do not invent missing values.

If the problem statement itself cannot be identified,
return insufficient evidence.

Cite the page containing the problem statement.

Return JSON only:
- answer
- evidence_status
- source_pages
- reasoning
"""

        try:

            response = self.llm.invoke([
                SystemMessage(content=SYSTEM),
                HumanMessage(content=prompt)
            ])

            result = self._parse_json(
                response.content
            )

        except Exception as e:

            print(
                "Gemini answer generation failed:",
                repr(e)
            )

            return {
                "answer": None,
                "evidence_status": "insufficient",
                "source_pages": [],
                "evidence": [],
                "reasoning": (
                    f"Answer generation failed: {str(e)}"
                ),
                "latency_seconds": round(
                    time.perf_counter() - started,
                    3
                )
            }

        print(
            "Model evidence status:",
            result.get("evidence_status")
        )

        print(
            "Model source pages:",
            result.get("source_pages")
        )

        # F. VALIDATE SOURCE PAGES

        allowed_pages = {
            int(item["page"])
            for item in evidence_for_model
        }

        source_pages = result.get(
            "source_pages",
            []
        )

        if not isinstance(source_pages, list):
            source_pages = []

        valid_pages = []

        for page in source_pages:

            try:
                page = int(page)

            except (ValueError, TypeError):
                continue

            if page in allowed_pages:
                valid_pages.append(page)

        valid_pages = sorted(set(valid_pages))

        if (
            not valid_pages
            and question_number is not None
            and any(
                item.get("exact_question_match")
                for item in evidence_for_model
            )
        ):

            valid_pages = [
                item["page"]
                for item in evidence_for_model
                if item.get("exact_question_match")
            ]

        answer = result.get("answer")

        # G. CHECK FINAL RESPONSE

        if (
            result.get("evidence_status") != "sufficient"
            or not isinstance(answer, str)
            or not answer.strip()
            or not valid_pages
        ):

            print(
                "Final result: insufficient evidence."
            )

            final_result = {
                "answer": None,
                "evidence_status": "insufficient",
                "source_pages": [],
                "evidence": [],
                "reasoning": result.get(
                    "reasoning",
                    "The evidence was insufficient."
                )
            }

        else:

            # H. MATHEMATICAL REVIEW

            is_mathematical = bool(
                re.search(
                    r"\b(solve|calculate|prove|verify|"
                    r"continued fraction|quotient|remainder|"
                    r"dimension|approximation|square root|"
                    r"evaluate|simplify)\b",
                    question,
                    re.IGNORECASE
                )
            )

            verification_status = "not_required"

            supporting_evidence = (
                self._build_supporting_evidence(
                    valid_pages,
                    retrieved,
                    question,
                    question_number
                )
            )

            if is_mathematical:

                review = self._review_mathematical_answer(
                    question,
                    answer,
                    supporting_evidence
                )

                if (
                    review.get("is_correct") is True
                    and review.get("confidence") == "high"
                ):

                    verification_status = "reviewed"

                else:

                    verification_status = "needs_manual_review"

                    answer += (
                        "\n\n**Verification note:** "
                        "The independent mathematical review "
                        "could not confirm every step. "
                        "Please manually verify the derivation."
                    )

            final_result = {
                "answer": answer,
                "evidence_status": "sufficient",
                "source_pages": valid_pages,
                "evidence": supporting_evidence,
                "reasoning": result.get(
                    "reasoning",
                    "Based on the retrieved PDF content."
                ),
                "verification_status": verification_status
            }

        # I. SAVE SUCCESSFUL CONVERSATION

        if final_result["evidence_status"] == "sufficient":

            history.append({
                "question": question,
                "answer": final_result["answer"]
            })

            self.sessions[session_key] = history[-12:]

        # J. RESPONSE METADATA

        final_result["document_name"] = manifest.get(
            "filename"
        )

        final_result["latency_seconds"] = round(
            time.perf_counter() - started,
            3
        )

        print(
            "Final evidence status:",
            final_result["evidence_status"]
        )

        print(
            "Final source pages:",
            final_result["source_pages"]
        )

        print("========== END DEBUG ==========\n")

        return final_result
