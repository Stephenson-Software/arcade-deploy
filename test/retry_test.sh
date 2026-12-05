#!/usr/bin/env bash
# deploy.sh's retries, against test/flaky_arcade.py. Needs version.txt,
# web/index.html and web/game.zip (python test/make_bundle.py <version>).
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d)
failures=0
port=18431

run() {  # <name> <want: pass|fail> <codes...>; leaves output in $out/<name>.*
  local name=$1 want=$2; shift 2
  python3 "$here/flaky_arcade.py" "$port" "$@" 2> "$out/$name.server" &
  local pid=$!
  for _ in $(seq 1 50); do (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null && break; sleep 0.1; done
  ARCADE_SLUG=fixture ARCADE_TOKEN=t ARCADE_URL="http://127.0.0.1:$port" ARCADE_RETRY_DELAY=0 \
    "$here/../deploy.sh" > "$out/$name.out" 2> "$out/$name.err"
  local rc=$?
  kill "$pid"; wait "$pid" 2>/dev/null
  port=$((port + 1))
  if { [ "$want" = pass ] && [ $rc -ne 0 ]; } || { [ "$want" = fail ] && [ $rc -eq 0 ]; }; then
    echo "FAIL $name: wanted $want, exit $rc"; cat "$out/$name.out" "$out/$name.err"; failures=$((failures + 1))
  fi
}
expect() {  # <name> <file suffix> <grep -E pattern>
  grep -qE "$3" "$out/$1.$2" || { echo "FAIL $1: $2 lacks /$3/"; cat "$out/$1.$2"; failures=$((failures + 1)); }
}
puts() { grep -c '"PUT ' "$out/$1.server"; }
expect_puts() { [ "$(puts "$1")" = "$2" ] || { echo "FAIL $1: $(puts "$1") PUTs, wanted $2"; failures=$((failures + 1)); }; }

run bad_gateway_then_ok pass 502 201
expect_puts bad_gateway_then_ok 2
expect bad_gateway_then_ok out '::warning::arcade-deploy: attempt 1 of 3 got 502; retrying'

run landed_before_502 pass 502 409
expect landed_before_502 out '::notice::fixture .* was already stored when retried'

run always_503 fail 503
expect_puts always_503 3
expect always_503 err 'upload failed with HTTP 503'

run plain_500_is_final fail 500 201
expect_puts plain_500_is_final 1

run conflict_without_retry_still_fails fail 409
expect conflict_without_retry_still_fails err 'already deployed and versions are immutable'

# Nothing listening: every attempt fails to connect.
ARCADE_SLUG=fixture ARCADE_TOKEN=t ARCADE_URL="http://127.0.0.1:$port" ARCADE_RETRY_DELAY=0 \
  "$here/../deploy.sh" > "$out/unreachable.out" 2> "$out/unreachable.err" \
  && { echo "FAIL unreachable: wanted fail"; failures=$((failures + 1)); }
expect unreachable err 'could not reach .* after 3 attempts'
[ "$(grep -c 'retrying' "$out/unreachable.out")" = 2 ] || { echo "FAIL unreachable: wanted 2 retries"; failures=$((failures + 1)); }

rm -rf "$out"
[ $failures -eq 0 ] && echo "retry tests: all passed" || { echo "retry tests: $failures failed"; exit 1; }
