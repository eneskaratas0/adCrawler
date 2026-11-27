"""Web arayüzü için FastAPI uygulaması: salt-okunur veri uç noktaları + passkey girişi.

Çalıştırma (yalnızca bu makineden erişilebilir):
    uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000

Next.js `/api/*` isteklerini buraya yönlendirir; yollar bu yüzden `/api` önekiyle başlar.
Veritabanı yolu `ADVCRAWLER_DB` ortam değişkeniyle değiştirilebilir. Passkey alan adı
`ADVCRAWLER_RP_ID` ve `ADVCRAWLER_ORIGIN` ile (bkz. crawler/auth.py).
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
from pydantic import BaseModel, Field

from crawler import db, queries, sources
from crawler.auth import AuthSettings, create_auth_router
from crawler.cli import DB_PATH
from crawler.crawl_jobs import CrawlAlreadyRunning, CrawlJobs
from crawler.errors import StorageError

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE = 100


def create_app(
    db_path: Path | None = None,
    auth_settings: AuthSettings | None = None,
    crawl_jobs: CrawlJobs | None = None,
) -> FastAPI:
    path = db_path or Path(os.environ.get("ADVCRAWLER_DB", DB_PATH))
    settings = auth_settings or AuthSettings.from_env()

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

    def get_writer() -> Iterator[sqlite3.Connection]:
        conn = db.connect_writer(path)
        try:
            yield conn
        finally:
            conn.close()

    Conn = Annotated[sqlite3.Connection, Depends(get_conn)]

    guards = create_auth_router(get_writer, settings)
    app.include_router(guards.router)
    jobs = crawl_jobs or CrawlJobs(path)

    class StartCrawlBody(BaseModel):
        # None = tüm kaynaklar
        source: str | None = Field(default=None, max_length=64)

    @app.post(
        "/api/crawls",
        status_code=202,
        dependencies=[Depends(guards.check_origin), Depends(guards.require_session)],
    )
    def start_crawl(body: StartCrawlBody | None = None) -> dict:
        """Crawl'u arka planda başlatır (oturum gerekir); ilerleme GET /api/crawls/{id}.

        Gövde yoksa ya da `source` verilmemişse tüm kaynaklar çalışır.
        """
        body = body or StartCrawlBody()
        if body.source is None:
            selected = list(sources.SOURCES)
        elif body.source in sources.BY_SLUG:
            selected = [sources.BY_SLUG[body.source]]
        else:
            raise HTTPException(status_code=404, detail=f"Unknown source: {body.source}")
        try:
            job = jobs.start(selected)
        except CrawlAlreadyRunning as exc:
            raise HTTPException(
                status_code=409,
                detail={"message": "A crawl is already running.", "job": exc.job.snapshot()},
            ) from exc
        logger.info("Web'den crawl başlatıldı: %s", ", ".join(s.slug for s in selected))
        return job.snapshot()

    @app.get("/api/crawls/current")
    def current_crawl() -> dict | None:
        job = jobs.current()
        return job.snapshot() if job else None

    @app.get("/api/crawls/{job_id}")
    def crawl_status(job_id: str) -> dict:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="No such crawl job.")
        return job.snapshot()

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
