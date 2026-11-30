"""AI Arena HTTP + WebSocket API (design doc section 10).

Routes live in `routes.py`; a standalone Litestar app (no Redis/Deepgram
dependencies) is in `app.py`.
"""

from arena.api.routes import MatchStore, arena_index, arena_router

__all__ = ["MatchStore", "arena_index", "arena_router"]
