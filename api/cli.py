from __future__ import annotations

import uvicorn

from core.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run("api.app:app", host=settings.api_host, port=settings.api_port, workers=1,
                reload=False, log_config=None, access_log=False)
