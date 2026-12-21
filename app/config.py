# import os
# from pathlib import Path
# from dotenv import load_dotenv
# load_dotenv()
# BASE_DIR = Path(__file__).resolve().parents[1]
# DATA_DIR = Path(os.getenv('DATA_DIR', BASE_DIR / 'data'))
# # MODEL = os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')
# MODEL = os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite')
# # EMBED_MODEL = os.getenv('GEMINI_EMBED_MODEL', 'models/text-embedding-004')
# EMBED_MODEL = os.getenv("EMBED_MODEL", "models/gemini-embedding-001")
# CHROMA_DIR = DATA_DIR / 'chroma'
# UPLOAD_DIR = DATA_DIR / 'uploads'
# for p in (DATA_DIR, CHROMA_DIR, UPLOAD_DIR): p.mkdir(parents=True, exist_ok=True)







import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[1]

DATA_DIR = Path(
    os.getenv("DATA_DIR", str(BASE_DIR / "data"))
)

MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-2.5-flash"
)

EMBED_MODEL = os.getenv(
    "GEMINI_EMBED_MODEL",
    "models/gemini-embedding-001"
)

CHROMA_DIR = DATA_DIR / "chroma"
UPLOAD_DIR = DATA_DIR / "uploads"

for path in (DATA_DIR, CHROMA_DIR, UPLOAD_DIR):
    path.mkdir(parents=True, exist_ok=True)
