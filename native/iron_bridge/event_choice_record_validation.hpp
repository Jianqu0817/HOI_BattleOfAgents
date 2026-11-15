#pragma once

#include <cstdint>
#include <string_view>

namespace iron::events::record_choice {

struct Witness {
    int date{}, played{}, scope_country{}, pending_id{}, origin_country{}, record_date{}, option_index{};
    std::uint64_t scope{}, event_handle{};
    bool paused{}, record_unique{}, no_registered_window{}, event_identity{}, scope_identity{};
    bool option_unique{}, eligibility_available{}, eligible{}, constructed{}, can_execute{};
    std::string_view event_key, expected_event_key, option_key, expected_option_key;
};

inline bool current_instance(const Witness& w, int date, int played, int pending_id,
                             int origin_country, int record_date, std::uint64_t scope,
                             std::uint64_t event_handle) {
    return w.paused && w.record_unique && w.no_registered_window && w.event_identity &&
        w.scope_identity && w.date == date && w.played == played && played > 0 &&
        w.scope_country == played && w.pending_id == pending_id && pending_id > 0 &&
        w.origin_country == origin_country && origin_country > 0 &&
        w.record_date == record_date && w.scope == scope && scope != 0 &&
        w.event_handle == event_handle && event_handle != 0 &&
        !w.event_key.empty() && w.event_key == w.expected_event_key;
}

inline bool executable_choice(const Witness& w, int date, int played, int pending_id,
                              int origin_country, int record_date, std::uint64_t scope,
                              std::uint64_t event_handle, int option_index) {
    return current_instance(w, date, played, pending_id, origin_country, record_date,
                            scope, event_handle) && w.option_unique &&
        w.eligibility_available && w.option_index == option_index && option_index >= 0 &&
        !w.option_key.empty() && w.option_key == w.expected_option_key &&
        w.eligible && w.constructed && w.can_execute;
}

} // namespace iron::events::record_choice
