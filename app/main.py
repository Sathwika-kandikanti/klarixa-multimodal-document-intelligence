
from fastapi import FastAPI, UploadFile, File, HTTPException
from pydantic import BaseModel, Field
from pathlib import Path
import shutil
import uuid

from app.engine import DocumentEngine
from app.config import UPLOAD_DIR, DATA_DIR


# ======================================================
# FASTAPI APPLICATION
# ======================================================

app = FastAPI(
    title="Klarixa Multimodal Document Intelligence API",
    description=(
        "Upload PDF documents, retrieve multimodal evidence, "
        "and ask context-aware follow-up questions."
    ),
    version="2.1.0"
)

engine = None


# ======================================================
# ENGINE INITIALIZATION
# ======================================================

def get_engine():

    global engine

    if engine is None:

        try:
            engine = DocumentEngine()
            print("Document engine initialized successfully.")

        except Exception as e:

            print(f"Engine initialization failed: {repr(e)}")

            raise HTTPException(
                status_code=503,
                detail=f"Model initialization failed: {str(e)}"
            )

    return engine


# ======================================================
# REQUEST MODEL
# ======================================================

class Question(BaseModel):

    doc_id: str = Field(min_length=1)

    session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=100
    )

    question: str = Field(
        min_length=3,
        max_length=2000
    )

    top_k: int = Field(
        default=8,
        ge=1,
        le=20
    )


# ======================================================
# HEALTH CHECK
# ======================================================

@app.get("/health")
def health():

    return {
        "status": "ok",
        "service": "klarixa-document-intelligence",
        "version": "2.1.0",
        "engine_initialized": engine is not None
    }


# ======================================================
# PDF UPLOAD
# ======================================================

@app.post("/documents")
async def upload_document(file: UploadFile = File(...)):

    # Validate uploaded file.

    if (
        not file.filename
        or Path(file.filename).suffix.lower() != ".pdf"
    ):

        raise HTTPException(
            status_code=400,
            detail="Only PDF files are supported."
        )

    doc_id = str(uuid.uuid4())

    UPLOAD_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    dest = UPLOAD_DIR / f"{doc_id}.pdf"

    try:

        # Save uploaded PDF.

        with dest.open("wb") as output:

            shutil.copyfileobj(
                file.file,
                output
            )

        # Process and index the PDF.

        result = get_engine().ingest(
            pdf_path=str(dest),
            doc_id=doc_id
        )

        return {
            "status": "processed",
            "doc_id": doc_id,
            "filename": file.filename,
            "pages": result.get("pages", 0),
            "processing_seconds": result.get(
                "processing_seconds"
            )
        }

    except HTTPException:
        raise

    except Exception as e:

        print(
            f"PDF processing failed: {repr(e)}"
        )

        # Remove incomplete upload.

        try:

            if dest.exists():
                dest.unlink()

        except OSError as cleanup_error:

            print(
                f"Upload cleanup failed: {cleanup_error}"
            )

        raise HTTPException(
            status_code=500,
            detail=f"PDF processing failed: {str(e)}"
        )

    finally:

        await file.close()


# ======================================================
# ASK QUESTION / FOLLOW-UP QUESTION
# ======================================================

@app.post("/questions")
def ask(body: Question):

    # Check whether the document exists.

    manifest = DATA_DIR / f"{body.doc_id}.json"

    if not manifest.is_file():

        raise HTTPException(
            status_code=404,
            detail=(
                "Document not found. "
                "Please upload and process the PDF first."
            )
        )

    try:

        result = get_engine().ask(
            doc_id=body.doc_id,
            question=body.question,
            k=body.top_k,
            session_id=body.session_id
        )

        return result

    except ValueError as e:

        raise HTTPException(
            status_code=400,
            detail=str(e)
        )

    except HTTPException:
        raise

    except Exception as e:

        print(
            f"Question answering failed: {repr(e)}"
        )

        raise HTTPException(
            status_code=500,
            detail=f"Question answering failed: {str(e)}"
        )


# ======================================================
# DELETE DOCUMENT
# ======================================================

@app.delete("/documents/{doc_id}")
def delete_document(doc_id: str):

    manifest = DATA_DIR / f"{doc_id}.json"
    pdf_path = UPLOAD_DIR / f"{doc_id}.pdf"

    if not manifest.is_file():

        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    # Delete manifest and uploaded PDF.
    # Vector-store records must also be deleted.

    try:

        manifest.unlink()

        if pdf_path.exists():
            pdf_path.unlink()

        # Remove corresponding ChromaDB records.
        get_engine().vs.delete(
            where={"doc_id": doc_id}
        )

        return {
            "status": "deleted",
            "doc_id": doc_id
        }

    except Exception as e:

        print(
            f"Document deletion failed: {repr(e)}"
        )

        raise HTTPException(
            status_code=500,
            detail=f"Document deletion failed: {str(e)}"
        )
