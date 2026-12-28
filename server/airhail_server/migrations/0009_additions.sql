-- A list of changes made by voice, and a warning when an app nears its monthly limit.

CREATE TABLE changes (
  id    bigserial PRIMARY KEY,
  at    double precision NOT NULL,
  app   text NOT NULL,
  who   text NOT NULL,                 -- the same scrambled id as in commands
  title text NOT NULL                  -- a title the app declared, never words off a page
);
CREATE INDEX changes_app_at ON changes (app, at);
GRANT SELECT, INSERT, UPDATE, DELETE ON changes TO airhail_tenant;
GRANT USAGE ON SEQUENCE changes_id_seq TO airhail_tenant;
ALTER TABLE changes ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON changes TO airhail_tenant USING ('app:' || app = current_setting('airhail.workspace', true));

-- The last limit warning sent, as "2026-12:080", so each is sent once a month.
ALTER TABLE organisations ADD COLUMN limit_warned text NOT NULL DEFAULT '';
