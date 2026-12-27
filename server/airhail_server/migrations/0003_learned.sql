-- What AirHail learned about websites (what model.db held), in the same shape. A workspace is
-- "app:<key>"; "" is the shared layer. Releases, locator records and phrases come with the next steps.

CREATE TABLE products (
  id text PRIMARY KEY, name text NOT NULL, host_patterns text NOT NULL DEFAULT '[]',
  visibility text NOT NULL DEFAULT 'shared', owner_workspace text NOT NULL DEFAULT '',
  status text NOT NULL DEFAULT 'active', created double precision NOT NULL
);

CREATE TABLE workspaces (
  id text PRIMARY KEY, share integer NOT NULL DEFAULT 1, created double precision NOT NULL
);

CREATE TABLE screens (
  id bigserial PRIMARY KEY, product text NOT NULL, workspace text NOT NULL DEFAULT '', key text NOT NULL,
  title text NOT NULL DEFAULT '', group_path text NOT NULL DEFAULT '', route text NOT NULL DEFAULT '',
  kind text NOT NULL DEFAULT 'other', signature text NOT NULL DEFAULT '', columns text NOT NULL DEFAULT '[]',
  filters text NOT NULL DEFAULT '[]', source text NOT NULL DEFAULT 'extension', rank integer NOT NULL DEFAULT 1,
  seen integer NOT NULL DEFAULT 0, tenants integer NOT NULL DEFAULT 1, drift integer NOT NULL DEFAULT 0,
  first_seen double precision NOT NULL, last_seen double precision NOT NULL, stale integer NOT NULL DEFAULT 0,
  UNIQUE (product, workspace, key)
);

CREATE TABLE elements (
  id bigserial PRIMARY KEY, screen_id bigint NOT NULL REFERENCES screens ON DELETE CASCADE,
  key text NOT NULL, kind text NOT NULL, role text NOT NULL DEFAULT '', label text NOT NULL DEFAULT '',
  type text NOT NULL DEFAULT '', required integer NOT NULL DEFAULT 0, risk text NOT NULL DEFAULT 'confirm',
  options text, locators text NOT NULL DEFAULT '[]', source text NOT NULL DEFAULT 'extension',
  rank integer NOT NULL DEFAULT 1, seen integer NOT NULL DEFAULT 0, missed integer NOT NULL DEFAULT 0,
  last_seen double precision NOT NULL, stale integer NOT NULL DEFAULT 0, UNIQUE (screen_id, key)
);

CREATE TABLE observations (
  id bigserial PRIMARY KEY, product text NOT NULL, workspace text NOT NULL,
  at double precision NOT NULL, signature text NOT NULL, payload text NOT NULL
);
CREATE INDEX observations_at ON observations (at);

CREATE TABLE vocabulary (
  workspace text NOT NULL, product text NOT NULL, value text NOT NULL, added double precision NOT NULL,
  PRIMARY KEY (workspace, product, value)
);

CREATE TABLE ext_tokens (
  id bigserial PRIMARY KEY, hash text NOT NULL UNIQUE, workspace text NOT NULL,
  label text NOT NULL DEFAULT '', created double precision NOT NULL, last_used double precision NOT NULL DEFAULT 0
);

CREATE TABLE ext_sites (
  token bigint NOT NULL REFERENCES ext_tokens ON DELETE CASCADE, workspace text NOT NULL, site text NOT NULL,
  at double precision NOT NULL, PRIMARY KEY (token, site)
);
