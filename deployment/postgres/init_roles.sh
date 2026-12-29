#!/bin/sh
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v ingest_pw="$GFT_INGEST_PASSWORD" \
  -v reader_pw="$GFT_READER_PASSWORD" \
  -v config_pw="$GFT_CONFIG_PASSWORD" \
  -v eval_pw="$GFT_EVAL_PASSWORD" <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

SELECT 'CREATE ROLE gft_ingest_role LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_ingest_role') \gexec
ALTER ROLE gft_ingest_role WITH PASSWORD :'ingest_pw';

SELECT 'CREATE ROLE gft_reader_role LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_reader_role') \gexec
ALTER ROLE gft_reader_role WITH PASSWORD :'reader_pw';

SELECT 'CREATE ROLE gft_config_role LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_config_role') \gexec
ALTER ROLE gft_config_role WITH PASSWORD :'config_pw';

SELECT 'CREATE ROLE gft_eval_role LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_eval_role') \gexec
ALTER ROLE gft_eval_role WITH PASSWORD :'eval_pw';
SQL
