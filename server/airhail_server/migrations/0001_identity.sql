-- Accounts, organisations, apps and keys: what the single `apps` table of keys.db held.
-- An existing app becomes one account, one organisation, one app and one key, keeping its key.

CREATE TABLE accounts (                 -- someone (or something) that signs in
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email         text UNIQUE,            -- none for an app the operator made
  password_hash text NOT NULL DEFAULT '',
  name          text NOT NULL DEFAULT '',
  created_at    timestamptz NOT NULL DEFAULT now(),
  disabled_at   timestamptz
);

CREATE TABLE organisations (            -- the tenant: an ERP company, or one customer
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind            text NOT NULL CHECK (kind IN ('business', 'personal')),
  name            text NOT NULL,
  plan            text NOT NULL DEFAULT '',
  monthly_limit   integer NOT NULL DEFAULT 0 CHECK (monthly_limit >= 0),   -- 0: no limit
  paused          boolean NOT NULL DEFAULT false,
  share_structure boolean NOT NULL DEFAULT false,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memberships (
  account_id uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
  org_id     uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  role       text NOT NULL DEFAULT 'owner' CHECK (role IN ('owner', 'member')),
  PRIMARY KEY (account_id, org_id)
);

CREATE TABLE apps (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  name            text NOT NULL,
  allowed_origins text[] NOT NULL,
  disabled_at     timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  changed_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX apps_org ON apps (org_id);

CREATE TABLE api_keys (
  key        text PRIMARY KEY,
  app_id     uuid NOT NULL REFERENCES apps ON DELETE CASCADE,
  secret     text NOT NULL DEFAULT '',  -- needed to check tokens; encrypted before hosting
  created_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz
);
CREATE INDEX api_keys_app ON api_keys (app_id);

CREATE TABLE audit_log (                -- outlives what it describes, so no foreign keys
  id      bigserial PRIMARY KEY,
  at      timestamptz NOT NULL DEFAULT now(),
  app_key text NOT NULL,
  action  text NOT NULL,
  note    text NOT NULL DEFAULT ''
);
CREATE INDEX audit_log_key ON audit_log (app_key, at DESC);

CREATE TABLE connection_log (           -- for the "is it working?" check
  at     timestamptz NOT NULL DEFAULT now(),
  key    text NOT NULL REFERENCES api_keys ON DELETE CASCADE,
  result text NOT NULL,
  origin text NOT NULL DEFAULT '',
  detail text NOT NULL DEFAULT ''
);
CREATE INDEX connection_log_key ON connection_log (key, at DESC);

CREATE TABLE app_manifests (            -- how much of itself an app last described
  key     text PRIMARY KEY REFERENCES api_keys ON DELETE CASCADE,
  at      timestamptz NOT NULL DEFAULT now(),
  origin  text NOT NULL,
  screens integer NOT NULL, queries integer NOT NULL, actions integer NOT NULL,
  tasks   integer NOT NULL, searches integer NOT NULL, names integer NOT NULL
);
