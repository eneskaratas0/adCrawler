from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from soft_authenticator import SoftAuthenticator, b64url_decode

from crawler import auth_store, db
from crawler.api import create_app
from crawler.auth import SESSION_COOKIE, AuthSettings

ORIGIN = "http://localhost:3000"
SETTINGS = AuthSettings(rp_id="localhost", origin=ORIGIN)
HEADERS = {"Origin": ORIGIN}


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "auth.db"
    db.connect(path).close()
    return path


@pytest.fixture
def client(db_path):
    # base_url, çerezlerin TestClient'ta "localhost" alan adına yazılmasını sağlar.
    with TestClient(create_app(db_path, SETTINGS), base_url="http://localhost") as c:
        yield c


def enrollment_token(db_path, ttl=auth_store.ENROLLMENT_TTL):
    conn = db.connect_writer(db_path)
    try:
        return auth_store.create_enrollment_token(conn, ttl)[0]
    finally:
        conn.close()


def enroll(client, db_path, key=None, label="YubiKey"):
    key = key or SoftAuthenticator()
    token = enrollment_token(db_path)
    options = client.post(
        "/api/auth/register/options",
        json={"label": label, "enrollment_token": token},
        headers=HEADERS,
    )
    assert options.status_code == 200, options.text
    verify = client.post(
        "/api/auth/register/verify",
        json={"credential": key.register(options.json())},
        headers=HEADERS,
    )
    assert verify.status_code == 200, verify.text
    key.last_response = verify
    return key


def sign_in(client, key, **kwargs):
    options = client.post("/api/auth/login/options", headers=HEADERS)
    assert options.status_code == 200, options.text
    return client.post(
        "/api/auth/login/verify",
        json={"credential": key.authenticate(options.json(), **kwargs)},
        headers=HEADERS,
    )


def session(client):
    return client.get("/api/auth/session").json()


class TestEnrollment:
    def test_kayit_baglantisiyla_anahtar_eklenir_ve_oturum_acilir(self, client, db_path):
        enroll(client, db_path)

        info = session(client)
        assert info["authenticated"] is True
        assert info["credential"]["label"] == "YubiKey"

    def test_baglanti_olmadan_kayit_reddedilir(self, client):
        response = client.post("/api/auth/register/options", json={"label": "x"}, headers=HEADERS)

        assert response.status_code == 401

    def test_baglanti_tek_kullanimlik(self, client, db_path):
        token = enrollment_token(db_path)
        body = {"label": "k", "enrollment_token": token}
        options = client.post("/api/auth/register/options", json=body, headers=HEADERS)
        client.post(
            "/api/auth/register/verify",
            json={"credential": SoftAuthenticator().register(options.json())},
            headers=HEADERS,
        )
        client.cookies.clear()

        again = client.post("/api/auth/register/options", json=body, headers=HEADERS)

        assert again.status_code == 401

    def test_iki_eszamanli_kayit_tek_belirteci_paylasamaz(self, client, db_path):
        # Aynı belirteçle iki seçenek isteği alınır; yalnızca ilk doğrulama kazanır.
        token = enrollment_token(db_path)
        opts = []
        for _ in range(2):
            r = client.post(
                "/api/auth/register/options",
                json={"label": "k", "enrollment_token": token},
                headers=HEADERS,
            )
            opts.append((r.json(), r.cookies.get("advcrawler_challenge")))

        results = []
        for options, challenge_cookie in opts:
            client.cookies.clear()
            client.cookies.set("advcrawler_challenge", challenge_cookie, path="/api/auth")
            r = client.post(
                "/api/auth/register/verify",
                json={"credential": SoftAuthenticator().register(options)},
                headers=HEADERS,
            )
            results.append(r.status_code)

        assert results == [200, 401]

    def test_suresi_dolmus_baglanti_reddedilir(self, client, db_path):
        token = enrollment_token(db_path, ttl=timedelta(seconds=-1))

        response = client.post(
            "/api/auth/register/options",
            json={"label": "k", "enrollment_token": token},
            headers=HEADERS,
        )

        assert response.status_code == 401

    def test_baska_origin_icin_uretilmis_yanit_reddedilir(self, client, db_path):
        token = enrollment_token(db_path)
        options = client.post(
            "/api/auth/register/options",
            json={"label": "k", "enrollment_token": token},
            headers=HEADERS,
        ).json()

        response = client.post(
            "/api/auth/register/verify",
            json={
                "credential": SoftAuthenticator().register(options, origin="https://evil.example")
            },
            headers=HEADERS,
        )

        assert response.status_code == 400
        # Belirteç yanmamalı: doğrulama başarısızsa aynı bağlantı tekrar kullanılabilir.
        assert enrollment_token_still_valid(db_path, token)


def enrollment_token_still_valid(db_path, token):
    conn = db.connect_reader(db_path)
    try:
        return auth_store.enrollment_token_valid(conn, token)
    finally:
        conn.close()


