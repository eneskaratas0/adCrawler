"""Web arayüzü için FastAPI uygulaması (şimdilik salt-okunur uç noktalar).

Çalıştırma (yalnızca bu makineden erişilebilir):
    uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000

Next.js `/api/*` isteklerini buraya yönlendirir; yollar bu yüzden `/api` önekiyle başlar.
Veritabanı yolu `ADVCRAWLER_DB` ortam değişkeniyle değiştirilebilir.
"""

import logging
import os
import sqlite3
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from crawler import db, queries
from crawler.cli import DB_PATH
from crawler.errors import StorageError

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE = 100


def create_app(db_path: Path | None = None) -> FastAPI:
    path = db_path or Path(os.environ.get("ADVCRAWLER_DB", DB_PATH))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Şema kurulumu/migrasyon açılışta bir kez; istekler hafif okuma bağlantısı kullanır.
        db.connect(path).close()
        logger.info("Veritabanı hazır: %s", path)
        yield

    app = FastAPI(title="AdvCrawler API", lifespan=lifespan)

    def get_conn() -> Iterator[sqlite3.Connection]:
        conn = db.connect_reader(path)
        try:
            yield conn
        finally:
            conn.close()

    Conn = Annotated[sqlite3.Connection, Depends(get_conn)]

    @app.exception_handler(StorageError)
    async def storage_error(_request: Request, exc: StorageError) -> JSONResponse:
        logger.error("Veritabanı hatası: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "Veritabanına erişilemiyor."})

    @app.get("/api/advisories")
    def list_advisories(
        conn: Conn,
        q: Annotated[str | None, Query(max_length=200)] = None,
        source: str | None = None,
        category: str | None = None,
        date_from: Annotated[date | None, Query(alias="from")] = None,
        date_to: Annotated[date | None, Query(alias="to")] = None,
        sort: Literal["newest", "relevance"] = "newest",
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict:
        flt = queries.AdvisoryFilter(
            q=q, source=source, category=category, date_from=date_from, date_to=date_to
        )
        return queries.search_advisories(conn, flt, sort=sort, limit=limit, offset=offset)

    @app.get("/api/advisories/{advisory_id}")
    def get_advisory(conn: Conn, advisory_id: int) -> dict:
        advisory = queries.get_advisory(conn, advisory_id)
        if advisory is None:
            raise HTTPException(status_code=404, detail="Advisory bulunamadı.")
        return advisory

    @app.get("/api/cves/{cve_id}")
    def get_cve(conn: Conn, cve_id: str) -> dict:
        normalized = queries.normalize_cve_id(cve_id)
        if normalized is None:
            raise HTTPException(
                status_code=422, detail="Geçersiz CVE kimliği; beklenen biçim: CVE-2026-1234."
            )
        cve = queries.get_cve(conn, normalized)
        if cve is None:
            raise HTTPException(status_code=404, detail=f"{normalized} hiçbir advisory'de yok.")
        return cve

    @app.get("/api/sources/health")
    def sources_health(conn: Conn) -> list[dict]:
        return queries.sources_health(conn)

    return app


app = create_app()
