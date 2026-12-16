#!/usr/bin/env bash
# Hand one app build to TestNinja for a commit, so its pull request is tested on cloud phones.
#
#   upload-build.sh <android|ios> <path>
#
# <path> is an Android .apk, or an iPhone simulator build: the .app folder (zipped here) or a
# .zip of it. TestNinja answers with a short-lived upload link; the file goes straight to
# storage, then TestNinja reads the app's id and version and starts testing.
#
# Environment: TESTNINJA_KEY, ENDPOINT (TestNinja's address), COMMIT, REPOSITORY, HOST
# (github or bitbucket). Optional: BRANCH, PULL_REQUEST, BUILD_URL, NAME, APP_ID,
# REPOSITORY_UUID, WORKSPACE_UUID.
# Prints TestNinja's answer. On failure, prints why on stderr and exits non-zero.
set -uo pipefail

platform="${1:-}"
file="${2:-}"
fail() { echo "$*" >&2; exit 1; }
case "$platform" in android|ios) ;; *) fail "The platform must be android or ios." ;; esac
[ -n "$file" ] && [ -e "$file" ] || fail "No $platform build at '${file}'."

if [ -d "$file" ]; then
  case "${file%/}" in *.app) ;; *) fail "$file is a folder, not a simulator .app." ;; esac
  dir=$(cd "$(dirname "${file%/}")" && pwd)
  base=$(basename "${file%/}")
  zip="${TMPDIR:-/tmp}/${base}.zip"
  rm -f "$zip"
  if command -v ditto >/dev/null 2>&1; then
    (cd "$dir" && ditto -c -k --keepParent "$base" "$zip") || fail "Could not zip $file."
  else
    (cd "$dir" && zip -qry "$zip" "$base") || fail "Could not zip $file."
  fi
  file="$zip"
fi

name=$(basename "$file")
size=$(wc -c < "$file" | tr -d ' ')
body=$(jq -n \
  --arg platform "$platform" --arg fileName "$name" --arg size "$size" \
  --arg commit "${COMMIT:-}" --arg repository "${REPOSITORY:-}" --arg host "${HOST:-bitbucket}" \
  --arg branch "${BRANCH:-}" --arg pullRequest "${PULL_REQUEST:-}" --arg buildUrl "${BUILD_URL:-}" \
  --arg name "${NAME:-}" --arg appId "${APP_ID:-}" \
  --arg repositoryUuid "${REPOSITORY_UUID:-}" --arg workspaceUuid "${WORKSPACE_UUID:-}" \
  '{platform: $platform, fileName: $fileName, size: ($size | tonumber), commit: $commit,
    repository: $repository, host: $host, branch: $branch,
    pullRequest: (if $pullRequest == "" then "" else ($pullRequest | tonumber) end),
    buildUrl: $buildUrl, name: $name, appId: $appId, repositoryUuid: $repositoryUuid,
    workspaceUuid: $workspaceUuid} | with_entries(select(.value != ""))')

answer() {  # the message in a TestNinja answer, or the raw text
  printf '%s' "$1" | jq -r '.message // .detail.error // .detail // empty' 2>/dev/null || true
}

resp=$(curl -sS --max-time 60 --retry 3 --retry-delay 2 -w '\n%{http_code}' \
  -X POST "${ENDPOINT%/}/report/build" \
  -H "Authorization: Bearer ${TESTNINJA_KEY}" -H "Content-Type: application/json" \
  -d "$body") || fail "Could not reach TestNinja at ${ENDPOINT}."
code="${resp##*$'\n'}"
text="${resp%$'\n'*}"
[ "$code" -lt 300 ] 2>/dev/null || fail "TestNinja answered $code: $(answer "$text")"
upload=$(printf '%s' "$text" | jq -r '.uploadUrl')
complete=$(printf '%s' "$text" | jq -r '.completeUrl')
ctype=$(printf '%s' "$text" | jq -r '.uploadHeaders["Content-Type"]')

echo "TestNinja: uploading $name ($((size / 1048576)) MB)…"
curl -sS --fail --max-time 1800 --retry 2 -X PUT "$upload" -H "Content-Type: $ctype" \
  --upload-file "$file" -o /dev/null || fail "The upload of $name failed."

resp=$(curl -sS --max-time 180 --retry 3 --retry-delay 2 -w '\n%{http_code}' -X POST "$complete" \
  -H "Authorization: Bearer ${TESTNINJA_KEY}") || fail "Could not reach TestNinja."
code="${resp##*$'\n'}"
text="${resp%$'\n'*}"
[ "$code" -lt 300 ] 2>/dev/null || fail "TestNinja could not use $name: $(answer "$text")"
answer "$text"
