// The embeddable face of Mygrant: include/mygrant/mygrant.h.
//
// A session runs the bridge on a thread of its own. The bridge reports where it
// is through the functions in session_state.h; this file turns that into the
// JSON snapshot a game's menu polls, and turns mygrant_stop() into the flag the
// bridge's loops watch.
#include "mygrant/mygrant.h"
#include "session_state.h"
#include "bridge.h"
#include "transport_platform.h"

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#if defined(MYGRANT_HAS_DRAGOMAN) && MYGRANT_HAS_DRAGOMAN
#include <dragoman/dragoman.h>
#endif
#ifndef MYGRANT_TOOLS_DIR
#define MYGRANT_TOOLS_DIR ""
#endif

namespace {

// ---- process-wide status ----------------------------------------------------
std::mutex g_mu;
std::string g_state = "stopped", g_message, g_localUrl, g_invite;
int g_port = 0;
std::deque<std::string> g_log;
std::atomic<bool> g_stop{false};

std::string esc(const std::string& s) {
    std::string o;
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') { o += '\\'; o += (char)c; }
        else if (c == '\n') o += "\\n";
        else if (c < 0x20) o += ' ';
        else o += (char)c;
    }
    return o;
}

// ---- config: a flat JSON object of strings, numbers and booleans -------------
std::string cfgStr(const std::string& j, const std::string& key) {
    const std::string needle = "\"" + key + "\"";
    size_t p = j.find(needle);
    if (p == std::string::npos) return "";
    p = j.find(':', p + needle.size());
    if (p == std::string::npos) return "";
    p++;
    while (p < j.size() && (j[p] == ' ' || j[p] == '\t' || j[p] == '\n')) p++;
    if (p < j.size() && j[p] == '"') {
        std::string out;
        for (p++; p < j.size() && j[p] != '"'; p++) {
            if (j[p] == '\\' && p + 1 < j.size()) { p++; out += j[p] == 'n' ? '\n' : j[p]; }
            else out += j[p];
        }
        return out;
    }
    size_t e = p;
    while (e < j.size() && j[e] != ',' && j[e] != '}' && j[e] != ' ' && j[e] != '\n') e++;
    return j.substr(p, e - p);
}

void setEnv(const char* k, const std::string& v) {
#ifdef _WIN32
    _putenv_s(k, v.c_str());
#else
    if (v.empty()) unsetenv(k); else setenv(k, v.c_str(), 1);
#endif
}

char* dupString(const std::string& s) {
    char* p = (char*)std::malloc(s.size() + 1);
    std::memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

uint16_t freePort() {
    sock_t s = socket(AF_INET, SOCK_STREAM, 0);
    if (s == INVALID_SOCK) return 0;
    sockaddr_in a{}; a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); a.sin_port = 0;
    uint16_t port = 0;
    if (bind(s, (sockaddr*)&a, sizeof a) == 0) {
        socklen_t n = sizeof a;
        if (getsockname(s, (sockaddr*)&a, &n) == 0) port = ntohs(a.sin_port);
    }
    sock_close(s);
    return port;
}

void fail(char** err, const std::string& what) { if (err) *err = dupString(what); }

std::string quote(const std::string& s) {
#ifdef _WIN32
    return "\"" + s + "\"";
#else
    std::string o = "'";
    for (char c : s) { if (c == '\'') o += "'\\''"; else o += c; }
    return o + "'";
#endif
}

// Runs a command, returns its exit code and the tail of its output.
int runCommand(const std::string& cmd, std::string& tail) {
#ifdef _WIN32
    FILE* f = _popen((cmd + " 2>&1").c_str(), "r");
#else
    FILE* f = popen((cmd + " 2>&1").c_str(), "r");
#endif
    if (!f) { tail = "could not start " + cmd; return -1; }
    char buf[512];
    tail.clear();
    while (std::fgets(buf, sizeof buf, f)) { tail += buf; if (tail.size() > 4000) tail.erase(0, tail.size() - 3000); }
#ifdef _WIN32
    return _pclose(f);
#else
    return pclose(f);
#endif
}

}  // namespace

