-- What is actually served for a learned site, one version per change, so a bad one can be taken
-- back; and how well each way of finding an element has worked.

CREATE TABLE releases (
  id        bigserial PRIMARY KEY,
  product   text NOT NULL,
  workspace text NOT NULL,
  version   integer NOT NULL,
  hash      text NOT NULL,
  content   text NOT NULL,                  -- never edited
  at        double precision NOT NULL,
  retired   integer NOT NULL DEFAULT 0,
  UNIQUE (product, workspace, version)
);

CREATE TABLE locator_outcomes (             -- per customer: the shared layer can't be written by one
  workspace  text NOT NULL,
  element_id bigint NOT NULL REFERENCES elements ON DELETE CASCADE,
  locator    text NOT NULL,
  worked     integer NOT NULL DEFAULT 0,
  failed     integer NOT NULL DEFAULT 0,
  PRIMARY KEY (workspace, element_id, locator)
);

GRANT SELECT, INSERT, UPDATE, DELETE ON releases, locator_outcomes TO airhail_tenant;
GRANT USAGE ON SEQUENCE releases_id_seq TO airhail_tenant;
ALTER TABLE releases ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON releases TO airhail_tenant USING (workspace = current_setting('airhail.workspace', true));
ALTER TABLE locator_outcomes ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON locator_outcomes TO airhail_tenant USING (workspace = current_setting('airhail.workspace', true));
