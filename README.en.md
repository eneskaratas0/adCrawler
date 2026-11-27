# AdvCrawler

*[Türkçe](README.md)*

A crawler that collects security advisory reports from national CERTs and vendor PSIRTs. Records are stored in SQLite, and CVEs mentioned in advisories are extracted and linked.

## Sources

Seven sources are tracked over RSS/RDF:

| Slug | Source |
|---|---|
| `cisa` | CISA (US) — Alert, ICS Advisory, Cybersecurity Advisory |
| `cert-eu` | CERT-EU (EU) |
| `cert-fr-avis` / `cert-fr-alerte` | CERT-FR / ANSSI (France) |
| `jvn` | JVN / JPCERT/CC (Japan) |
| `msrc` | Microsoft MSRC |
| `cisco` | Cisco PSIRT |

Adding a source means adding one line to [`crawler/sources.py`](crawler/sources.py); the line lists the hosts its advisory links live on (`allowed_hosts`), and items pointing at any other host are skipped. Source research: [`docs/sources.md`](docs/sources.md).

## Setup

Dependencies are managed with [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
```

## Usage

```bash
uv run advcrawler --list-sources     # list sources
uv run advcrawler --source cisa      # a single source
uv run advcrawler --all              # every source
```

Data is written to `data/advisories.db` (SQLite), not tracked in git. A successful run exits 0 and a failure exits 1, so scheduled runs (cron/CI) can catch problems. Under `--all`, one source failing does not stop the others.

Optional: if `ADVCRAWLER_CONTACT` is set, a contact address is added to the User-Agent.

## Web API

A read-only JSON API (FastAPI) that the web front-end reads from. It is reachable from this machine only:

```bash
uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000
```

| Endpoint | Description |
|---|---|
| `GET /api/advisories?q=&source=&category=&from=&to=&sort=&limit=&offset=` | List + full-text search. `from`/`to` are the day the source reported (YYYY-MM-DD, inclusive); `sort` = `newest` (default) or `relevance`; `limit` is at most 100. |
| `GET /api/advisories/{id}` | One advisory, with its summary and CVEs. |
| `GET /api/cves/{cve_id}` | The advisories that mention a CVE (case-insensitive). |
| `GET /api/sources/health` | Each source's recent runs, last success time and consecutive failure count. |
| `POST /api/crawls` `{"source": "cisa"}` | Starts a crawl in the background (empty body = all sources). **Needs a session and the app's Origin.** 409 if one is already running. |
| `GET /api/crawls/current`, `GET /api/crawls/{id}` | Per-source progress of a job (queued / running / success / error / skipped). |

Interactive docs: `http://127.0.0.1:8000/docs`. The Next.js front-end that uses this API lives in `web/`; see [web/README.md](web/README.md) to run it. Set `ADVCRAWLER_DB` to use another database file. The data endpoints cannot write to the database (`PRAGMA query_only`).

### Passkey sign-in

Reading is open (to this machine only); managing keys and starting crawls need a sign-in with a passkey or security key. Crawls started from the web run in the background, one job at a time, sources in order; if cron is already crawling a source, that source is skipped. One user, one factor (possession).

```bash
uv run advcrawler-auth enroll        # single-use enrollment link (15 min): first key and lost-key recovery
uv run advcrawler-auth list          # registered keys
uv run advcrawler-auth revoke 3      # delete a key (its sessions end too)
uv run advcrawler-auth sign-out-all  # end every session
```

- Passkeys are bound to a domain name: open the UI at **http://localhost:3000** (`127.0.0.1` does not work).
- The session cookie is HttpOnly + SameSite=Strict and lasts 12 hours; the database stores only the token's SHA-256 hash. Every state-changing request has its `Origin` header checked.
- On a server, set `ADVCRAWLER_RP_ID` (the domain) and `ADVCRAWLER_ORIGIN` (`https://...`); cookies become `Secure` over HTTPS. Changing the domain means registering keys again.
- Endpoints: `GET /api/auth/session`, `POST /api/auth/{register,login}/{options,verify}`, `POST /api/auth/logout`, `GET /api/auth/credentials`, `DELETE /api/auth/credentials/{id}`.

## Schema

| Table | Purpose |
|---|---|
| `sources` | Sources (`cisa`, `cert-eu`, …) |
| `advisories` | Advisory records; `link` is unique (the dedupe key), `first_seen`/`last_seen` are tracked; `cves_checked_at`: when the CVEs were read from the detail document, for sources that need it (CERT-FR) |
| `cves` + `advisory_cves` | CVEs extracted from advisory titles and summaries (many-to-many) |
| `crawl_runs` | One row per run: status, new record count, error message |
| `advisories_fts` | FTS5 full-text index over title + summary; kept in sync by triggers, accent-insensitive |
| `passkey_credentials` | Passkey (WebAuthn) public keys for signing in to the web UI |

Full DDL: [`crawler/schema.sql`](crawler/schema.sql). Schema changes ship as `PRAGMA user_version` migrations ([`crawler/migrations.py`](crawler/migrations.py)) — existing databases are upgraded automatically.

The database opens in WAL mode, so cron and the web API can share the file without blocking each other. Only one run per source is allowed at a time; a second one is skipped with `CrawlInProgressError`. A `running` row older than 30 minutes is treated as interrupted.

## Roadmap

Next up, in priority order:

- **Historical backfill** — CISA's HTML listing spans 506 pages (~5060 advisories), an archive the RSS feed does not reach. Prerequisites: a delay between requests, resumability, progress tracking.
- **Conditional GET** (ETag / If-Modified-Since) — avoids a full download on every run; a clear win for the MSRC feed at ~4500 items.
- **Retry/backoff** — a transient network error currently fails the whole source.
- **CISA KEV (JSON/CSV) and ICS CSAF 2.0** — official machine-readable sources, far richer than RSS.
- **USOM / Turkish Cybersecurity Directorate** — an SPA, so it needs a headless browser.
- Widening the vendor list (Fortinet, Palo Alto, VMware, Oracle, Adobe …).

Details and open questions: [`docs/sources.md`](docs/sources.md).

## Development

```bash
uv run --group dev pytest      # tests (no network needed, they run on fixtures)
uv run --group dev ruff check .
cd web && npm run test:e2e    # end-to-end browser tests (see web/README.md)
```

## Structure

```
crawler/
  cli.py           # command-line interface
  pipeline.py      # per-source run flow (fetch -> parse -> derive -> store)
  sources.py       # source definitions
  rss.py           # RSS 2.0 / RDF parsing (namespace-agnostic)
  cve.py           # CVE id extraction
  cisa.py          # CISA-specific: category derivation + HTML scraper (for backfill)
  db.py            # SQLite persistence
  queries.py       # read-only queries behind the web API
  api.py           # FastAPI app (for the web front-end)
  auth.py          # passkey (WebAuthn) sign-in
  auth_store.py    # key, session and enrollment-token storage
  auth_cli.py      # advcrawler-auth (enrollment link, recovery)
  crawl_jobs.py    # crawls started from the web (background, one job at a time)
  migrations.py    # schema migrations
  schema.sql       # table definitions
  http_client.py   # shared HTTP client (User-Agent)
  errors.py        # CrawlerError hierarchy
tests/             # fixtures are real feed/HTML snapshots
data/              # SQLite file (not tracked in git)
docs/sources.md    # source research
web/               # Next.js front-end (web/README.md)
```
