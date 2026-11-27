import threading

import pytest
from fastapi.testclient import TestClient
from soft_authenticator import SoftAuthenticator

from crawler import auth_store, db, pipeline, sources
from crawler.api import create_app
from crawler.auth import AuthSettings
from crawler.crawl_jobs import CrawlJobs
from crawler.errors import CrawlInProgressError, FetchError, ParseError

ORIGIN = "http://localhost:3000"
HEADERS = {"Origin": ORIGIN}


def fake_runner(outcomes):
    """Ağa çıkmayan run_source: slug -> (yeni, cve) ya da yükseltilecek hata."""

    def run(conn, source):
        outcome = outcomes.get(source.slug, (0, 0))
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    return run


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "crawl.db"
    db.connect(path).close()
    return path


def make_client(db_path, jobs):
    app = create_app(db_path, AuthSettings(origin=ORIGIN), crawl_jobs=jobs)
    return TestClient(app, base_url="http://localhost")


def sign_in(client, db_path):
    conn = db.connect_writer(db_path)
    token = auth_store.create_enrollment_token(conn)[0]
    conn.close()
    options = client.post(
        "/api/auth/register/options",
        json={"label": "k", "enrollment_token": token},
        headers=HEADERS,
    ).json()
    response = client.post(
        "/api/auth/register/verify",
        json={"credential": SoftAuthenticator().register(options)},
        headers=HEADERS,
    )
    assert response.status_code == 200


@pytest.fixture
def signed_in(db_path):
    # start_thread=False: iş isteğin içinde biter, test beklemeden sonucu okur.
    jobs = CrawlJobs(db_path, runner=fake_runner({}), start_thread=False)
    with make_client(db_path, jobs) as client:
        sign_in(client, db_path)
        yield client, jobs


class TestAccess:
    def test_oturumsuz_baslatilamaz(self, db_path):
        jobs = CrawlJobs(db_path, runner=fake_runner({}), start_thread=False)
        with make_client(db_path, jobs) as client:
            response = client.post("/api/crawls", json={}, headers=HEADERS)

        assert response.status_code == 401
        assert jobs.current() is None

    def test_origin_olmadan_baslatilamaz(self, signed_in):
        client, _ = signed_in

        assert client.post("/api/crawls", json={}).status_code == 403
        assert (
            client.post(
                "/api/crawls", json={}, headers={"Origin": "https://evil.example"}
            ).status_code
            == 403
        )

    def test_bilinmeyen_kaynak_404(self, signed_in):
        client, _ = signed_in

        response = client.post("/api/crawls", json={"source": "nope"}, headers=HEADERS)

        assert response.status_code == 404


class TestJobs:
    def test_tum_kaynaklar_sirayla_calisir(self, db_path):
        seen = []

        def runner(conn, source):
            seen.append(source.slug)
            return (1, 2)

        jobs = CrawlJobs(db_path, runner=runner, start_thread=False)
        with make_client(db_path, jobs) as client:
            sign_in(client, db_path)
            response = client.post("/api/crawls", json={}, headers=HEADERS)

        assert response.status_code == 202
        assert seen == [s.slug for s in sources.SOURCES]
        body = response.json()
        assert body["done"] is True
        assert {r["status"] for r in body["results"]} == {"success"}
        assert body["results"][0]["new_count"] == 1

    def test_hatalar_kaynak_bazinda_raporlanir_ve_digerleri_devam_eder(self, db_path):
        jobs = CrawlJobs(
            db_path,
            runner=fake_runner(
                {
                    "cisa": FetchError("HTTP 503"),
                    "jvn": CrawlInProgressError("cron çalışıyor"),
                    "msrc": RuntimeError("beklenmeyen"),
                }
            ),
            start_thread=False,
        )
        with make_client(db_path, jobs) as client:
            sign_in(client, db_path)
            body = client.post("/api/crawls", json={}, headers=HEADERS).json()

        status = {r["slug"]: r["status"] for r in body["results"]}
        assert status["cisa"] == "error"
        assert status["jvn"] == "skipped"
        assert status["msrc"] == "error"
        assert status["cisco"] == "success"  # sonra gelen kaynaklar yine çalıştı

    def test_govdesiz_istek_tum_kaynaklari_calistirir(self, signed_in):
        client, _ = signed_in

        response = client.post("/api/crawls", headers=HEADERS)

        assert response.status_code == 202
        assert len(response.json()["results"]) == len(sources.SOURCES)

    def test_tek_kaynak(self, signed_in):
        client, _ = signed_in

        body = client.post("/api/crawls", json={"source": "cisa"}, headers=HEADERS).json()

        assert [r["slug"] for r in body["results"]] == ["cisa"]

    def test_is_durumu_okunabilir_ve_bilinmeyen_404(self, signed_in):
        client, _ = signed_in
        job_id = client.post("/api/crawls", json={}, headers=HEADERS).json()["id"]

        assert client.get(f"/api/crawls/{job_id}").json()["done"] is True
        assert client.get("/api/crawls/yok").status_code == 404
        assert client.get("/api/crawls/current").json() is None

    def test_suren_is_varken_ikincisi_409(self, db_path):
        release = threading.Event()
        started = threading.Event()

        def slow(conn, source):
            started.set()
            release.wait(5)
            return (0, 0)

        jobs = CrawlJobs(db_path, runner=slow, start_thread=True)
        with make_client(db_path, jobs) as client:
            sign_in(client, db_path)
            first = client.post("/api/crawls", json={"source": "cisa"}, headers=HEADERS)
            assert started.wait(5)

            second = client.post("/api/crawls", json={}, headers=HEADERS)
            current = client.get("/api/crawls/current").json()
            release.set()

        assert first.status_code == 202
        assert second.status_code == 409
        assert second.json()["detail"]["job"]["id"] == first.json()["id"]
        assert current["id"] == first.json()["id"] and current["done"] is False


class TestPipelineRobustness:
    def test_beklenmeyen_hata_calistirmayi_running_birakmaz(self, db_path, monkeypatch):
        def boom(url):
            raise RuntimeError("beklenmeyen")

        monkeypatch.setattr(pipeline, "fetch_text", boom)
        conn = db.connect(db_path)
        try:
            with pytest.raises(RuntimeError):
                pipeline.run_source(conn, sources.BY_SLUG["cisa"])
            row = conn.execute("SELECT status, error_message FROM crawl_runs").fetchone()
            # Kaynak 30 dk kilitli kalmasın: hemen yeniden çalıştırılabilmeli.
            assert row["status"] == "error"
            assert "beklenmeyen" in row["error_message"]
            monkeypatch.setattr(
                pipeline, "fetch_text", lambda url: (_ for _ in ()).throw(ParseError("boş"))
            )
            with pytest.raises(ParseError):
                pipeline.run_source(conn, sources.BY_SLUG["cisa"])
        finally:
            conn.close()
