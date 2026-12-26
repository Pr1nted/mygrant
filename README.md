# Mygrant

Cross-game multiplayer compatibility layer for Open Doctrines and Greater
Diplomacy 5. Lets an OD client join a GD5 real-time server (ODMCL mode) and a
GD5 client join an OD real-time server (GDMCL mode).

## Architecture

The bridge sits between two game clients/servers and translates wire messages
on the fly:

- **Translation core** (Fahr) — proven-safe field mapping, ID translation,
  numeric scaling. No buffer overflows, no integer overflow, bounds-checked
  ID lookups.
- **OD codec** (C++) — encodes/decodes OD binary frames (WebSocket,
  little-endian, `u16 type | u32 len | payload`)
- **GD5 codec** (C++/Python) — encodes/decodes GD5 JSON frames (TLS TCP,
  big-endian length prefix, JSON envelope)
- **Transport glue** (C++) — WebSocket <-> TLS TCP termination

## Usage

```
mygrant odmcl --invite "gd5rt:..." --id-map data/default_id_map.json
mygrant gdmcl --server "wss://..." --id-map data/default_id_map.json
```

## Building

```
cmake -B build
cmake --build build
```

Requires a C++17 compiler. The Fahr compiler is optional — without it, the
translation core uses C++ fallback implementations.

## Layout

- `src/` bridge, codecs, transports (the `mygrant` static library, `mygrant::bridge`)
- `fahr/` the translation core in Fahr (C++ fallback when `mfc` is absent)
- `data/research_lines.json` OD research lines <-> GD5 techs
- `tools/` `make_gd5_match.py` (a GD5 match from OD data), `play_local.sh`
  (OD host + bridge + GD5 client), a scripted GD5 client and an OD state probe
- `third_party/od_net` the WebSocket handshake, copied from OpenDoctrines
- `tests/` C++ unit tests, protocol tests against fake servers, research map check
- `docs/mapping.md` what is translated, what is not; `docs/protocols.md` wire facts

## Using it as a library

```
cmake -B build && cmake --build build
cmake --install build --prefix /some/prefix   # lib/libmygrant.a, include/mygrant/*.h
```

Or `add_subdirectory(mygrant)` / FetchContent and link `mygrant::bridge`.
Dragoman (a sibling checkout, or `-DDRAGOMAN_DIR=`) is optional and enables map
bundle conversion.

## Tests

```
ctest --test-dir build
python3 -I tests/e2e_test.py && python3 -I tests/gdmcl_test.py
```

`play_local.sh` needs a built OpenDoctrines (`OD_DIR`) and a GD5 checkout (`GD5_DIR`).

## As a library

A game embeds Mygrant behind a menu: `include/mygrant/mygrant.h` (C ABI), a Python binding, `docs/library.md`.

## Status

Both directions play a real game turn by turn; see `docs/mapping.md`.

## License

MIT, see `LICENSE`. `third_party/od_net` is code from OpenDoctrines, released here under the same terms by its owner.

## Tests

`tests/run_all.sh` runs the unit, golden-translation, drift, protocol and reconnect tests; `--live` adds a real GD5 host. See `docs/testing.md`.
