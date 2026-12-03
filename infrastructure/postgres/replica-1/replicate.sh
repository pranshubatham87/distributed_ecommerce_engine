#!/usr/bin/env bash
set -e
if [ ! -s "$PGDATA/PG_VERSION" ]; then
    PGPASSWORD=replicator_pass pg_basebackup -h "$PRIMARY_HOST" -D "$PGDATA" -U replicator -v -P -R -X stream
fi
