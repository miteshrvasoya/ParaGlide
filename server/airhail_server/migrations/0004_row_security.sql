-- Keeping customers apart. Work done for one customer switches to the role airhail_tenant with
-- airhail.workspace set to "app:<key>" (db.py). These policies then apply, whatever the query says.
-- With no workspace set, nothing of anybody's is visible.

DO $$ BEGIN
  CREATE ROLE airhail_tenant NOLOGIN NOSUPERUSER NOBYPASSRLS;
EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
END $$;
GRANT airhail_tenant TO CURRENT_USER;

DO $$ BEGIN
  EXECUTE format('GRANT USAGE ON SCHEMA %I TO airhail_tenant', current_schema());
END $$;
-- Only these tables. Accounts, keys, secrets and logs stay out of its reach.
GRANT SELECT, INSERT, UPDATE, DELETE ON
  commands, products, workspaces, screens, elements, observations, vocabulary, ext_tokens, ext_sites
  TO airhail_tenant;
GRANT USAGE ON SEQUENCE
  commands_id_seq, screens_id_seq, elements_id_seq, observations_id_seq, ext_tokens_id_seq
  TO airhail_tenant;

ALTER TABLE commands ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON commands TO airhail_tenant
  USING ('app:' || app = current_setting('airhail.workspace', true));

ALTER TABLE products ENABLE ROW LEVEL SECURITY;
CREATE POLICY shared_read ON products FOR SELECT TO airhail_tenant USING (visibility = 'shared');
CREATE POLICY own ON products TO airhail_tenant
  USING (owner_workspace <> '' AND owner_workspace = current_setting('airhail.workspace', true));

ALTER TABLE screens ENABLE ROW LEVEL SECURITY;
CREATE POLICY shared_read ON screens FOR SELECT TO airhail_tenant USING (workspace = '');
CREATE POLICY own ON screens TO airhail_tenant
  USING (workspace <> '' AND workspace = current_setting('airhail.workspace', true));

-- An element belongs to whoever its screen belongs to. The screens policies apply inside EXISTS.
ALTER TABLE elements ENABLE ROW LEVEL SECURITY;
CREATE POLICY visible_read ON elements FOR SELECT TO airhail_tenant
  USING (EXISTS (SELECT 1 FROM screens s WHERE s.id = screen_id));
CREATE POLICY own ON elements TO airhail_tenant
  USING (EXISTS (SELECT 1 FROM screens s WHERE s.id = screen_id AND s.workspace <> ''
                 AND s.workspace = current_setting('airhail.workspace', true)));

ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON workspaces TO airhail_tenant
  USING (id = current_setting('airhail.workspace', true));

ALTER TABLE observations ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON observations TO airhail_tenant
  USING (workspace = current_setting('airhail.workspace', true));

ALTER TABLE vocabulary ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON vocabulary TO airhail_tenant
  USING (workspace = current_setting('airhail.workspace', true));

ALTER TABLE ext_tokens ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON ext_tokens TO airhail_tenant
  USING (workspace = current_setting('airhail.workspace', true));

ALTER TABLE ext_sites ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON ext_sites TO airhail_tenant
  USING (workspace = current_setting('airhail.workspace', true));
