"""Configuration : reprend les valeurs du notebook, modifiables via .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=True)

PDF_PATH = ROOT / "data" / "CHAP1.PDF"
STORAGE_DIR = ROOT / "storage"
FRONTEND_DIR = ROOT / "frontend"

API_BASE = os.getenv("RAG_API_BASE", "https://api.groq.com/openai/v1")
# Le notebook range la clé Groq sous ce nom ; on garde le même .env.
API_KEY = os.getenv("TOGETHER_API_KEY", "")
LLM_MODEL = os.getenv("RAG_LLM_MODEL", "openai/gpt-oss-20b")
MAX_TOKENS = 1024

EMBED_MODEL = "intfloat/multilingual-e5-small"
# Les traces TruLens de la version 3_hybride_rerank ont été produites avec ce
# modèle (scores identiques). Pour essayer celui écrit dans la cellule 19 :
# RAG_RERANK_MODEL=BAAI/bge-reranker-v2-m3 (téléchargement d'environ 2,3 Go).
RERANK_MODEL = os.getenv(
    "RAG_RERANK_MODEL", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
)

WINDOW_SIZE = 3
SIMILARITY_TOP_K = 6
RERANK_TOP_N = 3

HOST = os.getenv("RAG_HOST", "127.0.0.1")
PORT = int(os.getenv("RAG_PORT", "8000"))
MAX_QUESTION_LENGTH = 1000
