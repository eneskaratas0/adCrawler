"""Passkey girişinin kalıcılık katmanı: anahtarlar, oturumlar, tek kullanımlık kayıt belirteçleri.

Yalnızca stdlib kullanır; `advcrawler-auth` (kurtarma CLI'ı) web bağımlılıkları olmadan çalışır.
WebAuthn doğrulaması `crawler.auth`'tadır.

Belirteçler (oturum, kayıt) rastgele üretilir ve kullanıcıya bir kez verilir; veritabanında
yalnızca SHA-256 özetleri durur. Rastgele 256 bitlik bir değer için tuzsuz özet yeterlidir
(tahmin edilemez, ön-görüntü saldırısına açık değil).
"""

import hashlib
import json
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from crawler.errors import CrawlerError, StorageError

SESSION_TTL = timedelta(hours=12)
ENROLLMENT_TTL = timedelta(minutes=15)


@dataclass(frozen=True)
class AuthSettings:
    """WebAuthn alan adı bağları. Sunucuya geçişte ortam değişkenleriyle değişir; rp_id
    değişince mevcut anahtarlar geçersizleşir ve yeniden kaydedilmeleri gerekir."""

    rp_id: str = "localhost"
    origin: str = "http://localhost:3000"

    @classmethod
    def from_env(cls) -> "AuthSettings":
        return cls(
            rp_id=os.environ.get("ADVCRAWLER_RP_ID", cls.rp_id),
            origin=os.environ.get("ADVCRAWLER_ORIGIN", cls.origin).rstrip("/"),
        )

    @property
    def secure_cookies(self) -> bool:
        return self.origin.startswith("https://")


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _new_token() -> str:
    return secrets.token_urlsafe(32)


class EnrollmentTokenError(CrawlerError):
    """Kayıt bağlantısı geçersiz, kullanılmış veya süresi dolmuş."""


@dataclass(frozen=True)
class Credential:
    id: int
    credential_id: bytes
    public_key: bytes
    sign_count: int
    user_handle: bytes
    rp_id: str
    transports: list[str]
    label: str
    created_at: str
    last_used_at: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Credential":
        return cls(
            id=row["id"],
            credential_id=bytes(row["credential_id"]),
            public_key=bytes(row["public_key"]),
            sign_count=row["sign_count"],
            user_handle=bytes(row["user_handle"]),
            rp_id=row["rp_id"],
            transports=json.loads(row["transports"]) if row["transports"] else [],
            label=row["label"],
            created_at=row["created_at"],
            last_used_at=row["last_used_at"],
        )


@dataclass(frozen=True)
class Session:
    id: int
    credential_id: int
    expires_at: str


# --- Anahtarlar ---------------------------------------------------------------------------


def list_credentials(conn: sqlite3.Connection, rp_id: str | None = None) -> list[Credential]:
    """Kayıtlı anahtarlar (eskiden yeniye). `rp_id` verilirse yalnızca o alan adınınkiler."""
    if rp_id is None:
        rows = conn.execute("SELECT * FROM passkey_credentials ORDER BY id").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM passkey_credentials WHERE rp_id = ? ORDER BY id", (rp_id,)
        ).fetchall()
    return [Credential.from_row(r) for r in rows]


def find_credential(conn: sqlite3.Connection, credential_id: bytes) -> Credential | None:
    row = conn.execute(
        "SELECT * FROM passkey_credentials WHERE credential_id = ?", (credential_id,)
    ).fetchone()
    return Credential.from_row(row) if row else None


def user_handle(conn: sqlite3.Connection) -> bytes:
    """Tek kullanıcının WebAuthn user.id'si; ilk kayıtta rastgele üretilir, sonra sabittir.

    Aynı kullanıcıya ait anahtarlar aynı user.id'yi taşımalı: aksi hâlde aynı cihazda ikinci
    bir passkey eklemek ilkini sessizce ezebilir.
    """
    row = conn.execute("SELECT user_handle FROM passkey_credentials LIMIT 1").fetchone()
    return bytes(row["user_handle"]) if row else secrets.token_bytes(16)


