"""Passkey (WebAuthn) girişi: kayıt, giriş, çıkış, anahtar yönetimi.

Tek kullanıcı, tek faktör (sahiplik): passkey ya da güvenlik anahtarı. Kullanıcı doğrulaması
(PIN/biyometri) istenir ama zorunlu değil — `REQUIRE_USER_VERIFICATION` ile açılır.

Güvenlik modeli:
- İlk anahtar (ve anahtar kaybında kurtarma) yalnızca `advcrawler-auth enroll`'un ürettiği
  tek kullanımlık bağlantıyla eklenir: kayıt bu makinede terminal erişimi gerektirir.
- Oturum çerezi HttpOnly + SameSite=Strict; veritabanında yalnızca belirtecin özeti durur.
- Durum değiştiren her istek `Origin` başlığıyla doğrulanır (CSRF'e karşı ikinci katman).
- WebAuthn challenge'ları sunucu tarafında, tek kullanımlık ve 5 dakika ömürlüdür. Bellekte
  tutulur: tek süreçli uvicorn için yeterli; çok işçiye geçilirse veritabanına taşınmalı.
"""

import json
import logging
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import parse_authentication_credential_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from crawler import auth_store
from crawler.auth_store import AuthSettings, Credential, EnrollmentTokenError
from crawler.errors import StorageError

logger = logging.getLogger(__name__)

SESSION_COOKIE = "advcrawler_session"
CHALLENGE_COOKIE = "advcrawler_challenge"
CHALLENGE_TTL_SECONDS = 300
# Bekleyen challenge üst sınırı: seçenek uç noktaları kimlik istemez, sınırsız depo bellek
# tüketimine açık olurdu. Tek kullanıcı için fazlasıyla yeterli; dolunca en eskisi düşer.
MAX_PENDING_CHALLENGES = 256
REQUIRE_USER_VERIFICATION = False
RP_NAME = "AdvCrawler"


# --- Challenge deposu ---------------------------------------------------------------------


@dataclass
class _Pending:
    purpose: str  # "register" | "login"
    challenge: bytes
    expires: float
    data: dict[str, Any] = field(default_factory=dict)


class ChallengeStore:
    """Tek kullanımlık, süreli WebAuthn challenge'ları. Kimlik tarayıcıda HttpOnly çerezde."""

    def __init__(self) -> None:
        self._items: dict[str, _Pending] = {}
        self._lock = threading.Lock()

    def put(self, purpose: str, challenge: bytes, **data: Any) -> str:
        key = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            self._items = {k: v for k, v in self._items.items() if v.expires > now}
            while len(self._items) >= MAX_PENDING_CHALLENGES:
                # dict ekleme sırasını korur: ilk anahtar en eski challenge'dır.
                del self._items[next(iter(self._items))]
            self._items[key] = _Pending(purpose, challenge, now + CHALLENGE_TTL_SECONDS, data)
        return key

    def pop(self, key: str | None, purpose: str) -> _Pending | None:
        if not key:
            return None
        with self._lock:
            item = self._items.pop(key, None)
        if item is None or item.purpose != purpose or item.expires <= time.monotonic():
            return None
        return item


# --- İstek gövdeleri ----------------------------------------------------------------------

# Önce kırp, sonra uzunluk: "   " boş etiket olarak kaydedilmesin.
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class RegisterOptionsBody(BaseModel):
    label: Label
    enrollment_token: str | None = Field(default=None, max_length=200)


class CredentialBody(BaseModel):
    # Tarayıcının (SimpleWebAuthn) ürettiği PublicKeyCredential JSON'u; py_webauthn ayrıştırır.
    credential: dict[str, Any]


# --- Yardımcılar --------------------------------------------------------------------------


def _credential_dict(cred: Credential, current_id: int | None) -> dict:
    return {
        "id": cred.id,
        "label": cred.label,
        "transports": cred.transports,
        "created_at": cred.created_at,
        "last_used_at": cred.last_used_at,
        "current": cred.id == current_id,
    }


def _transports(names: list[str]) -> list[AuthenticatorTransport]:
    result = []
    for name in names:
        try:
            result.append(AuthenticatorTransport(name))
        except ValueError:
            continue  # tarayıcının bilmediğimiz yeni bir taşıma türü bildirmesi hata değil
    return result


def _descriptor(cred: Credential) -> PublicKeyCredentialDescriptor:
    return PublicKeyCredentialDescriptor(
        id=cred.credential_id, transports=_transports(cred.transports)
    )


@dataclass(frozen=True)
class AuthGuards:
    """Diğer rotaların kullanacağı bağımlılıklar (ör. crawl başlatma)."""

    router: APIRouter
    require_session: Callable[..., auth_store.Session]
    check_origin: Callable[..., None]


