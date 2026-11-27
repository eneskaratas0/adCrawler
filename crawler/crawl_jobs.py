"""Web arayüzünden başlatılan crawl'lar: arka planda tek iş, kaynaklar sırayla.

İş kaydı bellekte tutulur (son birkaç iş); kalıcı kayıt zaten `crawl_runs`'ta. Aynı anda
yalnızca bir iş çalışır: ikinci istek beklemez, reddedilir — kullanıcı neyin sürdüğünü görür,
kuyrukta bekleyen görünmez işler birikmez. Cron ile çakışmayı `db.start_run`'ın kaynak
kilidi çözer: o kaynak "skipped" olarak işaretlenir, diğerleri devam eder.
"""

import logging
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from crawler import db, pipeline
from crawler.errors import CrawlerError, CrawlInProgressError
from crawler.sources import Source

logger = logging.getLogger(__name__)

KEEP_JOBS = 20


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class SourceResult:
    slug: str
    name: str
    status: str = "queued"  # queued | running | success | error | skipped
    new_count: int | None = None
    cve_links: int | None = None
    message: str | None = None


@dataclass
class Job:
    id: str
    started_at: str
    results: list[SourceResult]
    finished_at: str | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def done(self) -> bool:
        return self.finished_at is not None

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "done": self.done,
                "results": [vars(r).copy() for r in self.results],
            }


class CrawlAlreadyRunning(Exception):
    def __init__(self, job: Job):
        super().__init__("Bir crawl işi zaten sürüyor.")
        self.job = job


class CrawlJobs:
    """Tek eşzamanlı iş. `runner` testte değiştirilir (ağa çıkmadan)."""

    def __init__(
        self,
        db_path: Path,
        runner: Callable = pipeline.run_source,
        start_thread: bool = True,
    ) -> None:
        self._db_path = db_path
        self._runner = runner
        self._start_thread = start_thread
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def current(self) -> Job | None:
        with self._lock:
            return next((j for j in reversed(self._jobs.values()) if not j.done), None)

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def start(self, sources: list[Source]) -> Job:
        with self._lock:
            running = next((j for j in self._jobs.values() if not j.done), None)
            if running is not None:
                raise CrawlAlreadyRunning(running)
            job = Job(
                id=secrets.token_urlsafe(9),
                started_at=_now(),
                results=[SourceResult(s.slug, s.name) for s in sources],
            )
            self._jobs[job.id] = job
            while len(self._jobs) > KEEP_JOBS:
                oldest = next(iter(self._jobs))
                if not self._jobs[oldest].done:
                    break
                del self._jobs[oldest]

        if self._start_thread:
            threading.Thread(
                target=self._run, args=(job, sources), name=f"crawl-{job.id}", daemon=True
            ).start()
        else:
            self._run(job, sources)
        return job

    def _run(self, job: Job, sources: list[Source]) -> None:
        conn = None
        try:
            # connect() şemayı da doğrular; iş başına tek yazar bağlantısı.
            conn = db.connect(self._db_path)
            db.close_stale_runs(conn)
            for source, result in zip(sources, job.results, strict=True):
                self._run_one(conn, job, source, result)
        except Exception as exc:  # noqa: BLE001 — iş parçacığı sessizce ölmesin
            logger.exception("Crawl işi %s yarıda kaldı", job.id)
            with job._lock:
                for result in job.results:
                    if result.status in ("queued", "running"):
                        result.status = "error"
                        result.message = f"İş yarıda kaldı: {exc}"
        finally:
            if conn is not None:
                conn.close()
            with job._lock:
                job.finished_at = _now()
            logger.info("Crawl işi %s bitti", job.id)

    def _run_one(self, conn, job: Job, source: Source, result: SourceResult) -> None:
        with job._lock:
            result.status = "running"
        try:
            new_count, cve_links = self._runner(conn, source)
        except CrawlInProgressError as exc:
            status, message, counts = "skipped", str(exc), (None, None)
        except CrawlerError as exc:
            status, message, counts = "error", str(exc), (None, None)
        except Exception as exc:  # noqa: BLE001 — bir kaynağın beklenmeyen hatası diğerlerini durdurmasın
            logger.exception("Crawl işi %s: %s beklenmeyen hata", job.id, source.slug)
            status, message, counts = "error", f"Beklenmeyen hata: {exc!r}", (None, None)
        else:
            status, message, counts = "success", None, (new_count, cve_links)
        with job._lock:
            result.status = status
            result.message = message
            result.new_count, result.cve_links = counts
        logger.info("Crawl işi %s: %s %s", job.id, source.slug, status)
