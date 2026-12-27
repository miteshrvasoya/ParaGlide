-- The person pressed "That was wrong" on the reply.
ALTER TABLE commands ADD COLUMN wrong integer NOT NULL DEFAULT 0;
