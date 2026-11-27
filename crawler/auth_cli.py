"""`advcrawler-auth`: passkey anahtarlarının terminalden yönetimi.

İlk anahtarı eklemenin ve anahtar kaybında kurtarmanın tek yolu budur: kayıt bağlantısı
yalnızca bu makinede terminal erişimi olan birine verilir. Web bağımlılığı gerektirmez.

    uv run advcrawler-auth enroll        # tek kullanımlık kayıt bağlantısı (15 dk)
    uv run advcrawler-auth list          # kayıtlı anahtarlar
    uv run advcrawler-auth revoke 3      # anahtarı sil (oturumları da biter)
    uv run advcrawler-auth sign-out-all  # tüm oturumları kapat
"""

import argparse
import logging
import sys
from pathlib import Path

from crawler import auth_store, db
from crawler.cli import DB_PATH
from crawler.errors import CrawlerError

logger = logging.getLogger("advcrawler.auth")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="advcrawler-auth", description="Web arayüzü passkey anahtarlarını yönetir."
    )
    parser.add_argument(
        "--db", type=Path, default=DB_PATH, help=f"Veritabanı yolu (varsayılan: {DB_PATH})"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("enroll", help="Tek kullanımlık anahtar kayıt bağlantısı üret")
    commands.add_parser("list", help="Kayıtlı anahtarları listele")
    revoke = commands.add_parser("revoke", help="Bir anahtarı sil")
    revoke.add_argument("id", type=int, help="`list` çıktısındaki anahtar numarası")
    commands.add_parser("sign-out-all", help="Tüm web oturumlarını kapat")
    return parser


def enroll(conn, settings: auth_store.AuthSettings) -> int:
    token, expires = auth_store.create_enrollment_token(conn)
    # Belirteç URL'in parça (#) kısmında: tarayıcı onu sunucuya göndermez, böylece Next.js
    # erişim kayıtlarına ve Referer başlıklarına düşmez. Sayfa onu POST gövdesiyle yollar.
    print(f"\n  {settings.origin}/enroll#token={token}\n")
    print(f"  Tek kullanımlık; {expires.astimezone():%H:%M} saatine kadar geçerli.")
    print("  Bağlantıyı bu makinedeki tarayıcıda açın ve anahtarınızı kaydedin.\n")
    return 0


def list_keys(conn, settings: auth_store.AuthSettings) -> int:
    credentials = auth_store.list_credentials(conn)
    if not credentials:
        print("Kayıtlı anahtar yok. İlk anahtar için: advcrawler-auth enroll")
        return 0
    for c in credentials:
        note = "" if c.rp_id == settings.rp_id else f"  (başka alan adı: {c.rp_id})"
        print(
            f"  {c.id:>3}  {c.label:24} eklendi {c.created_at[:16]}  "
            f"son kullanım {(c.last_used_at or '—')[:16]}{note}"
        )
    return 0


def revoke(conn, credential_pk: int) -> int:
    if not auth_store.delete_credential(conn, credential_pk):
        logger.error("Anahtar bulunamadı: %d", credential_pk)
        return 1
    print(f"Anahtar {credential_pk} silindi; onunla açılmış oturumlar kapandı.")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_parser().parse_args(argv)
    settings = auth_store.AuthSettings.from_env()
    try:
        # connect(): şemayı kurar/yükseltir — CLI, API hiç çalışmamışken de kullanılabilir.
        conn = db.connect(args.db)
    except CrawlerError as exc:
        logger.error("%s", exc)
        return 1
    try:
        if args.command == "enroll":
            return enroll(conn, settings)
        if args.command == "list":
            return list_keys(conn, settings)
        if args.command == "revoke":
            return revoke(conn, args.id)
        count = auth_store.delete_all_sessions(conn)
        print(f"{count} oturum kapatıldı.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
