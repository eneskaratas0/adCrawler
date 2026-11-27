-- AdvCrawler şeması. Idempotent: her açılışta güvenle çalıştırılabilir.

CREATE TABLE IF NOT EXISTS sources (
    id         INTEGER PRIMARY KEY,
    slug       TEXT NOT NULL UNIQUE,          -- 'cisa', 'cert-eu', 'msrc'
    name       TEXT NOT NULL,                 -- 'CISA (ABD)'
    url        TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS advisories (
    id            INTEGER PRIMARY KEY,
    source_id     INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    link          TEXT NOT NULL UNIQUE,       -- tekilleştirme anahtarı
    title         TEXT NOT NULL,
    published_at  TEXT,                       -- ISO 8601, kaynağın bildirdiği tarih
    category      TEXT,                       -- 'Alert', 'Cybersecurity Advisory'
    advisory_code TEXT,                       -- 'AA26-237A' (varsa)
    summary       TEXT,                       -- feed description'ı (CVE'ler buradan çıkarılır)
    first_seen    TEXT NOT NULL,              -- crawler'ın ilk gördüğü an
    last_seen     TEXT NOT NULL,              -- listede en son görüldüğü an
    cves_checked_at TEXT                      -- detay belgesinden CVE'ler alındı (DetailCves)
);

CREATE INDEX IF NOT EXISTS idx_advisories_source    ON advisories(source_id);
CREATE INDEX IF NOT EXISTS idx_advisories_published ON advisories(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_advisories_code      ON advisories(advisory_code);

-- CVE ilişkisi: advisory başlık ve özetlerinden çıkarılan CVE'ler (çoka-çok).
CREATE TABLE IF NOT EXISTS cves (
    id     INTEGER PRIMARY KEY,
    cve_id TEXT NOT NULL UNIQUE                -- 'CVE-2026-1234'
);

CREATE TABLE IF NOT EXISTS advisory_cves (
    advisory_id INTEGER NOT NULL REFERENCES advisories(id) ON DELETE CASCADE,
    cve_id      INTEGER NOT NULL REFERENCES cves(id) ON DELETE CASCADE,
    PRIMARY KEY (advisory_id, cve_id)
);

-- Ters yön sorgu için: 'şu CVE hangi advisory'lerde geçiyor'
CREATE INDEX IF NOT EXISTS idx_advisory_cves_cve ON advisory_cves(cve_id);

-- Her çalıştırmanın kaydı: zamanlanmış çalışmada "ne zaman bozuldu" sorusunu cevaplar.
CREATE TABLE IF NOT EXISTS crawl_runs (
    id            INTEGER PRIMARY KEY,
    source_id     INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL
                  CHECK (status IN ('running', 'success', 'error', 'interrupted')),
    new_count     INTEGER,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_crawl_runs_source ON crawl_runs(source_id, started_at DESC);

-- Tam metin arama (web arayüzü). External-content: metin advisories'te kalır, FTS yalnızca
-- indeksi tutar; tetikleyiciler senkron tutar. migrations.FTS_STATEMENTS ile aynı olmalı.
-- remove_diacritics: 'securite' araması CERT-FR'ın 'sécurité'sini bulur.
CREATE VIRTUAL TABLE IF NOT EXISTS advisories_fts USING fts5(
    title, summary,
    content = 'advisories', content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS advisories_fts_ai AFTER INSERT ON advisories BEGIN
    INSERT INTO advisories_fts (rowid, title, summary)
    VALUES (new.id, new.title, new.summary);
END;

CREATE TRIGGER IF NOT EXISTS advisories_fts_ad AFTER DELETE ON advisories BEGIN
    INSERT INTO advisories_fts (advisories_fts, rowid, title, summary)
    VALUES ('delete', old.id, old.title, old.summary);
END;

-- Upsert her çalıştırmada title/summary'yi SET eder; WHEN, değişmeyen satırda indeksi
-- yeniden yazmayı önler (MSRC'de ~4800 satır).
CREATE TRIGGER IF NOT EXISTS advisories_fts_au AFTER UPDATE OF title, summary ON advisories
WHEN old.title IS NOT new.title OR old.summary IS NOT new.summary BEGIN
    INSERT INTO advisories_fts (advisories_fts, rowid, title, summary)
    VALUES ('delete', old.id, old.title, old.summary);
    INSERT INTO advisories_fts (rowid, title, summary)
    VALUES (new.id, new.title, new.summary);
END;

-- Web arayüzü girişi için passkey (WebAuthn) anahtarları. Tek kullanıcı; yalnızca açık anahtar
-- saklanır. rp_id alan adına bağlıdır: sunucuya geçişte anahtarlar yeniden kaydedilir.
-- migrations.PASSKEY_TABLE ile aynı olmalı.
CREATE TABLE IF NOT EXISTS passkey_credentials (
    id            INTEGER PRIMARY KEY,
    credential_id BLOB NOT NULL UNIQUE,          -- authenticator'ın verdiği kimlik
    public_key    BLOB NOT NULL,                 -- COSE biçiminde açık anahtar
    sign_count    INTEGER NOT NULL DEFAULT 0,    -- klonlanmış anahtar tespiti için
    user_handle   BLOB NOT NULL,                 -- kayıtta verilen WebAuthn user.id
    rp_id         TEXT NOT NULL,                 -- 'localhost', ileride sunucu alan adı
    transports    TEXT,                          -- JSON: ["usb", "internal"]
    label         TEXT NOT NULL,                 -- 'Windows Hello', 'YubiKey'
    created_at    TEXT NOT NULL,
    last_used_at  TEXT
);

-- Web oturumları. Çerezde rastgele bir belirteç durur; burada yalnızca SHA-256 özeti
-- saklanır (veritabanı sızarsa oturumlar çalınamaz). Anahtar silinince oturumları da biter.
-- migrations.AUTH_TABLES ile aynı olmalı.
CREATE TABLE IF NOT EXISTS auth_sessions (
    id            INTEGER PRIMARY KEY,
    token_hash    BLOB NOT NULL UNIQUE,
    credential_id INTEGER NOT NULL REFERENCES passkey_credentials(id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL,
    expires_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_auth_sessions_credential ON auth_sessions(credential_id);

-- Tek kullanımlık anahtar kayıt bağlantıları (`advcrawler-auth enroll`). İlk anahtarı
-- eklemenin ve anahtar kaybında kurtarmanın tek yolu: bu makinede terminal erişimi ister.
CREATE TABLE IF NOT EXISTS auth_enrollment_tokens (
    id         INTEGER PRIMARY KEY,
    token_hash BLOB NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at    TEXT
);
