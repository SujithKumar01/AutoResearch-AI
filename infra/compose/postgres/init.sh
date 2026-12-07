#!/bin/sh
# Runs once, on first start of an empty data volume (docker-entrypoint-initdb.d).
# Creates least-privilege roles: owner (migrations), app (DML only), mlflow (its own database).
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_pw="$AR_PG_APP_PASSWORD" -v mlflow_pw="$AR_PG_MLFLOW_PASSWORD" <<'SQL'
CREATE ROLE autoresearch_app LOGIN PASSWORD :'app_pw';
GRANT CONNECT ON DATABASE autoresearch TO autoresearch_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE ROLE mlflow LOGIN PASSWORD :'mlflow_pw';
CREATE DATABASE mlflow OWNER mlflow;
SQL
