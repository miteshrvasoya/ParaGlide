-- Email confirmation, password reset, and sharing of learned layouts off unless chosen.

ALTER TABLE accounts ADD COLUMN verified_at timestamptz;
UPDATE accounts SET verified_at = created_at;       -- accounts made before this stay as they are

CREATE TABLE email_tokens (                         -- links sent by email; only a hash is kept
  hash       text PRIMARY KEY,
  account_id uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
  kind       text NOT NULL CHECK (kind IN ('verify', 'reset')),
  expires    timestamptz NOT NULL
);

-- It used to be on unless switched off, so nothing on record shows anyone chose it.
ALTER TABLE workspaces ALTER COLUMN share SET DEFAULT 0;
UPDATE workspaces SET share = 0;
