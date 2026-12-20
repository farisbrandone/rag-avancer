"""API HTTP : transmet les questions au moteur et diffuse ses réponses (SSE)."""
import json
import logging
import threading
import time
from contextlib import asynccontextmanager

import openai
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import config, pages

log = logging.getLogger("rag")


class EngineHolder:
    """Charge le moteur en arrière-plan pour que l'interface s'ouvre tout de suite."""

    def __init__(self):
        self.engine, self.status, self.error = None, "loading", None

    def load(self):
        try:
            from .engine import RagEngine  # import lourd (torch)

            self.engine = RagEngine()
            self.status = "ready"
            log.info("Moteur prêt")
        except Exception as exc:
            log.exception("Chargement du moteur impossible")
            self.status = "error"
            self.error = (
                str(exc)
                if isinstance(exc, RuntimeError)
                else "Le moteur n'a pas pu démarrer. Le détail est dans le terminal du serveur."
            )


holder = EngineHolder()


@asynccontextmanager
async def lifespan(app):
    if holder.engine is None:
        threading.Thread(target=holder.load, daemon=True).start()
    yield


def sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def describe_error(exc):
    if isinstance(exc, openai.RateLimitError):
        return "La limite d'utilisation de Groq est atteinte. Patientez une minute, puis réessayez."
    if isinstance(exc, openai.AuthenticationError):
        return "Groq refuse la clé API. Vérifiez TOGETHER_API_KEY dans le fichier .env."
    if isinstance(exc, openai.APIConnectionError):
        return "Groq est injoignable. Vérifiez votre connexion internet, puis réessayez."
    return "La réponse n'a pas pu être générée. Le détail est dans le terminal du serveur."


def serialize_source(rank, item):
    metadata = item.node.metadata
    page = int(metadata["page_label"])
    excerpt = metadata.get("original_text") or item.node.get_content()
    try:
        boxes = pages.locate(page, excerpt)
    except Exception:  # le surlignage est un plus : il ne doit pas bloquer la réponse
        log.exception("Surlignage impossible (page %s)", page)
        boxes = []
    return {
        "rank": rank,
        "page": page,
        "score": round(float(item.score), 3),
        "excerpt": excerpt.strip(),
        "boxes": boxes,
    }


def answer_events(engine, question):
    started = time.perf_counter()
    try:
        yield sse("status", {"stage": "retrieving"})
        nodes = engine.retrieve(question)
        yield sse("sources", [serialize_source(i, n) for i, n in enumerate(nodes, 1)])
        yield sse("status", {"stage": "writing"})
        empty = True
        for token in engine.stream_answer(question, nodes):
            if token:
                empty = False
                yield sse("token", {"text": token})
        if empty:
            yield sse("error", {"message": "Le modèle a renvoyé une réponse vide. Réessayez."})
            return
        yield sse("done", {"seconds": round(time.perf_counter() - started, 1)})
    except Exception as exc:
        log.exception("Échec de la réponse")
        yield sse("error", {"message": describe_error(exc)})


async def health(request):
    return JSONResponse(
        {
            "status": holder.status,
            "error": holder.error,
            "pages": await run_in_threadpool(pages.page_count),
            "llm": config.LLM_MODEL,
            "reranker": config.RERANK_MODEL,
        }
    )


async def chat(request):
    # Exiger du JSON empêche un autre site d'appeler l'API locale en douce.
    if not request.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"error": "Le corps doit être en JSON."}, 415)
    try:
        question = (await request.json())["question"].strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        return JSONResponse({"error": "Le champ « question » est requis."}, 400)
    if not question:
        return JSONResponse({"error": "La question est vide."}, 400)
    if len(question) > config.MAX_QUESTION_LENGTH:
        return JSONResponse(
            {"error": f"La question dépasse {config.MAX_QUESTION_LENGTH} caractères."}, 400
        )
    if holder.engine is None:
        return JSONResponse(
            {"error": holder.error or "Le moteur démarre encore. Réessayez dans un instant."}, 503
        )
    return StreamingResponse(
        answer_events(holder.engine, question),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def page_image(request):
    number = request.path_params["number"]
    if not 1 <= number <= await run_in_threadpool(pages.page_count):
        return JSONResponse({"error": "Cette page n'existe pas."}, 404)
    image = await run_in_threadpool(pages.render_page, number)
    return Response(image, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


async def document(request):
    return FileResponse(
        config.PDF_PATH, media_type="application/pdf", content_disposition_type="inline"
    )


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response


app = Starlette(
    lifespan=lifespan,
    middleware=[Middleware(SecurityHeaders)],
    routes=[
        Route("/api/health", health),
        Route("/api/chat", chat, methods=["POST"]),
        Route("/api/pages/{number:int}.png", page_image),
        Route("/api/document", document),
        Mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True)),
    ],
)
