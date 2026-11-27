"""Web arayüzü için salt-okunur sorgular.

API katmanı (`crawler.api`) yalnızca bu fonksiyonları çağırır; SQL burada, HTTP orada kalır.
Sonuçlar düz `dict`'tir, böylece fonksiyonlar FastAPI olmadan da test edilebilir.
"""

import re
import sqlite3
from dataclasses import dataclass
from datetime import date

from crawler.sources import SOURCES

CVE_PATTERN = re.compile(r"^CVE-\d{4}-\d{4,}$")

# Kaynakların bildirdiği tarihler farklı ofsetlerle geliyor (MSRC -07:00/-08:00, JVN +09:00,
# bazıları ofsetsiz). Metin sıralaması saatlerce kayabilir; julianday() ofseti hesaba katar.
_ORDER_NEWEST = "julianday(a.published_at) DESC, a.id DESC"

_ADVISORY_COLUMNS = """
    a.id, a.title, a.link, a.published_at, a.category, a.advisory_code,
    a.first_seen, a.last_seen, s.slug AS source_slug, s.name AS source_name
"""


@dataclass(frozen=True)
class AdvisoryFilter:
    q: str | None = None
    source: str | None = None
    category: str | None = None
    # Kaynağın bildirdiği takvim günü (published_at'in ilk 10 karakteri), uçlar dahil.
    date_from: date | None = None
    date_to: date | None = None


def fts_query(text: str) -> str | None:
    """Kullanıcı metnini güvenli bir FTS5 sorgusuna çevirir; arama yapılacak bir şey yoksa None.

    Ham metin MATCH'e verilirse `"`, `(`, `AND`, `-` gibi karakterler sözdizimi hatası ya da
    beklenmedik operatör olur. Her kelime tırnaklı bir ifadeye çevrilir (VE ile birleşir);
    son kelimeye önek araması (`*`) eklenir ki yazarken sonuç gelsin.
    """
    terms = [t.replace('"', '""') for t in text.split()]
    terms = [t for t in terms if any(ch.isalnum() for ch in t)]
    if not terms:
        return None
    quoted = [f'"{t}"' for t in terms]
    quoted[-1] += "*"
    return " ".join(quoted)


def _where(flt: AdvisoryFilter) -> tuple[str, dict, bool]:
    """WHERE parçası, parametreleri ve FTS join'i gerekip gerekmediği."""
    clauses: list[str] = []
    params: dict = {}
    match = fts_query(flt.q) if flt.q else None
    if match:
        clauses.append("advisories_fts MATCH :match")
        params["match"] = match
    if flt.source:
        clauses.append("s.slug = :source")
        params["source"] = flt.source
    if flt.category:
        clauses.append("a.category = :category")
        params["category"] = flt.category
    if flt.date_from:
        clauses.append("substr(a.published_at, 1, 10) >= :date_from")
        params["date_from"] = flt.date_from.isoformat()
    if flt.date_to:
        clauses.append("substr(a.published_at, 1, 10) <= :date_to")
        params["date_to"] = flt.date_to.isoformat()
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params, match is not None


def _cves_for(conn: sqlite3.Connection, advisory_ids: list[int]) -> dict[int, list[str]]:
    if not advisory_ids:
        return {}
    placeholders = ",".join("?" * len(advisory_ids))
    result: dict[int, list[str]] = {i: [] for i in advisory_ids}
    for row in conn.execute(
        f"SELECT ac.advisory_id, c.cve_id FROM advisory_cves ac "
        f"JOIN cves c ON c.id = ac.cve_id WHERE ac.advisory_id IN ({placeholders}) "
        f"ORDER BY c.cve_id",
        advisory_ids,
    ):
        result[row["advisory_id"]].append(row["cve_id"])
    return result


def _advisory_dict(row: sqlite3.Row, cves: list[str]) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "link": row["link"],
        "published_at": row["published_at"],
        "category": row["category"],
        "advisory_code": row["advisory_code"],
        "first_seen": row["first_seen"],
        "last_seen": row["last_seen"],
        "source": {"slug": row["source_slug"], "name": row["source_name"]},
        "cves": cves,
    }


