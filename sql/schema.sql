-- Cornpedia schema: field-corn inbreds, hybrids, protection, pedigrees, traits.
-- Every numeric metric is traceable via provenance / source columns.

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    url TEXT,
    retrieved_at TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS organizations (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    canonical TEXT NOT NULL UNIQUE,
    kind TEXT
);

CREATE TABLE IF NOT EXISTS inbreds (
    id INTEGER PRIMARY KEY,
    canonical_name TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    other_id TEXT,
    heterotic_group TEXT,
    heterotic_primary TEXT,
    germplasm_origin TEXT,
    pedigree_raw TEXT,
    pedigree_parse_ok INTEGER NOT NULL DEFAULT 0,
    female_parent_id INTEGER REFERENCES inbreds(id),
    male_parent_id INTEGER REFERENCES inbreds(id),
    maturity_raw TEXT,
    maturity_rm REAL,
    usage TEXT,
    protection_status TEXT NOT NULL DEFAULT 'never-protected',
    patent_status TEXT,
    pvp_status TEXT,
    n_patented_progeny INTEGER NOT NULL DEFAULT 0,
    n_patented_descendants INTEGER NOT NULL DEFAULT 0,
    n_commercial_hybrids INTEGER NOT NULL DEFAULT 0,
    n_hybrid_partners INTEGER NOT NULL DEFAULT 0,
    completeness REAL NOT NULL DEFAULT 0,
    is_stub INTEGER NOT NULL DEFAULT 0,
    crop_type TEXT NOT NULL DEFAULT 'field_corn',
    pool TEXT,
    g2f_typed INTEGER NOT NULL DEFAULT 0,
    g2f_context INTEGER NOT NULL DEFAULT 0,
    ss_frac REAL,
    nss_frac REAL,
    admixture REAL,
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_inbreds_pool ON inbreds(pool);
CREATE INDEX IF NOT EXISTS idx_inbreds_admixture ON inbreds(admixture DESC);

CREATE INDEX IF NOT EXISTS idx_inbreds_status ON inbreds(protection_status);
CREATE INDEX IF NOT EXISTS idx_inbreds_het ON inbreds(heterotic_primary);
CREATE INDEX IF NOT EXISTS idx_inbreds_origin ON inbreds(germplasm_origin);
CREATE INDEX IF NOT EXISTS idx_inbreds_progeny ON inbreds(n_patented_progeny DESC);
CREATE INDEX IF NOT EXISTS idx_inbreds_hybrids ON inbreds(n_commercial_hybrids DESC);
CREATE INDEX IF NOT EXISTS idx_inbreds_slug ON inbreds(slug);

CREATE TABLE IF NOT EXISTS aliases (
    id INTEGER PRIMARY KEY,
    inbred_id INTEGER NOT NULL REFERENCES inbreds(id),
    alias TEXT NOT NULL,
    alias_key TEXT NOT NULL,
    source_id INTEGER REFERENCES sources(id),
    UNIQUE (inbred_id, alias_key)
);
CREATE INDEX IF NOT EXISTS idx_aliases_key ON aliases(alias_key);

CREATE TABLE IF NOT EXISTS hybrids (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    name_key TEXT NOT NULL,
    pedigree_raw TEXT,
    female_id INTEGER REFERENCES inbreds(id),
    male_id INTEGER REFERENCES inbreds(id),
    female2_id INTEGER REFERENCES inbreds(id),
    male2_id INTEGER REFERENCES inbreds(id),
    female_name TEXT,
    male_name TEXT,
    maturity_raw TEXT,
    assignee TEXT,
    origin TEXT,
    inventors TEXT,
    accession_no TEXT,
    patent_no TEXT,
    application_no TEXT,
    application_date TEXT,
    issue_date TEXT,
    expiration_date TEXT,
    abandoned INTEGER NOT NULL DEFAULT 0,
    source_kind TEXT,
    crop_type TEXT NOT NULL DEFAULT 'field_corn'
);
CREATE INDEX IF NOT EXISTS idx_hybrids_key ON hybrids(name_key);
CREATE INDEX IF NOT EXISTS idx_hybrids_female ON hybrids(female_id);
CREATE INDEX IF NOT EXISTS idx_hybrids_male ON hybrids(male_id);

CREATE TABLE IF NOT EXISTS protection (
    id INTEGER PRIMARY KEY,
    inbred_id INTEGER REFERENCES inbreds(id),
    hybrid_id INTEGER REFERENCES hybrids(id),
    kind TEXT NOT NULL,
    number TEXT,
    application_no TEXT,
    accession_no TEXT,
    applicant TEXT,
    assignee TEXT,
    inventors TEXT,
    application_date TEXT,
    issue_date TEXT,
    certification_date TEXT,
    expiration_date TEXT,
    term_expiration_date TEXT,
    abandoned INTEGER NOT NULL DEFAULT 0,
    abandoned_reason TEXT,
    is_active INTEGER,
    source_id INTEGER REFERENCES sources(id),
    source_row INTEGER,
    CHECK (inbred_id IS NOT NULL OR hybrid_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_prot_inbred ON protection(inbred_id);
CREATE INDEX IF NOT EXISTS idx_prot_hybrid ON protection(hybrid_id);
CREATE INDEX IF NOT EXISTS idx_prot_number ON protection(number);

CREATE TABLE IF NOT EXISTS hybrid_links (
    id INTEGER PRIMARY KEY,
    inbred_id INTEGER NOT NULL REFERENCES inbreds(id),
    hybrid_id INTEGER REFERENCES hybrids(id),
    hybrid_name TEXT NOT NULL,
    other_parent_id INTEGER REFERENCES inbreds(id),
    other_parent_name TEXT,
    slot INTEGER,
    source_id INTEGER REFERENCES sources(id)
);
CREATE INDEX IF NOT EXISTS idx_hlinks_inbred ON hybrid_links(inbred_id);
CREATE INDEX IF NOT EXISTS idx_hlinks_other ON hybrid_links(other_parent_id);

CREATE TABLE IF NOT EXISTS pedigree_edges (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES inbreds(id),
    parent_id INTEGER REFERENCES inbreds(id),
    parent_name TEXT NOT NULL,
    role TEXT NOT NULL,
    contribution REAL,
    generation INTEGER NOT NULL DEFAULT 1,
    source_id INTEGER REFERENCES sources(id),
    raw_token TEXT
);
CREATE INDEX IF NOT EXISTS idx_ped_child ON pedigree_edges(child_id);
CREATE INDEX IF NOT EXISTS idx_ped_parent ON pedigree_edges(parent_id);

CREATE TABLE IF NOT EXISTS founder_contributions (
    inbred_id INTEGER NOT NULL REFERENCES inbreds(id),
    founder_id INTEGER NOT NULL REFERENCES inbreds(id),
    contribution REAL NOT NULL,
    method TEXT NOT NULL,
    PRIMARY KEY (inbred_id, founder_id, method)
);

CREATE TABLE IF NOT EXISTS traits (
    id INTEGER PRIMARY KEY,
    inbred_id INTEGER REFERENCES inbreds(id),
    hybrid_id INTEGER REFERENCES hybrids(id),
    trait_code TEXT NOT NULL,
    trait_name TEXT NOT NULL,
    value_num REAL,
    value_text TEXT,
    unit TEXT,
    category TEXT,
    environment TEXT,
    year TEXT,
    comparator TEXT,
    source_kind TEXT NOT NULL,
    source_ref TEXT,
    excerpt TEXT,
    confidence REAL,
    source_id INTEGER REFERENCES sources(id)
);
CREATE INDEX IF NOT EXISTS idx_traits_inbred ON traits(inbred_id);
CREATE INDEX IF NOT EXISTS idx_traits_code ON traits(trait_code);
CREATE INDEX IF NOT EXISTS idx_traits_hybrid ON traits(hybrid_id);

CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY,
    protection_id INTEGER REFERENCES protection(id),
    inbred_id INTEGER REFERENCES inbreds(id),
    hybrid_id INTEGER REFERENCES hybrids(id),
    text TEXT NOT NULL,
    kind TEXT
);

CREATE TABLE IF NOT EXISTS provenance (
    id INTEGER PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    field TEXT,
    source_id INTEGER REFERENCES sources(id),
    source_detail TEXT,
    retrieved_at TEXT,
    confidence REAL
);
CREATE INDEX IF NOT EXISTS idx_prov_entity ON provenance(entity_type, entity_id);

CREATE TABLE IF NOT EXISTS complementarity (
    inbred_id INTEGER NOT NULL REFERENCES inbreds(id),
    partner_id INTEGER NOT NULL REFERENCES inbreds(id),
    historical_hybrids INTEGER NOT NULL DEFAULT 0,
    genomic_complement REAL,
    expected_het REAL,
    dominance_potential REAL,
    predicted_yield REAL,
    score REAL,
    method TEXT NOT NULL,
    PRIMARY KEY (inbred_id, partner_id, method)
);

CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY,
    female_id INTEGER REFERENCES inbreds(id),
    male_id INTEGER REFERENCES inbreds(id),
    hybrid_id INTEGER REFERENCES hybrids(id),
    env_key TEXT,
    env_name TEXT,
    trait TEXT,
    predicted_value REAL,
    unit TEXT,
    confidence REAL,
    method TEXT,
    as_of TEXT
);
CREATE INDEX IF NOT EXISTS idx_pred_env ON predictions(env_key);
CREATE INDEX IF NOT EXISTS idx_pred_parents ON predictions(female_id, male_id);

CREATE TABLE IF NOT EXISTS g2f_plots (
    id INTEGER PRIMARY KEY,
    year INTEGER,
    location TEXT,
    state TEXT,
    pedigree TEXT,
    female_id INTEGER REFERENCES inbreds(id),
    male_id INTEGER REFERENCES inbreds(id),
    tester TEXT,
    yield_bu REAL,
    moisture REAL,
    test_weight REAL,
    root_lodging REAL,
    stalk_lodging REAL,
    green_snap REAL,
    anthesis_days REAL,
    silk_days REAL,
    plant_height REAL,
    ear_height REAL,
    source_file TEXT
);
CREATE INDEX IF NOT EXISTS idx_g2f_parents ON g2f_plots(female_id, male_id);
CREATE INDEX IF NOT EXISTS idx_g2f_year ON g2f_plots(year);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    n_inbreds INTEGER,
    n_hybrids INTEGER,
    n_traits INTEGER,
    notes TEXT
);

-- Catalog search uses indexed columns + LIKE (4–6k rows). An FTS5
-- content-linked table is omitted so ingest cannot desync the file.
