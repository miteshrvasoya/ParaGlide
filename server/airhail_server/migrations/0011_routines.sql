-- "My commands": a phrase that stands for a list of commands. Written by the account holder.

CREATE TABLE routines (
  id     bigserial PRIMARY KEY,
  app    text NOT NULL,
  phrase text NOT NULL,                -- may hold {variables}
  steps  text NOT NULL,                -- JSON list of commands
  at     double precision NOT NULL
);
CREATE INDEX routines_app ON routines (app);
GRANT SELECT, INSERT, UPDATE, DELETE ON routines TO airhail_tenant;
GRANT USAGE ON SEQUENCE routines_id_seq TO airhail_tenant;
ALTER TABLE routines ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON routines TO airhail_tenant USING ('app:' || app = current_setting('airhail.workspace', true));
