#include "command_construction.hpp"

#include <algorithm>
#include <iostream>

struct Host {
    iron::ConstructionSnapshot state{7, 7, 1234, true,
        {{0x1000, 0x100000038ULL, 0x29f8268, 0, 3, true, iron::GeneralLineKind::building},
         {0x2000, 0x200000039ULL, 0x29f8c60, 1, 0, false, iron::GeneralLineKind::ship_refit},
         {0x3000, 0x30000003aULL, 0x2aa4860, 2, 0, false, iron::GeneralLineKind::railway}}};
    int builds{};
    int posts{};
    bool unknown_line{};
    std::uint64_t last_handle{};
    int last_value{};
    iron::ConstructionAction last_action{iron::ConstructionAction::reorder};
};

bool snapshot(void* context, std::string_view tag, iron::ConstructionSnapshot& out) {
    auto& host = *static_cast<Host*>(context);
    if (host.unknown_line) return false;
    out = host.state;
    if (tag == "ITA") out.country = 8;
    if (tag == "MISSING") return false;
    return true;
}

bool command(void* context, const iron::ConstructionLine& line,
             iron::ConstructionAction action, int value, bool post,
             iron::ConstructionCommandResult& out) {
    auto& host = *static_cast<Host*>(context);
    ++host.builds;
    host.last_handle = line.handle;
    host.last_value = value;
    host.last_action = action;
    out.constructed_verified = true;
    out.can_execute = action == iron::ConstructionAction::reorder
        ? value >= 0 && value < static_cast<int>(host.state.lines.size())
        : line.kind == iron::GeneralLineKind::building && line.amount_known &&
          value > 0 && value <= line.amount_raw;
    if (!post || !out.can_execute) return true;

    out.posted = true;
    out.queue_accepted = true;
    ++host.posts;
    auto at = std::find_if(host.state.lines.begin(), host.state.lines.end(),
        [&](const auto& row) { return row.handle == line.handle; });
    if (action == iron::ConstructionAction::reorder) {
        auto moved = *at;
        host.state.lines.erase(at);
        host.state.lines.insert(host.state.lines.begin() + value, moved);
    } else {
        at->amount_raw -= value;
        if (at->amount_raw == 0) host.state.lines.erase(at);
    }
    for (int i = 0; i < static_cast<int>(host.state.lines.size()); ++i) {
        host.state.lines[static_cast<std::size_t>(i)].priority = i;
    }
    return true;
}

int main() {
    Host host;
    iron::ConstructionApi api{&host, snapshot, command};
    std::string request;
    while (std::getline(std::cin, request)) {
        if (request == "host_unpause") { host.state.paused = false; continue; }
        if (request == "host_date") { ++host.state.date_raw; continue; }
        if (request == "host_amount") { ++host.state.lines.front().amount_raw; continue; }
        if (request == "host_unknown") {
            host.unknown_line = true;
            continue;
        }
        if (request == "host_counts") {
            const char* action = host.last_action == iron::ConstructionAction::reorder ? "reorder" : "remove";
            std::cout << "{\"builds\":" << host.builds << ",\"posts\":" << host.posts
                      << ",\"last_handle\":\"0x" << std::hex << host.last_handle << std::dec
                      << "\",\"last_value\":" << host.last_value
                      << ",\"last_action\":\"" << action << "\"}" << std::endl;
            continue;
        }
        std::cout << iron::construction_command(api, request) << std::endl;
    }
    return 0;
}
