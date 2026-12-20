#!/bin/sh
# User-space PostgreSQL 18 for RecallDesk, no sudo: official Ubuntu archive packages, unpacked into ~/.local/pg18.
# (If you already have Postgres, skip this and set RECALLDESK_PG_HOST/PORT/USER/DB and RECALLDESK_PSQL.)
set -e
R="$HOME/.local/pg18"; D="$HOME/.local/share/recalldesk-pg"; DL="$HOME/.cache/recalldesk-pgdeb"
B="$R/usr/lib/postgresql/18/bin"; export LD_LIBRARY_PATH="$R/usr/lib/x86_64-linux-gnu"
if [ ! -x "$B/postgres" ]; then
  mkdir -p "$DL" "$R"; cd "$DL"
  apt-get download postgresql-18 postgresql-client-18 libpq5 libnuma1 liburing2 libxslt1.1   # signed Ubuntu archive
  for f in *.deb; do dpkg-deb -x "$f" "$R"; done
fi
if [ ! -f "$D/PG_VERSION" ]; then "$B/initdb" -D "$D" -U recalldesk --auth=trust -E UTF8 --locale=C.UTF-8; fi
mkdir -p "$HOME/.cache/recalldesk-pgsock"
"$B/pg_ctl" -D "$D" -l "$D/../recalldesk-pg.log" -o "-p 55432 -k $HOME/.cache/recalldesk-pgsock -c listen_addresses=127.0.0.1" status >/dev/null 2>&1 || \
  "$B/pg_ctl" -D "$D" -l "$D/../recalldesk-pg.log" -o "-p 55432 -k $HOME/.cache/recalldesk-pgsock -c listen_addresses=127.0.0.1" start
"$B/psql" -h 127.0.0.1 -p 55432 -U recalldesk -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='recalldesk'" | grep -q 1 || \
  "$B/createdb" -h 127.0.0.1 -p 55432 -U recalldesk recalldesk
"$B/psql" -h 127.0.0.1 -p 55432 -U recalldesk -d recalldesk -Atc "SELECT version()"
