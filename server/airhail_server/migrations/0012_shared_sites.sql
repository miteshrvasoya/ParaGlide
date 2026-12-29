-- Layouts of websites are kept once for everybody, so new accounts share unless they switch it off.
-- Accounts that exist keep what they have.
ALTER TABLE workspaces ALTER COLUMN share SET DEFAULT 1;
