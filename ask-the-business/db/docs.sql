-- Loads docs/company/*.md, split at "## " headings, and sets who can read each section.
-- Runs after roles.sql. Safe to run again after a document changes.
-- Run by: Postgres on first start, or by hand to reload documents (see README.md).
-- Read by: list_sections(), open_section() and search() in database.py.
-- Without it: there would be no docs.sections table, so the document tools would fail.

DROP SCHEMA IF EXISTS docs CASCADE;
-- A schema of their own: run_query and describe_tables only reach the public schema.
CREATE SCHEMA docs;

CREATE TABLE docs.sections (
    file_name     text NOT NULL,
    section_no    int  NOT NULL,
    heading       text NOT NULL,
    -- Shown in the list of documents. Not searched.
    summary       text NOT NULL CHECK (length(summary) <= 200),
    -- Keeps every search result small.
    passage       text NOT NULL CHECK (length(passage) <= 2000),
    allowed_roles text[] NOT NULL CHECK (
        cardinality(allowed_roles) > 0
        AND allowed_roles <@ ARRAY['sales', 'operations', 'finance']
    ),
    search        tsvector NOT NULL,
    PRIMARY KEY (file_name, section_no),
    -- A section is opened by file and heading.
    UNIQUE (file_name, heading)
);
-- No search index: there are a few rows, and an index would be upkeep for no gain.

-- Row-level security: a role sees only the sections that name it. The database filters,
-- so listing, opening, searching and direct SQL all follow the same rule.
ALTER TABLE docs.sections ENABLE ROW LEVEL SECURITY;
CREATE POLICY allowed_role ON docs.sections FOR SELECT TO sales, finance, operations
    USING (current_user = ANY (allowed_roles));
GRANT USAGE ON SCHEMA docs TO sales, finance, operations;
GRANT SELECT ON docs.sections TO sales, finance, operations;

-- A document needs a "# Title", an "Allowed roles:" line and at least one "## " heading,
-- and each heading needs a "Summary:" line under it.
-- Text above the first "## " heading is not searchable.
-- In: a file name and its text. Out: nothing; it replaces that file's rows.
-- Why: one row per section, so each can be listed, opened and hidden on its own.
CREATE FUNCTION docs.load(file text, content text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    body  text := replace(content, chr(13), '');
    title text := (regexp_match(body, '^# (.+)$', 'n'))[1];
    roles text[] := regexp_split_to_array(
        trim((regexp_match(body, '^Allowed roles:(.+)$', 'n'))[1]), '\s*,\s*');
BEGIN
    IF title IS NULL OR roles IS NULL THEN
        RAISE EXCEPTION '% needs a title and an "Allowed roles:" line', file;
    END IF;
    DELETE FROM docs.sections WHERE file_name = file;
    INSERT INTO docs.sections
    SELECT file, part.number - 1, s.heading,
           trim((regexp_match(s.body_text, '^Summary:(.+)$', 'n'))[1]),
           p.passage, roles,
           to_tsvector('english', title || ' ' || s.heading || ' ' || p.passage)
    FROM regexp_split_to_table(body, '^## ', 'n') WITH ORDINALITY AS part(text, number)
    CROSS JOIN LATERAL (
        SELECT trim(split_part(part.text, chr(10), 1)) AS heading,
               substr(part.text, strpos(part.text, chr(10)) + 1) AS body_text
    ) AS s
    CROSS JOIN LATERAL (
        SELECT trim(E' \n' FROM regexp_replace(s.body_text, '^Summary:.*$', '', 'n')) AS passage
    ) AS p
    WHERE part.number > 1;
    IF NOT FOUND THEN
        RAISE EXCEPTION '% has no "## " heading', file;
    END IF;
END $$;
-- The three server logins cannot call the loader.
REVOKE EXECUTE ON FUNCTION docs.load(text, text) FROM PUBLIC;

-- Loads every .md file in the folder that docker-compose.yml mounts.
SELECT docs.load(name, pg_read_file('/company-docs/' || name))
FROM pg_ls_dir('/company-docs') AS name
WHERE name LIKE '%.md';