def search_advisories(
    conn: sqlite3.Connection,
    flt: AdvisoryFilter,
    *,
    sort: str = "newest",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Filtrelenmiş, sayfalanmış advisory listesi ve toplam eşleşme sayısı.

    `sort="relevance"` yalnızca arama metni varken anlamlıdır; yoksa en yeni sıralamaya düşer.
    """
    where, params, uses_fts = _where(flt)
    joins = "JOIN sources s ON s.id = a.source_id"
    if uses_fts:
        joins += " JOIN advisories_fts ON advisories_fts.rowid = a.id"
    order = "advisories_fts.rank, " + _ORDER_NEWEST if uses_fts and sort == "relevance" else (
        _ORDER_NEWEST
    )

    total = conn.execute(
        f"SELECT COUNT(*) FROM advisories a {joins} {where}", params
    ).fetchone()[0]
    rows = conn.execute(
        f"SELECT {_ADVISORY_COLUMNS} FROM advisories a {joins} {where} "
        f"ORDER BY {order} LIMIT :limit OFFSET :offset",
        {**params, "limit": limit, "offset": offset},
    ).fetchall()

    cves = _cves_for(conn, [r["id"] for r in rows])
    return {
        "items": [_advisory_dict(r, cves[r["id"]]) for r in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def get_advisory(conn: sqlite3.Connection, advisory_id: int) -> dict | None:
    """Tek advisory, özeti ve CVE'leriyle; yoksa None."""
    row = conn.execute(
        f"SELECT {_ADVISORY_COLUMNS}, a.summary FROM advisories a "
        f"JOIN sources s ON s.id = a.source_id WHERE a.id = ?",
        (advisory_id,),
    ).fetchone()
    if row is None:
        return None
    return {**_advisory_dict(row, _cves_for(conn, [advisory_id])[advisory_id]),
            "summary": row["summary"]}


def normalize_cve_id(raw: str) -> str | None:
    """'cve-2026-1234 ' -> 'CVE-2026-1234'; geçerli bir CVE kimliği değilse None."""
    candidate = raw.strip().upper()
    return candidate if CVE_PATTERN.match(candidate) else None


def get_cve(conn: sqlite3.Connection, cve_id: str) -> dict | None:
    """CVE'nin geçtiği advisory'ler (en yeni önce); CVE hiç görülmediyse None."""
    cve = conn.execute("SELECT id FROM cves WHERE cve_id = ?", (cve_id,)).fetchone()
    if cve is None:
        return None
    rows = conn.execute(
        f"SELECT {_ADVISORY_COLUMNS} FROM advisory_cves ac "
        f"JOIN advisories a ON a.id = ac.advisory_id "
        f"JOIN sources s ON s.id = a.source_id "
        f"WHERE ac.cve_id = ? ORDER BY {_ORDER_NEWEST}",
        (cve["id"],),
    ).fetchall()
    cves = _cves_for(conn, [r["id"] for r in rows])
    return {"cve_id": cve_id, "advisories": [_advisory_dict(r, cves[r["id"]]) for r in rows]}


def _run_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row["id"],
        "status": row["status"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "new_count": row["new_count"],
        "error_message": row["error_message"],
    }


def sources_health(conn: sqlite3.Connection, recent: int = 10) -> list[dict]:
    """Yapılandırılmış her kaynak için son çalıştırmalar ve kayıt sayısı.

    Liste `sources.SOURCES`'tan gelir: henüz hiç çalışmamış (DB'de satırı olmayan) bir kaynak
    da görünür — sağlık ekranında "hiç çalışmadı" da bir durumdur.
    """
    db_sources = {
        row["slug"]: row
        for row in conn.execute(
            "SELECT s.id, s.slug, COUNT(a.id) AS advisory_count FROM sources s "
            "LEFT JOIN advisories a ON a.source_id = s.id GROUP BY s.id"
        )
    }

    result = []
    for source in SOURCES:
        entry = {
            "slug": source.slug,
            "name": source.name,
            "feed_url": source.feed_url,
            "advisory_count": 0,
            "last_run": None,
            "last_success_at": None,
            "consecutive_failures": 0,
            "recent_runs": [],
        }
        db_row = db_sources.get(source.slug)
        if db_row is not None:
            runs = conn.execute(
                "SELECT * FROM crawl_runs WHERE source_id = ? "
                "ORDER BY started_at DESC, id DESC LIMIT ?",
                (db_row["id"], recent),
            ).fetchall()
            last_success = conn.execute(
                "SELECT MAX(finished_at) FROM crawl_runs "
                "WHERE source_id = ? AND status = 'success'",
                (db_row["id"],),
            ).fetchone()[0]

            failures = 0
            for run in runs:
                if run["status"] == "running":
                    continue
                if run["status"] == "success":
                    break
                failures += 1

            entry.update(
                advisory_count=db_row["advisory_count"],
                last_run=_run_dict(runs[0] if runs else None),
                last_success_at=last_success,
                consecutive_failures=failures,
                recent_runs=[_run_dict(r) for r in runs],
            )
        result.append(entry)
    return result
