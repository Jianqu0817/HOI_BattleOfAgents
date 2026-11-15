#pragma once

#include <cstdint>
#include <string_view>
#include <vector>

namespace iron::events::choice {

struct Witness {
    int date{}, played{}, scope_country{}, pending_id{}, origin_country{}, option_index{};
    std::uint64_t window{}, event_handle{};
    bool paused{}, window_present{}, registered{}, window_identity{}, popup_identity{};
    bool event_identity{}, scope_identity{}, active{}, record_unique{}, option_unique{};
    bool eligible{}, constructed{}, can_execute{};
    std::string_view event_key, expected_event_key, option_key, expected_option_key;
};

inline bool current_instance(const Witness& w, int date, int played,
                             std::uint64_t window, std::uint64_t event_handle,
                             int pending_id) {
    return w.paused && w.window_present && w.registered && w.window_identity &&
        w.popup_identity && w.event_identity && w.scope_identity && w.active &&
        w.record_unique && w.date == date && w.played == played && played > 0 &&
        w.scope_country == played && w.pending_id == pending_id && pending_id > 0 &&
        w.origin_country > 0 && w.window == window && window != 0 &&
        w.event_handle == event_handle && event_handle != 0 &&
        !w.event_key.empty() && w.event_key == w.expected_event_key;
}

inline bool executable_choice(const Witness& w, int date, int played,
                              std::uint64_t window, std::uint64_t event_handle,
                              int pending_id, int option_index) {
    return current_instance(w, date, played, window, event_handle, pending_id) &&
        w.option_unique && w.option_index == option_index && option_index >= 0 &&
        !w.option_key.empty() && w.option_key == w.expected_option_key &&
        w.eligible && w.constructed && w.can_execute;
}

inline bool resolved_window(const Witness& w, int date, int played,
                            std::uint64_t window, std::uint64_t event_handle,
                            int pending_id, bool pending_record_absent,
                            bool normal_close_route) {
    return w.paused && w.window_present && w.registered && w.window_identity &&
        w.popup_identity && w.event_identity && w.scope_identity && w.active &&
        pending_record_absent && normal_close_route && w.date == date &&
        w.played == played && played > 0 && w.scope_country == played &&
        w.pending_id == pending_id && pending_id > 0 && w.origin_country > 0 &&
        w.window == window && window != 0 && w.event_handle == event_handle &&
        event_handle != 0 && !w.event_key.empty() &&
        w.event_key == w.expected_event_key;
}

struct AttemptKey {
    int date{}, pending_id{};
    std::uint64_t event_handle{};
    bool operator==(const AttemptKey&) const = default;
};

class AttemptGate {
public:
    bool contains(const AttemptKey& key) const {
        for (const auto& current : keys_) if (current == key) return true;
        return false;
    }
    bool remember(const AttemptKey& key) {
        if (contains(key)) return false;
        keys_.push_back(key);
        return true;
    }
    void release(const AttemptKey& key) {
        for (auto it = keys_.begin(); it != keys_.end();) {
            if (*it == key) it = keys_.erase(it);
            else ++it;
        }
    }
    std::size_t size() const { return keys_.size(); }

private:
    std::vector<AttemptKey> keys_;
};

inline bool unique_pending_record(int matching_id_count, int matching_event_count,
                                  bool record_event_matches, bool origin_matches) {
    return matching_id_count == 1 && matching_event_count == 1 &&
        record_event_matches && origin_matches;
}

} // namespace iron::events::choice
