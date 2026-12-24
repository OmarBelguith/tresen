#!/bin/sh
# The app gets its own role without superuser rights. Only then does Postgres itself keep companies apart.
set -e
psql -v ON_ERROR_STOP=1 -v password="$TRESEN_DB_PASSWORD" -U postgres <<'SQL'
CREATE ROLE tresen LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'password';
CREATE DATABASE tresen OWNER tresen;
SQL
