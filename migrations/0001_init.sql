CREATE TABLE companies (
    id   smallint PRIMARY KEY,
    name text NOT NULL UNIQUE
);

-- Only a SHA-256 of each bearer token is stored. Role is derived server-side.
CREATE TABLE credentials (
    token_hash text PRIMARY KEY,
    label      text NOT NULL UNIQUE,
    company_id smallint NOT NULL REFERENCES companies(id),
    role       text NOT NULL CHECK (role IN ('feed', 'operations', 'finance'))
);

-- Current state of each document, scoped by company.
CREATE TABLE documents (
    company_id  smallint NOT NULL REFERENCES companies(id),
    document_id text     NOT NULL,
    revision    integer  NOT NULL CHECK (revision > 0),
    withdrawn   boolean  NOT NULL,           -- tombstone marker
    supplier    text,
    visibility  text CHECK (visibility IN ('operations', 'finance')),
    excerpt     text,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, document_id),
    CHECK (withdrawn OR (supplier IS NOT NULL AND visibility IS NOT NULL AND excerpt IS NOT NULL))
);
CREATE INDEX documents_supplier_idx ON documents (company_id, lower(btrim(supplier)));

-- Append-only log of every accepted event (applied, stale, duplicate_revision).
CREATE TABLE events (
    company_id  smallint NOT NULL REFERENCES companies(id),
    event_id    text     NOT NULL,
    document_id text     NOT NULL,
    revision    integer  NOT NULL CHECK (revision > 0),
    payload     jsonb    NOT NULL,           -- exact validated event, for retry comparison
    outcome     text     NOT NULL CHECK (outcome IN ('applied', 'stale', 'duplicate_revision')),
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, event_id)
);
CREATE INDEX events_doc_rev_idx ON events (company_id, document_id, revision);
