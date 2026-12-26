# Testing Mygrant

`tests/run_all.sh` builds and runs everything that needs only this repository.
`tests/run_all.sh --live` adds the tier that needs both games' source trees.

| Tier | Test | What it proves |
|---|---|---|
| 1 | `ctest` | codec and translation units; the research table matches OD's nodes |
| 2 | `tests/golden_test.py` | 30 cases on a synthetic 12-province world: each order kind, both directions, exact output, and the notes the player is told when something cannot cross |
| 3 | `tests/drift_test.py` | every order kind either game can send is listed in `data/coverage.json` as translated, told, or dropped (with the reason); translated and told kinds have golden cases. With `GD5_DIR` / `OD_DIR` set it scans the games, so a new order in an update fails the test until someone classifies it |
| 3 | `tests/e2e_test.py` | odmcl against a fake GD5 host: TLS, join, OD handshake, state to Snapshot/Delta, orders to GD5 commands |
| 3 | `tests/gdmcl_test.py` | gdmcl against a fake OD host: handshake, Welcome/TurnBegin, turn numbering (GD5 turn = OD turn + 1), draft and submit to OD Orders and Ready |
| 3 | `tests/reconnect_test.py` | the GD5 host drops the connection; the bridge takes its seat back with the reconnect token |
| 4 | `tests/live_gdmcl_test.py` | the other direction: OD's headless dedicated server (with OD's stand-in account service), a scripted OD player as Canada, the bridge joining with a real ticket, a scripted GD5 client as the USA ordering a recruit in province 833; the OD server resolves it and the state sent back shows the infantry |
| 4 | `tests/live_odmcl_test.py` | an OD client plays 4 turns against GD5's own headless realtime host on OD's standard map: research pick shows in GD5's queue, a recruit order puts a unit in the province, no order refused |

## Tier 4 setup

```
GD5_DIR=<gd5 checkout> OD_DIR=<OpenDoctrines checkout> \
  GD5_PY=<gd5 python> DRAGOMAN_BIN=<dragoman binary> tests/run_all.sh --live
```

It converts the map with Dragoman, builds the match with `tools/make_gd5_match.py`
and starts `tools/gd5_host.py` with GD5's own server code. Exit code 77 means a
tree was missing and the test was skipped.

## When a game changes its turn format

- A new order kind: `drift_test.py` fails; classify it in `data/coverage.json`,
  add a golden case if it is translated.
- A new protocol version: the live and e2e tests fail at join; the bridge retries
  on the host's `game_version` refusal, so a version bump alone should not.
- Changed state layout: golden cases that use `--mirror` fixtures fail first.

## Not covered yet

Research from the GD5 side is not read back in the gdmcl test (OD's server keeps it in its own state), and army or ship movement over several turns is checked by hand only. The bridge mints tickets only against an http issuer (a local or test one); a real, https account service is not spoken yet, so joining a ticket-checking public server needs that added first.
