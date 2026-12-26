#!/bin/sh
# Every Mygrant test, in tiers. From the repository root:
#
#   tests/run_all.sh            build, then tiers 1-3 (nothing but this repository needed)
#   tests/run_all.sh --live     also tier 4: real GD5 host, needs GD5_DIR and OD_DIR
#
# tier 1  unit         C++ codec and translation tests (ctest), research table check
# tier 2  golden       order translation in both directions, on a toy world, no game needed
# tier 3  protocol     the bridge against fake servers: handshakes, turn numbering,
#                      a dropped GD5 connection, the library API a game's menu uses, and the drift check (every order kind
#                      either game can send is classified; needs GD5_DIR/OD_DIR to
#                      look at the games, says so when it cannot)
# tier 4  live         an OD client plays turns against a real GD5 host, and a GD5 client
#                      against a real OD dedicated server (needs a built OpenDoctrinesServer)

cd "$(dirname "$0")/.." || exit 1
LIVE=0
[ "$1" = "--live" ] && LIVE=1
FAILED=""

step() {
    name=$1; shift
    printf '\n== %s\n' "$name"
    if "$@"; then :; else
        code=$?
        if [ "$code" = 77 ]; then printf 'SKIPPED %s\n' "$name"; else FAILED="$FAILED $name"; fi
    fi
}

cmake -B build >/dev/null && cmake --build build -j4 >/dev/null || { echo "build failed"; exit 1; }

step "tier 1: ctest"           ctest --test-dir build --output-on-failure
step "tier 2: golden"          python3 -I tests/golden_test.py
step "tier 3: drift"           python3 -I tests/drift_test.py
step "tier 3: e2e (odmcl)"     python3 -I tests/e2e_test.py
step "tier 3: gdmcl"           python3 -I tests/gdmcl_test.py
step "tier 3: reconnect"       python3 -I tests/reconnect_test.py
step "tier 3: library API"     python3 -I tests/session_test.py
if [ $LIVE = 1 ]; then
    step "tier 4: live odmcl" python3 -I tests/live_odmcl_test.py
    step "tier 4: live gdmcl" python3 -I tests/live_gdmcl_test.py
fi

if [ -n "$FAILED" ]; then printf '\nFAILED:%s\n' "$FAILED"; exit 1; fi
printf '\nall passed\n'
