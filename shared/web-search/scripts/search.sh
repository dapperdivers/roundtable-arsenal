#!/usr/bin/env bash
# Web search via SearXNG — no API key needed
# Usage: search.sh "query" [count] [category]
#   category: optional SearXNG category (general, it, science, news, ...),
#   sent as categories=<category>. Omit it to use SearXNG's default.
set -euo pipefail

QUERY="${1:?Usage: search.sh \"query\" [count] [category]}"
COUNT="${2:-5}"
CATEGORY="${3:-}"
SEARXNG_URL="${SEARXNG_URL:-http://searxng.selfhosted.svc.cluster.local:8080}"

ENCODED_QUERY=$(printf '%s' "$QUERY" | sed 's/ /+/g; s/[^a-zA-Z0-9+._-]/%&/g')

REQUEST_URL="${SEARXNG_URL}/search?q=${ENCODED_QUERY}&format=json"
if [ -n "$CATEGORY" ]; then
  # Category names are lowercase words; several may be given comma-separated.
  if ! printf '%s' "$CATEGORY" | grep -qE '^[a-z_]+( [a-z_]+)*(,[a-z_]+( [a-z_]+)*)*$'; then
    echo "ERROR: invalid category '${CATEGORY}' (expected e.g. general, it, science, news)" >&2
    exit 2
  fi
  REQUEST_URL="${REQUEST_URL}&categories=$(printf '%s' "$CATEGORY" | sed 's/ /+/g; s/,/%2C/g')"
fi

RESPONSE=$(curl -sf "$REQUEST_URL" 2>/dev/null)

if [ -z "$RESPONSE" ]; then
  echo "ERROR: SearXNG unreachable at ${SEARXNG_URL}"
  exit 1
fi

# Parse results without jq — extract title, url, content triplets
echo "$RESPONSE" | grep -oP '"title"\s*:\s*"[^"]*"|"url"\s*:\s*"[^"]*"|"content"\s*:\s*"[^"]*"' \
  | paste - - - \
  | head -n "$COUNT" \
  | while IFS=$'\t' read -r title url content; do
    t=$(echo "$title" | sed 's/.*"title"\s*:\s*"//;s/"$//')
    u=$(echo "$url" | sed 's/.*"url"\s*:\s*"//;s/"$//')
    c=$(echo "$content" | sed 's/.*"content"\s*:\s*"//;s/"$//')
    echo "---"
    echo "Title: $t"
    echo "URL: $u"
    echo "Snippet: $c"
  done
