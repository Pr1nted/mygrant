/* Mygrant: play Open Doctrines and Greater Diplomacy 5 in one game.
 *
 * A session is a bridge that runs inside the host application on its own
 * threads. It listens for the local game on a loopback port, speaks the other
 * game's protocol upstream, and translates what each side says. It adds no rule
 * to either game: what the other game has no word for is dropped, or reported
 * to the player in chat.
 *
 * C ABI, so that C++ (Open Doctrines) and Python by ctypes (Greater Diplomacy 5)
 * use the same calls. Every function is safe to call from any one thread; a
 * process runs ONE session at a time (the translation tables are process-wide).
 *
 *   char* err = NULL;
 *   mygrant_session* s = mygrant_start(
 *       "{\"mode\":\"join_gd5\",\"gd5_invite\":\"gd5rt:...\",\"data_dir\":\"...\"}", &err);
 *   ... poll mygrant_status_json(s) until "state" is "waiting_for_game":
 *       "local_url" is where the local game connects (ws://127.0.0.1:PORT) ...
 *   mygrant_stop(s);  mygrant_free(s);
 */
#ifndef MYGRANT_H
#define MYGRANT_H

#include <stddef.h>

#ifdef _WIN32
#  ifdef MYGRANT_BUILDING_SHARED
#    define MYGRANT_API __declspec(dllexport)
#  elif defined(MYGRANT_USING_SHARED)
#    define MYGRANT_API __declspec(dllimport)
#  else
#    define MYGRANT_API   /* linking the static library */
#  endif
#else
#  define MYGRANT_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct mygrant_session mygrant_session;

/* Library version, "major.minor.patch". Static string. */
MYGRANT_API const char* mygrant_version(void);

/* Version of this C ABI. Bumped only when a call changes meaning. */
#define MYGRANT_ABI 1
MYGRANT_API int mygrant_abi(void);

/* Prepares the data a session needs: the other game's map converted with
 * Dragoman, the id tables, the research and unit tables. Slow (tens of seconds),
 * done once per pair of installs; the result is reused while the inputs are
 * unchanged. Blocks: call it from a worker thread.
 *
 * config JSON:
 *   "od_dir"   folder of the Open Doctrines install (the one with data/STDmaps)
 *   "gd5_dir"  folder of the Greater Diplomacy 5 install
 *   "data_dir" where to write (created)
 *   "units"    optional bool, default false: also put OD's armies and fleets
 *              into the GD5 world (when the bridge seats an OD client on a
 *              GD5 host); left out when the OD host sends them itself
 * Returns 0 on success; otherwise non-zero and *err_out (free with
 * mygrant_free_string) names what failed. */
MYGRANT_API int mygrant_prepare(const char* config_json, char** err_out);

/* Starts a session. Returns immediately; progress is in mygrant_status_json.
 *
 * config JSON, "mode" is one of:
 *   "join_gd5"  an Open Doctrines player joins a Greater Diplomacy 5 game.
 *               Needs "gd5_invite" (the gd5rt: string the GD5 host shows).
 *               The OD client then connects to the session's "local_url".
 *   "host_for_gd5"  a Greater Diplomacy 5 player joins an Open Doctrines game.
 *               Needs "od_server" (ws://host:port of the OD host).
 *               The GD5 client then joins the session's "gd5_invite".
 * Common: "data_dir" (from mygrant_prepare), "player_name", "country" (ISO-A3
 * of the country to take on the other side, e.g. "USA"), "listen_port" (0 =
 * automatic), "od_token" (account-service token, when the OD server checks
 * tickets). Returns NULL on failure with *err_out set. */
MYGRANT_API mygrant_session* mygrant_start(const char* config_json, char** err_out);

/* A JSON snapshot, owned by the session (valid until the next call on it):
 *   {"state": "starting" | "connecting" | "waiting_for_game" | "playing"
 *             | "failed" | "stopped",
 *    "message": "...",            human-readable, for a status line
 *    "local_url": "ws://127.0.0.1:27015",   join_gd5: where OD connects
 *    "gd5_invite": "gd5rt:...",              host_for_gd5: what GD5 joins
 *    "port": 27015,
 *    "log": ["...", ...]}         the last few events, oldest first        */
MYGRANT_API const char* mygrant_status_json(mygrant_session* s);

/* Asks the session to end and waits for it (a few seconds at most). Safe to
 * call twice. After it returns the status state is "stopped" (or "failed"). */
MYGRANT_API void mygrant_stop(mygrant_session* s);

/* Releases the session (stops it first if it still runs). */
MYGRANT_API void mygrant_free(mygrant_session* s);

MYGRANT_API void mygrant_free_string(char* s);

#ifdef __cplusplus
}
#endif
#endif
