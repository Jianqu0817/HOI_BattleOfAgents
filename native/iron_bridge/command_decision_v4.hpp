#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron::decision_v4 {

struct Item {
    int index{}, native_id{};
    std::string id;
    std::uintptr_t pointer{};
    bool mission{}, visible{}, taken{}, timed{}, targeted{}, country_candidate{};
};

struct Snapshot {
    std::string tag;
    std::uintptr_t native_database{}, native_entries{}, native_status{};
    int country_index{}, played_index{}, date_raw{};
    std::int64_t political_power_raw{};
    std::size_t database_count{};
    bool paused{};
    std::vector<Item> decisions;
};

struct NativeResult {
    bool constructed_verified{}, can_execute{}, posted{}, queue_accepted{}, duplicate_blocked{};
    bool cost_known{}, cost_changed{};
    std::int64_t cost_raw{};
};

struct Api {
    void* context{};
    bool (*read)(void*, std::string_view, Snapshot&){};
    bool (*command)(void*, const Snapshot&, const Item&, bool post, const std::int64_t* expected_cost_raw, NativeResult&){};
};

std::string command(const Api& api, std::string_view payload);

} // namespace iron::decision_v4
