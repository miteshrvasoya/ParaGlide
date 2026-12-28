-- Phrase memory, the opt-in "couldn't do that" report, and what each command cost the model.

-- A phrase that worked, to run without the model next time. The words are never stored: `hash` is a
-- keyed fingerprint of them, and only plans with no free text (no names) are kept.
CREATE TABLE phrases (
  app   text NOT NULL,
  who   text NOT NULL,                    -- the same scrambled id as in commands
  hash  text NOT NULL,
  calls text NOT NULL,                    -- screens and questions to open, as JSON
  at    double precision NOT NULL,        -- when last used
  PRIMARY KEY (app, who, hash)
);
GRANT SELECT, INSERT, UPDATE, DELETE ON phrases TO airhail_tenant;
ALTER TABLE phrases ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON phrases TO airhail_tenant USING ('app:' || app = current_setting('airhail.workspace', true));

-- Off unless the account's admin switches it on: keep the words of requests nothing could do.
ALTER TABLE organisations ADD COLUMN keep_unmet boolean NOT NULL DEFAULT false;

ALTER TABLE commands ADD COLUMN tokens_in integer NOT NULL DEFAULT 0;
ALTER TABLE commands ADD COLUMN tokens_out integer NOT NULL DEFAULT 0;
ALTER TABLE commands ADD COLUMN model text NOT NULL DEFAULT '';
