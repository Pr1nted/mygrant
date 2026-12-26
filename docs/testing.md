# Testing Mygrant

`tests/run_all.sh` builds and runs everything that needs only this repository.
`tests/run_all.sh --live` adds the tier that needs both games' source trees.

| Tier | Test | What it proves |
|---|---|---|
| 1 | `ctest` | codec and translation units; the research table matches OD's nodes |
| 2 | `tests/golden_test.py` | 31 cases on a synthetic 12-province world: each order kind, both directions, exact output, and the notes the player is told when something cannot cross |
| 3 | `tests/drift_test.py` | every order kind either game can send is listed in `data/coverage.json` as translated, told, or dropped (with the reason); translated and told kinds have golden cases. With `GD5_DIR` / `OD_DIR` set it scans the games, so a new order in an update fails the test until someone classifies it |
| 3 | `tests/e2e_test.py` | odmcl against a fake GD5 host: TLS, join, OD handshake, state to Snapshot/Delta, orders to GD5 commands |
| 3 | `tests/gdmcl_test.py` | gdmcl against a fake OD host: handshake, Welcome/TurnBegin, turn numbering (GD5 turn = OD turn + 1), draft and submit to OD Orders and Ready |
| 3 | `tests/reconnect_test.py` | the GD5 host drops the connection; the bridge takes its seat back with the reconnect token |
| 4 | `tests/live_gdmcl_test.py` | GD5 client -> OD: OD's headless dedicated server (OD's stand-in account service, so tickets are checked), a scripted OD player as Canada, the bridge joining with a real ticket, a scripted GD5 client as the USA playing 8 turns. It orders a recruit and a research pick (the OD host's received orders must hold `ind_res`), then moves the recruit to a neighbouring province and sails one of OD's ships to a neighbouring sea; each is checked on the state the bridge sends back across turns |
| 4 | `tests/live_odmcl_test.py` | OD client -> GD5: an OD client plays 7 turns against GD5's own headless realtime host on OD's standard map: research pick in GD5's queue, recruit standing in the province, the army moving to the next province, and one of OD's ships leaving its province, read from the host's own state each turn; no order refused |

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

Research from the GD5 side is checked at the OD host's received orders, not after the OD turn resolves (OD keeps the result in its own state, which the bridge does not mirror). Ships are checked for leaving their province, not for arriving: OD routes around land over several turns. The bridge mints tickets only against an http issuer (a local or test one); a real, https account service is not spoken yet, so joining a ticket-checking public server needs that added first.
