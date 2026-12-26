# Wire facts

GD5: TLS, 4-byte big-endian length + JSON. Envelope
`{"version":1,"game_version":"v50","type":...,"session_id":...,"request_id":...,"payload":{...}}`.
Client types: `join`, `select_country`, `ready`, `sync_draft{turn,commands}`
(replaces the whole draft; one invalid command rejects it), `submit{turn}`,
`pong`, `chat`. GD5 turn = OD turn + 1.

OD: WebSocket, little-endian `u16 type | u32 len | payload`. 2 Orders (u32 turn
+ u32 length + JSON), 3 Ready, 4 Chat, 5 Ping, 6 ClaimCountry, 64 Welcome,
66 Snapshot (state JSON at byte 23 of the body), 67 Delta, 68 Roster,
69 TurnBegin, 71 Pong. A client learns its country from the roster entry whose
`peerId` equals the Welcome `peerId`.

Dumps for debugging: `MYGRANT_DUMP_OD=1` (OD orders), `MYGRANT_DUMP_GD5=<file>`
(every state sent to a GD5 client in gdmcl, one JSON per line).
