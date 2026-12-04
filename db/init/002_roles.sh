#!/bin/bash
# Two read-only roles:
#   fundsense_ro   used by the metrics and document tools (reads all data tables)
#   fundsense_sql  used ONLY by the text-to-SQL tool; SELECT on approved tables only
set -e
RO=${READONLY_USER:-fundsense_ro}; ROPW=${READONLY_PASSWORD:-fundsense_ro}
SQ=${SQL_USER:-fundsense_sql};     SQPW=${SQL_PASSWORD:-fundsense_sql}
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-SQL
  DO \$\$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$RO') THEN CREATE ROLE $RO LOGIN PASSWORD '$ROPW'; END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$SQ') THEN CREATE ROLE $SQ LOGIN PASSWORD '$SQPW'; END IF;
  END \$\$;
  GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO $RO, $SQ;
  GRANT USAGE ON SCHEMA public TO $RO, $SQ;
  REVOKE ALL ON ALL TABLES IN SCHEMA public FROM $RO, $SQ;

  GRANT SELECT ON schemes, nav_history, ter_history, benchmarks, benchmark_history, fund_metrics,
                  documents, chunks, latest_nav, latest_ter TO $RO;
  GRANT SELECT ON schemes, fund_metrics, latest_nav, latest_ter, ter_history, benchmarks TO $SQ;

  ALTER ROLE $RO SET default_transaction_read_only = on;
  ALTER ROLE $SQ SET default_transaction_read_only = on;
  ALTER ROLE $RO SET statement_timeout = '15s';
  ALTER ROLE $SQ SET statement_timeout = '5s';
SQL
