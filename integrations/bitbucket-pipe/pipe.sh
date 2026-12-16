#!/usr/bin/env bash
# TestNinja step for Bitbucket Pipelines.
#
# Tells TestNinja that this pipeline deployed commit $BITBUCKET_COMMIT to PREVIEW_URL, so the
# pull request with that commit is tested there. Works for any hosting: your own servers,
# Kubernetes, AWS, a shared QA server. Run it after your deploy step.
#
# Variables:
#   TESTNINJA_KEY   (required) the key from Previews in TestNinja settings; keep it secured
#   PREVIEW_URL     where this commit now runs, such as https://pr-42.preview.acme.com (web apps)
#   ANDROID_BUILD   path to the Android .apk of this commit (mobile apps)
#   IOS_BUILD       path to the iOS simulator .app (or its .zip) of this commit (mobile apps)
#   APP_ID          (optional) the app's package name or bundle id; read from the build otherwise
#   ENVIRONMENT     (optional) a name for that place: preview, qa2, staging
#   STATUS          (optional) ready (default), building or failed
#   NAME            (optional) how the deploy is named in TestNinja's messages
#   FAIL_ON_ERROR   (optional) true to fail the step when TestNinja cannot be told; default
#                   false, so a TestNinja problem never fails your deploy
#   TESTNINJA_URL   (optional) the TestNinja service address, for testing
set -uo pipefail

warn() { echo "TestNinja: $*" >&2; }
stop() {
  warn "$*"
  if [ "${FAIL_ON_ERROR:-false}" = "true" ]; then exit 1; fi
  exit 0
}

[ -n "${TESTNINJA_KEY:-}" ] || stop "TESTNINJA_KEY is not set. Create a key under Previews in TestNinja settings (Jira settings > Apps > TestNinja) and add it as a secured workspace or repository variable."

# Mobile apps: ANDROID_BUILD (an .apk) and IOS_BUILD (a simulator .app or its .zip) go to
# TestNinja for this commit, and its pull request is tested on cloud phones.
if [ -n "${ANDROID_BUILD:-}${IOS_BUILD:-}" ]; then
  export ENDPOINT="${TESTNINJA_URL:-https://testninja-backend-958932356400.us-east4.run.app}"
  export HOST=bitbucket COMMIT="${COMMIT:-${BITBUCKET_COMMIT:-}}"
  export REPOSITORY="${BITBUCKET_REPO_FULL_NAME:-}" REPOSITORY_UUID="${BITBUCKET_REPO_UUID:-}"
  export WORKSPACE_UUID="${BITBUCKET_REPO_OWNER_UUID:-}" BRANCH="${BITBUCKET_BRANCH:-}"
  export PULL_REQUEST="${BITBUCKET_PR_ID:-}" NAME="${NAME:-}" APP_ID="${APP_ID:-}"
  if [ -n "${BITBUCKET_REPO_FULL_NAME:-}" ] && [ -n "${BITBUCKET_BUILD_NUMBER:-}" ]; then
    export BUILD_URL="https://bitbucket.org/${BITBUCKET_REPO_FULL_NAME}/pipelines/results/${BITBUCKET_BUILD_NUMBER}"
  fi
  for pair in "android:${ANDROID_BUILD:-}" "ios:${IOS_BUILD:-}"; do
    platform="${pair%%:*}"; path="${pair#*:}"
    [ -n "$path" ] || continue
    if ! out=$(/upload-build.sh "$platform" "$path" 2>&1); then
      warn "$out"
      [ "${FAIL_ON_ERROR:-false}" = "true" ] && exit 1
    else
      echo "$out"
    fi
  done
  [ -n "${PREVIEW_URL:-}" ] || exit 0
fi
STATUS="${STATUS:-ready}"
case "$STATUS" in ready|building|failed) ;; *) stop "STATUS must be ready, building or failed, not '$STATUS'." ;; esac
if [ "$STATUS" = "ready" ] && [ -z "${PREVIEW_URL:-}" ]; then
  stop "PREVIEW_URL is not set. Give the address this commit was deployed to."
fi
[ -n "${BITBUCKET_COMMIT:-}${COMMIT:-}" ] || stop "No commit: run this step inside Bitbucket Pipelines."

ENDPOINT="${TESTNINJA_URL:-https://testninja-backend-958932356400.us-east4.run.app}"
ENDPOINT="${ENDPOINT%/}/report/deployment"
BUILD_URL=""
if [ -n "${BITBUCKET_REPO_FULL_NAME:-}" ] && [ -n "${BITBUCKET_BUILD_NUMBER:-}" ]; then
  BUILD_URL="https://bitbucket.org/${BITBUCKET_REPO_FULL_NAME}/pipelines/results/${BITBUCKET_BUILD_NUMBER}"
fi

BODY=$(jq -n \
  --arg url "${PREVIEW_URL:-}" \
  --arg commit "${COMMIT:-${BITBUCKET_COMMIT:-}}" \
  --arg repository "${BITBUCKET_REPO_FULL_NAME:-}" \
  --arg repositoryUuid "${BITBUCKET_REPO_UUID:-}" \
  --arg workspaceUuid "${BITBUCKET_REPO_OWNER_UUID:-}" \
  --arg environment "${ENVIRONMENT:-${BITBUCKET_DEPLOYMENT_ENVIRONMENT:-}}" \
  --arg status "$STATUS" \
  --arg branch "${BITBUCKET_BRANCH:-}" \
  --arg pullRequest "${BITBUCKET_PR_ID:-}" \
  --arg buildUrl "$BUILD_URL" \
  --arg name "${NAME:-}" \
  '{url: $url, commit: $commit, repository: $repository, repositoryUuid: $repositoryUuid,
    workspaceUuid: $workspaceUuid, host: "bitbucket", environment: $environment,
    status: $status, branch: $branch,
    pullRequest: (if $pullRequest == "" then "" else ($pullRequest | tonumber) end),
    buildUrl: $buildUrl, name: $name}
   | with_entries(select(.value != ""))')

RESPONSE=$(curl -sS --max-time 30 --retry 3 --retry-delay 2 -w '\n%{http_code}' \
  -X POST "$ENDPOINT" \
  -H "Authorization: Bearer ${TESTNINJA_KEY}" \
  -H "Content-Type: application/json" \
  -d "$BODY") || stop "Could not reach TestNinja at $ENDPOINT."
CODE="${RESPONSE##*$'\n'}"
TEXT="${RESPONSE%$'\n'*}"
MESSAGE=$(printf '%s' "$TEXT" | jq -r '.message // .detail.error // .detail // empty' 2>/dev/null)
[ -n "$MESSAGE" ] || MESSAGE="$TEXT"
if [ "$CODE" -ge 300 ] 2>/dev/null; then
  stop "TestNinja answered $CODE: $MESSAGE"
fi
echo "TestNinja: $MESSAGE"
