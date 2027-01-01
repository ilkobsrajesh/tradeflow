#!/usr/bin/env bash
# Creates or updates the read-only Postgres role assistant_ro and the secret ai/assistant-db.
# Asks for the password with a hidden prompt; it is never printed and never in Git. Safe to run again.
set -euo pipefail
CTX=kind-tradeflow
read -rsp "New password for assistant_ro (letters and digits, 20 or more): " PW; echo
read -rsp "Same password again: " PW2; echo
[ "${PW}" = "${PW2}" ] || { echo "Passwords differ, nothing changed"; exit 1; }
[[ "${PW}" =~ ^[A-Za-z0-9]{20,}$ ]] || { echo "Use 20 or more letters and digits, nothing changed"; exit 1; }

kubectl --context "${CTX}" -n tradeflow exec -i postgres-0 -- \
  sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d tradeflow' <<SQL
select 'create role assistant_ro' where not exists (select from pg_roles where rolname = 'assistant_ro') \gexec
alter role assistant_ro with login nosuperuser nocreatedb nocreaterole connection limit 10 password '${PW}';
alter role assistant_ro set default_transaction_read_only = on;
alter role assistant_ro set statement_timeout = '5s';
grant connect on database tradeflow to assistant_ro;
grant usage on schema public to assistant_ro;
grant select on orders, settlements, margin_results to assistant_ro;
SQL

printf '%s' "${PW}" | kubectl --context "${CTX}" -n ai create secret generic assistant-db \
  --from-literal=PGUSER=assistant_ro --from-file=PGPASSWORD=/dev/stdin --dry-run=client -o yaml \
  | kubectl --context "${CTX}" apply -f - >/dev/null
unset PW PW2
echo "Role assistant_ro and secret ai/assistant-db are ready"