def create_auth_router(
    get_conn: Callable[[], Iterator[sqlite3.Connection]],
    settings: AuthSettings,
    challenges: ChallengeStore | None = None,
) -> AuthGuards:
    """Kimlik doğrulama rotalarını ve korunan uç noktalar için bağımlılıkları döner."""
    store = challenges or ChallengeStore()
    router = APIRouter(prefix="/api/auth", tags=["auth"])
    Conn = Annotated[sqlite3.Connection, Depends(get_conn)]

    def check_origin(request: Request) -> None:
        # SameSite=Strict çerezler zaten başka sitelerden gitmez; Origin kontrolü ikinci katman.
        # Next.js rewrite'ı tarayıcının Origin başlığını olduğu gibi iletir.
        if request.headers.get("origin") != settings.origin:
            logger.warning("Reddedilen Origin: %r", request.headers.get("origin"))
            raise HTTPException(status_code=403, detail="Origin not allowed.")

    SameOrigin = Depends(check_origin)

    def current_session(request: Request, conn: Conn) -> auth_store.Session | None:
        return auth_store.get_session(conn, request.cookies.get(SESSION_COOKIE))

    def require_session(
        session: Annotated[auth_store.Session | None, Depends(current_session)],
    ) -> auth_store.Session:
        if session is None:
            raise HTTPException(status_code=401, detail="Sign in required.")
        return session

    OptionalSession = Annotated[auth_store.Session | None, Depends(current_session)]
    RequiredSession = Annotated[auth_store.Session, Depends(require_session)]

    def set_challenge_cookie(response: Response, key: str) -> None:
        response.set_cookie(
            CHALLENGE_COOKIE,
            key,
            max_age=CHALLENGE_TTL_SECONDS,
            path="/api/auth",
            httponly=True,
            samesite="strict",
            secure=settings.secure_cookies,
        )

    def start_session(response: Response, conn: sqlite3.Connection, credential_pk: int) -> None:
        token, expires = auth_store.create_session(conn, credential_pk)
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=int(auth_store.SESSION_TTL.total_seconds()),
            path="/",
            httponly=True,
            samesite="strict",
            secure=settings.secure_cookies,
        )
        logger.info("Oturum açıldı (anahtar %d), bitiş %s", credential_pk, expires.isoformat())

    @router.get("/session")
    def session_info(conn: Conn, session: OptionalSession) -> dict:
        credentials = auth_store.list_credentials(conn, settings.rp_id)
        current = next((c for c in credentials if session and c.id == session.credential_id), None)
        return {
            "authenticated": session is not None,
            "expires_at": session.expires_at if session else None,
            "credential": _credential_dict(current, current.id) if current else None,
            "has_credentials": bool(credentials),
            "rp_id": settings.rp_id,
        }

    # --- Kayıt ------------------------------------------------------------------------

    @router.post("/register/options", dependencies=[SameOrigin])
    def register_options(
        body: RegisterOptionsBody, response: Response, conn: Conn, session: OptionalSession
    ) -> dict:
        # Ya oturum açık (yeni anahtar ekleme) ya da geçerli bir kayıt bağlantısı var.
        if session is None and not auth_store.enrollment_token_valid(conn, body.enrollment_token):
            raise HTTPException(
                status_code=401,
                detail="Sign in, or use a fresh enrollment link from `advcrawler-auth enroll`.",
            )
        existing = auth_store.list_credentials(conn, settings.rp_id)
        options = generate_registration_options(
            rp_id=settings.rp_id,
            rp_name=RP_NAME,
            user_name="analyst",
            user_display_name="AdvCrawler analyst",
            user_id=auth_store.user_handle(conn),
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.PREFERRED,
            ),
            # Aynı authenticator'ı ikinci kez kaydetmeyi engeller.
            exclude_credentials=[_descriptor(c) for c in existing],
        )
        key = store.put(
            "register",
            options.challenge,
            label=body.label,
            user_handle=options.user.id,
            # Oturumla başlayan kayıt belirteç tüketmez.
            enrollment_token=None if session else body.enrollment_token,
        )
        set_challenge_cookie(response, key)
        # options_to_json bayt alanlarını base64url'e çevirir (tarayıcının beklediği biçim).
        return json.loads(options_to_json(options))

    @router.post("/register/verify", dependencies=[SameOrigin])
    def register_verify(
        body: CredentialBody,
        request: Request,
        response: Response,
        conn: Conn,
        session: OptionalSession,
    ) -> dict:
        pending = store.pop(request.cookies.get(CHALLENGE_COOKIE), "register")
        response.delete_cookie(CHALLENGE_COOKIE, path="/api/auth")
        if pending is None:
            raise HTTPException(status_code=400, detail="Registration expired; start again.")
        token = pending.data["enrollment_token"]
        if token is None and session is None:
            raise HTTPException(status_code=401, detail="Sign in required.")
        try:
            verified = verify_registration_response(
                credential=body.credential,
                expected_challenge=pending.challenge,
                expected_rp_id=settings.rp_id,
                expected_origin=settings.origin,
                require_user_verification=REQUIRE_USER_VERIFICATION,
            )
        except WebAuthnException as exc:
            logger.warning("Kayıt doğrulanamadı: %s", exc)
            raise HTTPException(
                status_code=400, detail="The key's response could not be verified."
            ) from exc

        transports = body.credential.get("response", {}).get("transports") or []
        try:
            credential_pk = auth_store.add_credential(
                conn,
                credential_id=verified.credential_id,
                public_key=verified.credential_public_key,
                sign_count=verified.sign_count,
                user_handle=pending.data["user_handle"],
                rp_id=settings.rp_id,
                transports=[t for t in transports if isinstance(t, str)][:8],
                label=pending.data["label"],
                enrollment_token=token,
            )
        except EnrollmentTokenError as exc:
            raise HTTPException(
                status_code=401, detail="This enrollment link was already used or has expired."
            ) from exc
        except StorageError as exc:
            raise HTTPException(status_code=409, detail="This key is already registered.") from exc

        logger.info("Yeni anahtar kaydedildi: %d (%s)", credential_pk, pending.data["label"])
        if session is None:
            # Kayıt bağlantısıyla gelen kullanıcı anahtarını kanıtladı: doğrudan oturum aç.
            start_session(response, conn, credential_pk)
        return {"id": credential_pk, "label": pending.data["label"]}

    # --- Giriş ------------------------------------------------------------------------

    @router.post("/login/options", dependencies=[SameOrigin])
    def login_options(response: Response, conn: Conn) -> dict:
        credentials = auth_store.list_credentials(conn, settings.rp_id)
        if not credentials:
            raise HTTPException(
                status_code=409,
                detail="No keys are registered yet. Run `advcrawler-auth enroll` on this machine.",
            )
        options = generate_authentication_options(
            rp_id=settings.rp_id,
            allow_credentials=[_descriptor(c) for c in credentials],
            user_verification=UserVerificationRequirement.PREFERRED,
        )
        set_challenge_cookie(response, store.put("login", options.challenge))
        # options_to_json bayt alanlarını base64url'e çevirir (tarayıcının beklediği biçim).
        return json.loads(options_to_json(options))

    @router.post("/login/verify", dependencies=[SameOrigin])
    def login_verify(
        body: CredentialBody, request: Request, response: Response, conn: Conn
    ) -> dict:
        pending = store.pop(request.cookies.get(CHALLENGE_COOKIE), "login")
        response.delete_cookie(CHALLENGE_COOKIE, path="/api/auth")
        if pending is None:
            raise HTTPException(status_code=400, detail="Sign-in expired; start again.")
        try:
            parsed = parse_authentication_credential_json(body.credential)
        except WebAuthnException as exc:
            raise HTTPException(status_code=400, detail="Malformed key response.") from exc

        credential = auth_store.find_credential(conn, parsed.raw_id)
        if credential is None or credential.rp_id != settings.rp_id:
            raise HTTPException(status_code=401, detail="This key is not registered.")
        try:
            verified = verify_authentication_response(
                credential=parsed,
                expected_challenge=pending.challenge,
                expected_rp_id=settings.rp_id,
                expected_origin=settings.origin,
                credential_public_key=credential.public_key,
                credential_current_sign_count=credential.sign_count,
                require_user_verification=REQUIRE_USER_VERIFICATION,
            )
        except WebAuthnException as exc:
            # İmza hatası veya geriye giden sayaç (klonlanmış anahtar belirtisi) dahil.
            logger.warning("Giriş doğrulanamadı (anahtar %d): %s", credential.id, exc)
            raise HTTPException(
                status_code=401, detail="The key's response could not be verified."
            ) from exc

        auth_store.record_use(conn, credential.id, verified.new_sign_count)
        start_session(response, conn, credential.id)
        return {"id": credential.id, "label": credential.label}

    @router.post("/logout", dependencies=[SameOrigin])
    def logout(request: Request, response: Response, conn: Conn) -> dict:
        auth_store.delete_session(conn, request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"authenticated": False}

    # --- Anahtar yönetimi -------------------------------------------------------------

    @router.get("/credentials")
    def list_keys(conn: Conn, session: RequiredSession) -> list[dict]:
        return [
            _credential_dict(c, session.credential_id)
            for c in auth_store.list_credentials(conn, settings.rp_id)
        ]

    @router.delete("/credentials/{credential_pk}", dependencies=[SameOrigin])
    def delete_key(credential_pk: int, conn: Conn, session: RequiredSession) -> dict:
        credentials = auth_store.list_credentials(conn, settings.rp_id)
        if not any(c.id == credential_pk for c in credentials):
            raise HTTPException(status_code=404, detail="No such key.")
        # Son anahtar silinirse tek kurtarma yolu terminal kalır; arayüzden engellenir.
        # Kontrol silmeyle aynı ifadede (eşzamanlı iki silme sıfır anahtar bırakmasın).
        if not auth_store.delete_credential_keeping_one(conn, credential_pk, settings.rp_id):
            raise HTTPException(status_code=409, detail="You cannot remove your only key.")
        logger.info("Anahtar silindi: %d", credential_pk)
        return {"deleted": credential_pk, "signed_out": credential_pk == session.credential_id}

    return AuthGuards(router, require_session, check_origin)
