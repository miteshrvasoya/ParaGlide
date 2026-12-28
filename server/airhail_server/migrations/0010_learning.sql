-- Going back to an earlier version of what was learned, and saying when a site stops matching.

CREATE TABLE release_pins (             -- serve this version until the customer says otherwise
  workspace text NOT NULL,
  product   text NOT NULL,
  version   integer NOT NULL,
  PRIMARY KEY (workspace, product)
);

CREATE TABLE site_alerts (              -- something learned that a browser couldn't find
  workspace text NOT NULL,
  product   text NOT NULL,
  screen    text NOT NULL,              -- the learned screen's title
  label     text NOT NULL,              -- the field or button, "" for the screen itself
  at        double precision NOT NULL,
  mailed    double precision NOT NULL DEFAULT 0,
  PRIMARY KEY (workspace, product, screen, label)
);

GRANT SELECT, INSERT, UPDATE, DELETE ON release_pins, site_alerts TO airhail_tenant;
ALTER TABLE release_pins ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON release_pins TO airhail_tenant USING (workspace = current_setting('airhail.workspace', true));
ALTER TABLE site_alerts ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON site_alerts TO airhail_tenant USING (workspace = current_setting('airhail.workspace', true));
