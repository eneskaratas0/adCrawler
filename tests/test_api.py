import pytest
from fastapi.testclient import TestClient

from crawler import db
from crawler.api import create_app


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "api.db"
    conn = db.connect(path)
    source_id = db.get_or_create_source(conn, "msrc", "Microsoft MSRC", "https://msrc.example")
    db.upsert_advisories(
        conn,
        source_id,
        [
            {
                "link": "https://msrc.microsoft.com/a1",
                "title": "Exchange Server RCE",
                "summary": "Uzaktan kod çalıştırma",
                "published_at": "2026-11-10T08:00:00-08:00",
                "category": None,
                "advisory_code": None,
            }
        ],
    )
    db.link_cves(conn, 1, ["CVE-2026-1234"])
    conn.close()
    return path


@pytest.fixture
def client(db_path):
    with TestClient(create_app(db_path)) as test_client:
        yield test_client


def test_advisory_listesi_ve_arama(client):
    body = client.get("/api/advisories", params={"q": "exchange"}).json()

    assert body["total"] == 1
    assert body["items"][0]["cves"] == ["CVE-2026-1234"]


def test_tarih_filtresi_from_to_adlariyla_calisir(client):
    params = {"from": "2026-11-11", "to": "2026-11-30"}

    assert client.get("/api/advisories", params=params).json()["total"] == 0


@pytest.mark.parametrize(
    "params",
    [{"limit": 101}, {"limit": 0}, {"offset": -1}, {"from": "dün"}, {"sort": "random"}],
)
def test_gecersiz_parametre_422(client, params):
    assert client.get("/api/advisories", params=params).status_code == 422


def test_advisory_detayi_ve_404(client):
    assert client.get("/api/advisories/1").json()["summary"] == "Uzaktan kod çalıştırma"
    assert client.get("/api/advisories/2").status_code == 404


def test_cve_buyuk_kucuk_harf_duyarsiz(client):
    response = client.get("/api/cves/cve-2026-1234")

    assert response.status_code == 200
    assert response.json()["advisories"][0]["title"] == "Exchange Server RCE"


def test_cve_gecersiz_422_bilinmeyen_404(client):
    assert client.get("/api/cves/abc").status_code == 422
    assert client.get("/api/cves/CVE-2026-9999").status_code == 404


def test_kaynak_sagligi(client):
    health = {s["slug"]: s for s in client.get("/api/sources/health").json()}

    assert health["msrc"]["advisory_count"] == 1


def test_api_veritabanina_yazamaz(db_path):
    conn = db.connect_reader(db_path)
    try:
        with pytest.raises(Exception, match="readonly"):
            conn.execute("DELETE FROM advisories")
    finally:
        conn.close()


def test_veritabani_acilamazsa_503(tmp_path, db_path):
    app = create_app(db_path)
    with TestClient(app) as test_client:
        db_path.unlink(missing_ok=True)
        # Dosya yerine dizin: sqlite açamaz.
        db_path.mkdir()
        response = test_client.get("/api/sources/health")

    assert response.status_code == 503
