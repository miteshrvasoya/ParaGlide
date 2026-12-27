-- One row per command (what stats.db held). Times are seconds since 1970, as the server counts them.

CREATE TABLE commands (
  id     bigserial,
  at     double precision NOT NULL,
  app    text NOT NULL,                 -- the key it was given with
  result text NOT NULL,
  reason text NOT NULL,
  path   text NOT NULL,
  voice  integer NOT NULL,
  ms     integer,
  who    text NOT NULL,                 -- a scrambled id, only for counting people
  kind   text NOT NULL,
  target text NOT NULL,
  text   text,                          -- only for failures, and only if the owner turns it on
  PRIMARY KEY (id)
);
CREATE INDEX commands_app_at ON commands (app, at);

CREATE TABLE meta (name text PRIMARY KEY, value text NOT NULL);