class TestSignIn:
    def test_kayitli_anahtarla_giris(self, client, db_path):
        key = enroll(client, db_path)
        client.post("/api/auth/logout", headers=HEADERS)
        assert session(client)["authenticated"] is False

        response = sign_in(client, key)

        assert response.status_code == 200
        assert session(client)["authenticated"] is True

    def test_kayitsiz_anahtar_reddedilir(self, client, db_path):
        enroll(client, db_path)
        client.post("/api/auth/logout", headers=HEADERS)

        assert sign_in(client, SoftAuthenticator()).status_code == 401
        assert session(client)["authenticated"] is False

    def test_geriye_giden_sayac_reddedilir(self, client, db_path):
        # Klonlanmış anahtar belirtisi: imza geçerli ama sayaç geride.
        key = enroll(client, db_path)
        assert sign_in(client, key, sign_count=5).status_code == 200

        assert sign_in(client, key, sign_count=3).status_code == 401

    def test_challenge_tek_kullanimlik(self, client, db_path):
        key = enroll(client, db_path)
        options = client.post("/api/auth/login/options", headers=HEADERS).json()
        cookie = client.cookies.get("advcrawler_challenge")
        first = key.authenticate(options)
        assert (
            client.post(
                "/api/auth/login/verify", json={"credential": first}, headers=HEADERS
            ).status_code
            == 200
        )

        client.cookies.set("advcrawler_challenge", cookie, path="/api/auth")
        replay = client.post("/api/auth/login/verify", json={"credential": first}, headers=HEADERS)

        assert replay.status_code == 400

    def test_anahtar_yoksa_giris_409(self, client):
        assert client.post("/api/auth/login/options", headers=HEADERS).status_code == 409

    @pytest.mark.parametrize("origin", [None, "https://evil.example", "http://127.0.0.1:3000"])
    def test_yabanci_origin_reddedilir(self, client, origin):
        headers = {"Origin": origin} if origin else {}

        assert client.post("/api/auth/login/options", headers=headers).status_code == 403


class TestSessions:
    def test_cerez_httponly_ve_samesite_strict(self, client, db_path):
        key = enroll(client, db_path)

        cookie = next(
            v
            for k, v in key.last_response.headers.multi_items()
            if k == "set-cookie" and v.startswith(SESSION_COOKIE)
        ).lower()

        assert "httponly" in cookie
        assert "samesite=strict" in cookie
        assert "secure" not in cookie  # http://localhost; https origin'de Secure eklenir

    def test_cikis_oturumu_veritabanindan_siler(self, client, db_path):
        enroll(client, db_path)
        token = client.cookies.get(SESSION_COOKIE)

        client.post("/api/auth/logout", headers=HEADERS)

        conn = db.connect_reader(db_path)
        try:
            assert auth_store.get_session(conn, token) is None
        finally:
            conn.close()

    def test_suresi_dolmus_oturum_gecersiz(self, db_path):
        conn = db.connect_writer(db_path)
        try:
            key = conn.execute(
                "INSERT INTO passkey_credentials (credential_id, public_key, user_handle, rp_id, "
                "label, created_at) VALUES (x'01', x'02', x'03', 'localhost', 'k', 'now')"
            ).lastrowid
            conn.commit()
            token, _ = auth_store.create_session(conn, key, ttl=timedelta(seconds=-1))

            assert auth_store.get_session(conn, token) is None
        finally:
            conn.close()

    def test_veritabaninda_duz_belirtec_saklanmaz(self, client, db_path):
        enroll(client, db_path)
        token = client.cookies.get(SESSION_COOKIE)

        conn = db.connect_reader(db_path)
        try:
            stored = [bytes(r[0]) for r in conn.execute("SELECT token_hash FROM auth_sessions")]
        finally:
            conn.close()
        assert token.encode() not in stored
        assert len(stored) == 1 and len(stored[0]) == 32


