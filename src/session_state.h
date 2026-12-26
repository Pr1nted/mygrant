#pragma once
// The one place the bridge reports to and is told to stop by the embedding
// application (include/mygrant/mygrant.h). Process-wide: one session at a time.
#include <atomic>
#include <string>

namespace mygrant {

std::atomic<bool>& stopFlag();
inline bool stopRequested() { return stopFlag().load(); }

// state: starting | connecting | waiting_for_game | playing | failed | stopped
void setState(const std::string& state, const std::string& message);
void setLocalUrl(const std::string& url, int port);   // join_gd5
void setInvite(const std::string& invite, int port);  // host_for_gd5
void logEvent(const std::string& line);               // last few, for the status line

}  // namespace mygrant
