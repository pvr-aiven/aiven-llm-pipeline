#!/usr/bin/env bash
# Create the ingest pipeline, the index and the search pipeline. Idempotent.
# OS_URI comes from Terraform (https://user:password@host:port) and is never printed.
set -euo pipefail
: "${OS_URI:?set OS_URI}"
dir="$(cd "$(dirname "$0")/../opensearch" && pwd)"
put() { curl -fsS -o /dev/null -X PUT "$OS_URI/$1" -H 'Content-Type: application/json' --data-binary "@$dir/$2"; echo "ok  $1"; }

put "_ingest/pipeline/embedding-from-text" ingest-pipeline.json
if curl -fsS -o /dev/null -I "$OS_URI/chunks.embedded" 2>/dev/null; then
  echo "ok  chunks.embedded (already exists, left untouched)"
else
  put "chunks.embedded" index.json
fi
put "_search/pipeline/rrf" search-pipeline.json