class TestKeyManagement:
    def test_oturumsuz_anahtar_listesi_401(self, client):
        assert client.get("/api/auth/credentials").status_code == 401

    def test_oturumla_ikinci_anahtar_eklenir(self, client, db_path):
        enroll(client, db_path)
        second = SoftAuthenticator()
        options = client.post(
            "/api/auth/register/options", json={"label": "Laptop"}, headers=HEADERS
        ).json()

        response = client.post(
            "/api/auth/register/verify",
            json={"credential": second.register(options)},
            headers=HEADERS,
        )

        assert response.status_code == 200
        keys = client.get("/api/auth/credentials").json()
        assert [k["label"] for k in keys] == ["YubiKey", "Laptop"]
        assert [k["current"] for k in keys] == [True, False]

    def test_ayni_kullanici_kimligi_kullanilir(self, client, db_path):
        # İkinci kayıtta da aynı user.id: aynı cihazda ilk passkey ezilmesin.
        first = enroll(client, db_path)

        options = client.post(
            "/api/auth/register/options", json={"label": "Laptop"}, headers=HEADERS
        ).json()

        assert b64url_decode(options["user"]["id"]) == first.user_handle

    def test_kayitli_anahtar_ikinci_kez_eklenemez(self, client, db_path):
        key = enroll(client, db_path)
        options = client.post(
            "/api/auth/register/options", json={"label": "again"}, headers=HEADERS
        ).json()

        assert options["excludeCredentials"][0]["id"]
        response = client.post(
            "/api/auth/register/verify",
            json={"credential": key.register(options)},
            headers=HEADERS,
        )
        assert response.status_code == 409

    def test_son_anahtar_silinemez(self, client, db_path):
        enroll(client, db_path)
        key_id = client.get("/api/auth/credentials").json()[0]["id"]

        response = client.delete(f"/api/auth/credentials/{key_id}", headers=HEADERS)

        assert response.status_code == 409

    def test_anahtar_silinince_oturumlari_biter(self, client, db_path):
        enroll(client, db_path)
        options = client.post(
            "/api/auth/register/options", json={"label": "Laptop"}, headers=HEADERS
        ).json()
        client.post(
            "/api/auth/register/verify",
            json={"credential": SoftAuthenticator().register(options)},
            headers=HEADERS,
        )
        current = next(k for k in client.get("/api/auth/credentials").json() if k["current"])

        response = client.delete(f"/api/auth/credentials/{current['id']}", headers=HEADERS)

        assert response.json()["signed_out"] is True
        assert session(client)["authenticated"] is False

    def test_silme_origin_ister(self, client, db_path):
        enroll(client, db_path)
        key_id = client.get("/api/auth/credentials").json()[0]["id"]

        assert client.delete(f"/api/auth/credentials/{key_id}").status_code == 403


class TestCli:
    def test_enroll_baglanti_basar_ve_belirtec_gecerlidir(self, db_path, capsys, monkeypatch):
        from crawler import auth_cli

        monkeypatch.delenv("ADVCRAWLER_ORIGIN", raising=False)
        assert auth_cli.main(["--db", str(db_path), "enroll"]) == 0

        url = next(w for w in capsys.readouterr().out.split() if "/enroll#token=" in w)
        assert url.startswith("http://localhost:3000/enroll#token=")
        assert enrollment_token_still_valid(db_path, url.split("#token=")[1])

    def test_revoke_anahtari_ve_oturumlarini_siler(self, client, db_path, capsys):
        from crawler import auth_cli

        enroll(client, db_path)
        key_id = client.get("/api/auth/credentials").json()[0]["id"]

        assert auth_cli.main(["--db", str(db_path), "revoke", str(key_id)]) == 0
        assert session(client)["authenticated"] is False
        assert auth_cli.main(["--db", str(db_path), "revoke", str(key_id)]) == 1

    def test_cli_web_bagimliliklarini_yuklemez(self):
        # Kurtarma aracı, web grubu kurulu olmayan bir ortamda da çalışmalı.
        import subprocess
        import sys

        code = (
            "import sys, crawler.auth_cli; "
            "bad = [m for m in ('webauthn', 'fastapi') if m in sys.modules]; "
            "sys.exit(1 if bad else 0)"
        )
        assert subprocess.run([sys.executable, "-c", code]).returncode == 0


class TestReviewFixes:
    def test_eszamanli_silmeler_son_anahtari_silemez(self, db_path):
        conn = db.connect_writer(db_path)
        try:
            ids = [
                auth_store.add_credential(
                    conn,
                    credential_id=bytes([i]),
                    public_key=b"k",
                    sign_count=0,
                    user_handle=b"u",
                    rp_id="localhost",
                    transports=[],
                    label=f"k{i}",
                )
                for i in (1, 2)
            ]
            # "Say, sonra sil" yarışının en kötü sırası: ikisi de iki anahtar gördükten sonra.
            assert auth_store.delete_credential_keeping_one(conn, ids[0], "localhost")
            assert not auth_store.delete_credential_keeping_one(conn, ids[1], "localhost")
            assert len(auth_store.list_credentials(conn)) == 1
        finally:
            conn.close()

    def test_challenge_deposu_sinirli(self):
        from crawler.auth import MAX_PENDING_CHALLENGES, ChallengeStore

        store = ChallengeStore()
        first = store.put("login", b"first")
        for _ in range(MAX_PENDING_CHALLENGES * 3):
            last = store.put("login", b"x")

        assert len(store._items) == MAX_PENDING_CHALLENGES
        assert store.pop(first, "login") is None  # en eski düştü
        assert store.pop(last, "login") is not None

    @pytest.mark.parametrize("label", ["   ", "", "x" * 61])
    def test_gecersiz_etiket_422(self, client, db_path, label):
        response = client.post(
            "/api/auth/register/options",
            json={"label": label, "enrollment_token": enrollment_token(db_path)},
            headers=HEADERS,
        )

        assert response.status_code == 422

    def test_etiket_kirpilarak_saklanir(self, client, db_path):
        enroll(client, db_path, label="  YubiKey  ")

        assert session(client)["credential"]["label"] == "YubiKey"