def add_credential(
    conn: sqlite3.Connection,
    *,
    credential_id: bytes,
    public_key: bytes,
    sign_count: int,
    user_handle: bytes,
    rp_id: str,
    transports: list[str],
    label: str,
    enrollment_token: str | None = None,
) -> int:
    """Anahtarı kaydeder; id'sini döner.

    `enrollment_token` verilirse belirteç aynı işlemde tüketilir: kayıt başarısızsa belirteç
    yanmaz, belirteç geçersizse (kullanılmış/süresi dolmuş) anahtar eklenmez ve
    `EnrollmentTokenError` yükselir.
    """
    try:
        with conn:
            if enrollment_token is not None:
                used = conn.execute(
                    "UPDATE auth_enrollment_tokens SET used_at = ? "
                    "WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
                    (_now().isoformat(), _hash(enrollment_token), _now().isoformat()),
                ).rowcount
                if used != 1:
                    raise EnrollmentTokenError(
                        "Kayıt bağlantısı geçersiz, kullanılmış veya süresi dolmuş."
                    )
            cursor = conn.execute(
                "INSERT INTO passkey_credentials (credential_id, public_key, sign_count, "
                "user_handle, rp_id, transports, label, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    credential_id,
                    public_key,
                    sign_count,
                    user_handle,
                    rp_id,
                    json.dumps(transports),
                    label,
                    _now().isoformat(),
                ),
            )
        return cursor.lastrowid
    except sqlite3.IntegrityError as exc:
        raise StorageError("Bu anahtar zaten kayıtlı.") from exc


def record_use(conn: sqlite3.Connection, credential_pk: int, sign_count: int) -> None:
    with conn:
        conn.execute(
            "UPDATE passkey_credentials SET sign_count = ?, last_used_at = ? WHERE id = ?",
            (sign_count, _now().isoformat(), credential_pk),
        )


def delete_credential(conn: sqlite3.Connection, credential_pk: int) -> bool:
    """Anahtarı koşulsuz siler (kurtarma CLI'ı); ON DELETE CASCADE ile oturumları da biter."""
    with conn:
        cursor = conn.execute("DELETE FROM passkey_credentials WHERE id = ?", (credential_pk,))
    return cursor.rowcount == 1


def delete_credential_keeping_one(conn: sqlite3.Connection, credential_pk: int, rp_id: str) -> bool:
    """Anahtarı siler, ama alan adının son anahtarıysa silmez; silindiyse True.

    Sayım ve silme tek DELETE ifadesinde: ayrı "say, sonra sil" adımlarında aynı anda gelen
    iki silme ikisi de "bir tane daha var" görüp son anahtarı da silebiliyordu.
    """
    with conn:
        cursor = conn.execute(
            "DELETE FROM passkey_credentials WHERE id = ? AND rp_id = ? "
            "AND (SELECT COUNT(*) FROM passkey_credentials WHERE rp_id = ?) > 1",
            (credential_pk, rp_id, rp_id),
        )
    return cursor.rowcount == 1


# --- Oturumlar ----------------------------------------------------------------------------


def create_session(
    conn: sqlite3.Connection, credential_pk: int, ttl: timedelta = SESSION_TTL
) -> tuple[str, datetime]:
    """Yeni oturum açar; (çereze yazılacak belirteç, bitiş zamanı) döner."""
    token = _new_token()
    now = _now()
    expires = now + ttl
    with conn:
        # Fırsat buldukça süresi geçmişleri temizle; tablo büyümesin.
        conn.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now.isoformat(),))
        conn.execute(
            "INSERT INTO auth_sessions (token_hash, credential_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (_hash(token), credential_pk, now.isoformat(), expires.isoformat()),
        )
    return token, expires


def get_session(conn: sqlite3.Connection, token: str | None) -> Session | None:
    """Geçerli (süresi dolmamış) oturum; yoksa None."""
    if not token:
        return None
    row = conn.execute(
        "SELECT id, credential_id, expires_at FROM auth_sessions "
        "WHERE token_hash = ? AND expires_at > ?",
        (_hash(token), _now().isoformat()),
    ).fetchone()
    return Session(row["id"], row["credential_id"], row["expires_at"]) if row else None


def delete_session(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        with conn:
            conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_hash(token),))


def delete_all_sessions(conn: sqlite3.Connection) -> int:
    with conn:
        return conn.execute("DELETE FROM auth_sessions").rowcount


# --- Kayıt belirteçleri -------------------------------------------------------------------


def create_enrollment_token(
    conn: sqlite3.Connection, ttl: timedelta = ENROLLMENT_TTL
) -> tuple[str, datetime]:
    token = _new_token()
    now = _now()
    expires = now + ttl
    with conn:
        conn.execute(
            "INSERT INTO auth_enrollment_tokens (token_hash, created_at, expires_at) "
            "VALUES (?, ?, ?)",
            (_hash(token), now.isoformat(), expires.isoformat()),
        )
    return token, expires


def enrollment_token_valid(conn: sqlite3.Connection, token: str | None) -> bool:
    """Belirteç geçerli mi (kullanılmamış, süresi dolmamış)? Tüketmez."""
    if not token:
        return False
    row = conn.execute(
        "SELECT 1 FROM auth_enrollment_tokens "
        "WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
        (_hash(token), _now().isoformat()),
    ).fetchone()
    return row is not None
