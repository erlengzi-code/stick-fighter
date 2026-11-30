"""Standalone AI Arena server (no Redis / Deepgram / Postgres).

Run with:

    uv run uvicorn arena.api.app:app --host 0.0.0.0 --port 8000

Then open http://localhost:8000/arena to pick two models and watch.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from litestar import Litestar, MediaType, get
from litestar.response import Response
from litestar.static_files import create_static_files_router

from arena.api.routes import arena_index, arena_router, arena_static_router, spectator_html

# Load .env so the arena server picks up DEEPSEEK_API_KEY etc. without
# inline env vars (mirrors server.py).
load_dotenv()


@get("/", media_type=MediaType.HTML)
async def arena_root() -> Response:
    return Response(
        content=spectator_html(),
        media_type=MediaType.HTML,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


# Serve the original game's JS (fighter.js + input.js) so the spectator page
# can import and reuse the Fighter class for per-frame rendering.
_SRC_DIR = Path(__file__).resolve().parent.parent.parent / "src"
src_router = create_static_files_router(path="/src", directories=[_SRC_DIR])

app = Litestar(
    route_handlers=[arena_root, arena_index, arena_router, arena_static_router, src_router],
)