namespace mygrant {

std::atomic<bool>& stopFlag() { return g_stop; }

void setState(const std::string& state, const std::string& message) {
    std::lock_guard<std::mutex> lk(g_mu);
    g_state = state; g_message = message;
    g_log.push_back(state + ": " + message);
    while (g_log.size() > 12) g_log.pop_front();
}
void setLocalUrl(const std::string& url, int port) { std::lock_guard<std::mutex> lk(g_mu); g_localUrl = url; g_port = port; }
void setInvite(const std::string& invite, int port) { std::lock_guard<std::mutex> lk(g_mu); g_invite = invite; g_port = port; }
void logEvent(const std::string& line) {
    std::lock_guard<std::mutex> lk(g_mu);
    g_log.push_back(line);
    while (g_log.size() > 12) g_log.pop_front();
}

}  // namespace mygrant

// ---- the C API --------------------------------------------------------------

struct mygrant_session {
    std::thread worker;
    std::shared_ptr<std::atomic<bool>> done = std::make_shared<std::atomic<bool>>(false);
    std::string snapshot;
    bool stopped = false;
};

extern "C" {

const char* mygrant_version(void) { return "0.2.5"; }
int mygrant_abi(void) { return MYGRANT_ABI; }

int mygrant_prepare(const char* config_json, char** err_out) {
    const std::string c = config_json ? config_json : "";
    const std::string od = cfgStr(c, "od_dir"), gd5 = cfgStr(c, "gd5_dir"), out = cfgStr(c, "data_dir");
    std::string py = cfgStr(c, "python"), tools = cfgStr(c, "tools_dir");
    if (py.empty()) {
#ifdef _WIN32
        py = "python";
#else
        py = "python3";
#endif
    }
    if (tools.empty()) tools = MYGRANT_TOOLS_DIR;
    if (od.empty() || gd5.empty() || out.empty()) { fail(err_out, "od_dir, gd5_dir and data_dir are all needed"); return 1; }
    if (tools.empty()) { fail(err_out, "tools_dir is needed (the folder with make_nation_map.py)"); return 1; }
    const std::string odmap = od + "/data/STDmaps/map.odmap";
    const std::string raw = out + "/raw", tables = out + "/tables", match = out + "/match";
    {
        FILE* f = std::fopen(odmap.c_str(), "rb");
        if (!f) { fail(err_out, "no Open Doctrines map at " + odmap); return 1; }
        std::fclose(f);
    }
    std::string tail;
#ifdef _WIN32
    runCommand("mkdir " + quote(tables), tail);
#else
    runCommand("mkdir -p " + quote(tables), tail);
#endif
#if defined(MYGRANT_HAS_DRAGOMAN) && MYGRANT_HAS_DRAGOMAN
    {
        dg_options opts; dg_options_defaults(&opts);
        dg_report* report = nullptr;
        int rc = dg_convert(odmap.c_str(), raw.c_str(), DG_FORMAT_GD5, &opts, &report);
        if (report) dg_report_free(report);
        if (rc != 0) { const char* e = dg_last_error(); fail(err_out, std::string("map conversion failed: ") + (e ? e : "unknown")); return 1; }
    }
#else
    fail(err_out, "this build has no Dragoman, so it cannot convert the map");
    return 1;
#endif
    if (runCommand(quote(py) + " " + quote(tools + "/make_nation_map.py") + " " + quote(odmap) + " " + quote(tables) + " " + quote(raw), tail) != 0) {
        fail(err_out, "make_nation_map failed: " + tail); return 1;
    }
    std::string cmd = quote(py) + " " + quote(tools + "/make_gd5_match.py") + " --odmap " + quote(odmap) + " --bundle " + quote(raw) +
                      " --gd5 " + quote(gd5) + " --out " + quote(match) + " --tables " + quote(tables);
    if (cfgStr(c, "units") != "true") cmd += " --no-units";
    if (runCommand(cmd, tail) != 0) { fail(err_out, "make_gd5_match failed: " + tail); return 1; }
    return 0;
}

mygrant_session* mygrant_start(const char* config_json, char** err_out) {
    const std::string c = config_json ? config_json : "";
    const std::string mode = cfgStr(c, "mode");
    mygrant::BridgeConfig cfg{};
    if (mode == "join_gd5") {
        cfg.mode = mygrant::BridgeMode::ODMCL;
        cfg.gd5_invite = cfgStr(c, "gd5_invite");
        if (cfg.gd5_invite.empty()) { fail(err_out, "join_gd5 needs gd5_invite"); return nullptr; }
    } else if (mode == "host_for_gd5") {
        cfg.mode = mygrant::BridgeMode::GDMCL;
        cfg.od_server_url = cfgStr(c, "od_server");
        if (cfg.od_server_url.empty()) { fail(err_out, "host_for_gd5 needs od_server"); return nullptr; }
    } else { fail(err_out, "mode must be join_gd5 or host_for_gd5"); return nullptr; }
    const std::string name = cfgStr(c, "player_name");
    if (!name.empty()) cfg.player_name = name;
    // The bridge's own default port is the one Open Doctrines hosts on, which
    // an embedding game may be using: take a free one unless told otherwise.
    const std::string lp = cfgStr(c, "listen_port");
    cfg.listen_port = (!lp.empty() && lp != "0") ? (uint16_t)std::atoi(lp.c_str()) : freePort();
    cfg.advertise_host = cfgStr(c, "public_host");
    const std::string lh = cfgStr(c, "listen_host");
    if (!lh.empty()) cfg.listen_host = lh;
    // The bridge reads its tables and options from the environment (its own CLI
    // does the same); a session sets them for the process.
    const std::string dir = cfgStr(c, "data_dir");
    if (!dir.empty()) { setEnv("MYGRANT_TABLE_DIR", dir + "/tables"); setEnv("MYGRANT_GD5_MAP_DIR", dir + "/match"); }
    setEnv("MYGRANT_COUNTRY", cfgStr(c, "country"));
    setEnv("MYGRANT_OD_TOKEN", cfgStr(c, "od_token"));

    {
        std::lock_guard<std::mutex> lk(g_mu);
        if (g_state == "starting" || g_state == "connecting" || g_state == "waiting_for_game" || g_state == "playing") {
            fail(err_out, "a session is already running; stop it first"); return nullptr;
        }
        g_localUrl.clear(); g_invite.clear(); g_port = 0; g_log.clear();
    }
    g_stop.store(false);
    mygrant::setState("starting", "starting the bridge");

    auto* s = new mygrant_session();
    auto done = s->done;
    s->worker = std::thread([cfg, done]() {
        int rc = 1;
        try { mygrant::Bridge b(cfg); rc = b.run(); } catch (const std::exception& e) { mygrant::setState("failed", e.what()); }
        {
            std::lock_guard<std::mutex> lk(g_mu);
            if (g_state != "failed") {
                if (g_stop.load() || rc == 0) { g_state = "stopped"; g_message = "the session ended"; }
                else { g_state = "failed"; g_message = g_message.empty() ? "the bridge stopped with an error" : g_message; }
            }
        }
        done->store(true);
    });
    return s;
}

const char* mygrant_status_json(mygrant_session* s) {
    if (!s) return "{\"state\":\"stopped\"}";
    std::lock_guard<std::mutex> lk(g_mu);
    std::string j = "{\"state\":\"" + esc(g_state) + "\",\"message\":\"" + esc(g_message) + "\"";
    j += ",\"local_url\":\"" + esc(g_localUrl) + "\",\"gd5_invite\":\"" + esc(g_invite) + "\",\"port\":" + std::to_string(g_port) + ",\"log\":[";
    for (size_t i = 0; i < g_log.size(); i++) j += std::string(i ? "," : "") + "\"" + esc(g_log[i]) + "\"";
    j += "]}";
    s->snapshot = std::move(j);
    return s->snapshot.c_str();
}

void mygrant_stop(mygrant_session* s) {
    if (!s || s->stopped) return;
    s->stopped = true;
    g_stop.store(true);
    for (int i = 0; i < 100 && !s->done->load(); i++) std::this_thread::sleep_for(std::chrono::milliseconds(50));
    if (s->worker.joinable()) {
        if (s->done->load()) s->worker.join();
        else s->worker.detach();      // stuck in a blocking read: let it end on its own
    }
}

void mygrant_free(mygrant_session* s) {
    if (!s) return;
    mygrant_stop(s);
    delete s;
}

void mygrant_free_string(char* s) { std::free(s); }

}  // extern "C"
