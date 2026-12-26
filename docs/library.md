# Using Mygrant as a library

Mygrant is a library first and a command second. A game embeds it, shows two or
three buttons, and the bridge runs inside the game process on its own threads.
`include/mygrant/mygrant.h` is the whole API: a C ABI, so Open Doctrines (C++)
links `libmygrant.a` and Greater Diplomacy 5 (Python) loads `libmygrant.dylib` /
`.so` / `.dll` through `bindings/python/mygrant.py`.

It adds no rule to either game. What the other game has no word for is dropped,
or said to the player in chat; see `docs/mapping.md`.

## The three calls a menu makes

```
mygrant_prepare(config)        once per pair of installs; slow; run it on a worker thread
mygrant_start(config)          returns at once; the bridge runs on its own threads
mygrant_status_json(session)   what the menu draws, polled a few times a second
mygrant_stop(session)          returns within a fraction of a second
```

`mygrant_prepare` converts the other game's map with Dragoman and writes the id
and research tables the bridge reads. It needs `python3` for two small scripts
(`tools/make_nation_map.py`, `tools/make_gd5_match.py`); moving those into C++
is the one piece of work that would remove that requirement.

## The two things a player can do

| `mode` | Who is the player | What the menu shows |
|---|---|---|
| `join_gd5` | plays Open Doctrines, joins a Greater Diplomacy 5 game | a field for the `gd5rt:` invite; then the game connects to `local_url` |
| `host_for_gd5` | hosts Open Doctrines, a Greater Diplomacy 5 player joins | the `gd5_invite` to give that player |

States, in order: `starting`, `connecting`, `waiting_for_game`, `playing`, and
`failed` (with a sentence in `message`) or `stopped`.

## Build

As a subproject (what Open Doctrines does):

```cmake
FetchContent_Declare(mygrant GIT_REPOSITORY https://github.com/Pr1nted/mygrant.git GIT_TAG v0.2.6)
FetchContent_MakeAvailable(mygrant)
target_link_libraries(game PRIVATE mygrant_bridge)
```

Standalone: `cmake -B build && cmake --build build`, then
`cmake --install build --prefix <dir>` installs `lib/libmygrant.*`,
`include/mygrant/mygrant.h`, and `share/mygrant/{tools,python}`.

Dragoman is taken from the embedding project if it has a `dragoman` target,
else from a checkout beside this one, else fetched at `MYGRANT_DRAGOMAN_REF`.

On Windows, a program that links the DLL (not the static library) defines `MYGRANT_USING_SHARED` before including the header.

## Limits

One session per process (the translation tables are process-wide). The bridge
mints account-service tickets only against an `http://` issuer (a local or test
one); an https account service is not spoken yet.
