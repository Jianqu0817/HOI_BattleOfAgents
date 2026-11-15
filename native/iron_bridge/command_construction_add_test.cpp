#include "command_construction_add.hpp"

#include <algorithm>
#include <iostream>

struct Host {
    iron::ConstructionSnapshot state{8, 8, 1234, true,
        {{0x1000, 0x100000038ULL, 0x29f8268, 0, 3, true, iron::GeneralLineKind::building},
         {0x2000, 0x200000039ULL, 0x29f8c60, 1, 0, false, iron::GeneralLineKind::ship_refit},
         {0x3000, 0x30000003aULL, 0x2aa4860, 2, 0, false, iron::GeneralLineKind::railway}}};
    int builds{};
    int posts{};
    int last_state{};
    int last_building{};
};

bool snapshot(void* context, std::string_view tag, iron::ConstructionSnapshot& out) {
    auto& host = *static_cast<Host*>(context);
    out = host.state;
    if (tag == "GER") out.country = 7;
    if (tag == "MISSING") return false;
    return true;
}

bool add(void* context, const iron::ConstructionSnapshot& snapshot,
         const iron::ConstructionAddRequest& request, bool post,
         iron::ConstructionAddResult& out) {
    auto& host = *static_cast<Host*>(context);
    ++host.builds;
    host.last_state = request.state_id;
    host.last_building = request.building_type_id;
    out.reference_verified = request.state_id > 0 && request.building_type_id > 0;
    out.target_identity_verified = out.reference_verified;
    out.reference_state = request.state_id;
    out.reference_building = request.building_type_id;
    out.reference_slot = 0;
    out.constructed_verified = out.reference_verified;
    out.can_execute = request.state_id == 2 && request.building_type_id == 20013 && request.amount == 1;
    if (!post || !out.can_execute) return true;
    out.posted = true;
    out.queue_accepted = true;
    ++host.posts;
    const auto id = 0x900000000ULL + host.posts;
    host.state.lines.push_back({static_cast<std::uintptr_t>(0x9000 + host.posts), id,
        0x29f8268, static_cast<int>(host.state.lines.size()), request.amount, true,
        iron::GeneralLineKind::building});
    (void)snapshot;
    return true;
}

bool targets(void* context, const iron::ConstructionSnapshot& snapshot,
             std::vector<iron::ConstructionLineTarget>& out, std::string&) {
    const auto& host = *static_cast<Host*>(context);
    out.clear();
    for (std::size_t i = 0; i < snapshot.lines.size(); ++i) {
        const auto& line = snapshot.lines[i];
        if (line.kind == iron::GeneralLineKind::building)
            out.push_back({line.handle, line.amount_raw, i ? host.last_state : 3, i ? host.last_building : 20013, 0, "state"});
    }
    return true;
}

int main() {
    Host host;
    iron::ConstructionAddApi api{{&host, snapshot, nullptr}, add, nullptr, targets};
    std::string request;
    while (std::getline(std::cin, request)) {
        if (request == "host_unpause") { host.state.paused = false; continue; }
        if (request == "host_date") { ++host.state.date_raw; continue; }
        if (request == "host_counts") {
            std::cout << "{\"builds\":" << host.builds << ",\"posts\":" << host.posts
                      << ",\"last_state\":" << host.last_state
                      << ",\"last_building\":" << host.last_building << "}" << std::endl;
            continue;
        }
        std::cout << iron::construction_add_command(api, request) << std::endl;
    }
    return 0;
}
