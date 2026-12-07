#!/usr/bin/env bash
# Upload one game bundle to arcade. Used by action.yml; also runnable by hand
# with the same ARCADE_* variables set.
set -euo pipefail

fail() { echo "::error::arcade-deploy: $*" >&2; exit 1; }

[ -n "${ARCADE_SLUG:-}" ] || fail "slug is empty - set the slug input to the game's slug in games.yaml"
[ -n "${ARCADE_TOKEN:-}" ] || fail "token is empty - is the ARCADE_TOKEN secret set on this repository?"
ARCADE_INDEX=${ARCADE_INDEX:-web/index.html}
ARCADE_GAME_ZIP=${ARCADE_GAME_ZIP:-web/game.zip}
ARCADE_VERSION_FILE=${ARCADE_VERSION_FILE:-version.txt}
ARCADE_URL=${ARCADE_URL:-https://play.danielstephenson.dev}
ARCADE_ACTIVATE=${ARCADE_ACTIVATE:-true}
ARCADE_SKIP_EXISTING=${ARCADE_SKIP_EXISTING:-false}
# Only the exact words change anything. Another value ("False", "yes") keeps
# behaving as the default, as it always has, but no longer silently.
exact_or_warn() {  # <input name> <value> <default>
  case "$2" in
    true|false) ;;
    *) echo "::warning::arcade-deploy: $1 is '$2', which is neither \"true\" nor \"false\"; using the default, $3" ;;
  esac
}
exact_or_warn activate "$ARCADE_ACTIVATE" true
exact_or_warn skip-existing "$ARCADE_SKIP_EXISTING" false

[[ "$ARCADE_SLUG" =~ ^[a-z][a-z0-9-]{1,30}$ ]] || fail "slug '$ARCADE_SLUG' is not a valid slug - use the slug from games.yaml: a lowercase letter, then 1-30 lowercase letters, digits or hyphens"
ARCADE_SITE_DIR=${ARCADE_SITE_DIR:-}
if [ -n "$ARCADE_SITE_DIR" ]; then
  [ -f "$ARCADE_SITE_DIR/index.html" ] || fail "$ARCADE_SITE_DIR/index.html does not exist (did the build step run?)"
  [ -f "$ARCADE_VERSION_FILE" ] || fail "$ARCADE_VERSION_FILE does not exist (did the build step run?)"
else
  for f in "$ARCADE_INDEX" "$ARCADE_GAME_ZIP" "$ARCADE_VERSION_FILE"; do
    [ -f "$f" ] || fail "$f does not exist (did the build step run?)"
  done
fi
version=$(tr -d '[:space:]' < "$ARCADE_VERSION_FILE")
[[ "$version" =~ ^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$ ]] || fail "version '$version' from $ARCADE_VERSION_FILE is not a valid version - use a letter or digit, then up to 63 letters, digits or . _ + -"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if [ -n "$ARCADE_SITE_DIR" ]; then
  # A static site: the whole directory, with version.txt written at its root.
  mkdir "$work/site"
  # Links are refused by arcade; dereference them here rather than fail there.
  cp -RL "$ARCADE_SITE_DIR"/. "$work/site/" || fail "could not copy $ARCADE_SITE_DIR - does it hold a broken link?"
  printf '%s\n' "$version" > "$work/site/version.txt"
  tar -C "$work/site" -cf "$work/bundle.tar" .
else
  cp "$ARCADE_INDEX" "$work/index.html"
  cp "$ARCADE_GAME_ZIP" "$work/game.zip"
  printf '%s\n' "$version" > "$work/version.txt"
  tar -C "$work" -cf "$work/bundle.tar" index.html game.zip version.txt
fi

# The token goes in a header file, not on the command line.
umask 077
printf 'Authorization: Bearer %s\n' "$ARCADE_TOKEN" > "$work/auth"

query=""
[ "$ARCADE_ACTIVATE" = "false" ] && query="?activate=false"
endpoint="${ARCADE_URL%/}/api/games/$ARCADE_SLUG/versions/$version$query"
echo "Uploading $ARCADE_SLUG $version ($(wc -c < "$work/bundle.tar") bytes) to ${ARCADE_URL%/}"
skipped=false
# A proxy 502/503/504 or a dropped connection is usually transient (a 502
# once turned a game's main red), so retry those. Anything else is final.
ARCADE_ATTEMPTS=${ARCADE_ATTEMPTS:-3}
ARCADE_RETRY_DELAY=${ARCADE_RETRY_DELAY:-10}
[[ "$ARCADE_ATTEMPTS" =~ ^[1-9]$ ]] || fail "ARCADE_ATTEMPTS '$ARCADE_ATTEMPTS' must be a digit from 1 to 9"
[[ "$ARCADE_RETRY_DELAY" =~ ^[0-9]{1,3}$ ]] || fail "ARCADE_RETRY_DELAY '$ARCADE_RETRY_DELAY' must be a whole number of seconds"
retried=false
for attempt in $(seq 1 "$ARCADE_ATTEMPTS"); do
  status=$(curl -sS --connect-timeout 20 -o "$work/response" -w '%{http_code}' \
    -X PUT -H @"$work/auth" -H 'Content-Type: application/x-tar' \
    --data-binary @"$work/bundle.tar" "$endpoint") || status=unreachable
  case "$status" in
    502|503|504|unreachable) ;;
    *) break ;;
  esac
  [ "$attempt" -lt "$ARCADE_ATTEMPTS" ] || break
  delay=$((ARCADE_RETRY_DELAY * attempt))
  echo "::warning::arcade-deploy: attempt $attempt of $ARCADE_ATTEMPTS got ${status/unreachable/no response}; retrying in ${delay}s"
  retried=true
  sleep "$delay"
done
[ "$status" != unreachable ] || fail "could not reach $ARCADE_URL after $ARCADE_ATTEMPTS attempts - check the url input, and that arcade is up"
body=$(tr -s '\n ' ' ' < "$work/response")

# A 5xx or a dropped connection can come after the server stored the upload,
# so a 409 on a retry most likely means the earlier attempt landed.
if [ "$status" = 409 ] && [ "$retried" = true ]; then
  echo "::notice::$ARCADE_SLUG $version was already stored when retried; the earlier attempt most likely landed. Check the game shows $version."
  status=201
fi

case "$status" in
  201) echo "$body" ;;
  409)
    if [ "$ARCADE_SKIP_EXISTING" = "true" ]; then
      echo "::notice::$ARCADE_SLUG $version is already deployed; skipping (skip-existing)."
      skipped=true
    else
      fail "$ARCADE_SLUG $version is already deployed and versions are immutable - bump version.txt, or set skip-existing: true for re-runs. Server said: $body"
    fi ;;
  401|403) fail "the server refused the token for '$ARCADE_SLUG' ($status). Check the ARCADE_TOKEN secret and the token_sha256 in games.yaml. Server said: $body" ;;
  *) fail "upload failed with HTTP $status: $body" ;;
esac

base=${ARCADE_URL#https://}; base=${base#http://}; base=${base%/}
{
  echo "version=$version"
  echo "url=https://$ARCADE_SLUG.$base/"
} >> "${GITHUB_OUTPUT:-/dev/null}"
if [ "$skipped" = true ]; then :; elif [ "$ARCADE_ACTIVATE" = "false" ]; then echo "Stored (not live) for https://$ARCADE_SLUG.$base/"; else echo "Live at https://$ARCADE_SLUG.$base/"; fi
