#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron {

struct ContinuousFocus {
    std::uintptr_t pointer{};
    std::uintptr_t palette{};
    std::string id;
    std::string name;
    bool palette_matches{};
    std::int64_t daily_cost_raw{};
    bool daily_cost_known{};
    bool available{};
    bool available_known{};
    bool enabled{};
    bool enabled_known{};
    bool can_execute{};
    bool can_execute_known{};
};

struct ProgressionSnapshot {
    int country{};
    int played{};
    int date_raw{};
    bool paused{};
    std::string country_tag;
    std::array<unsigned char, 16> native_tag{};
    std::uintptr_t country_palette{};
    bool has_regular_focus{};
    std::string regular_focus_id;
    bool has_continuous_focus{};
    std::string continuous_focus_id;
    std::int64_t political_power_raw{};
    bool continuous_focus_database_complete{};
    std::vector<ContinuousFocus> continuous_focuses;
};

enum class ContinuousFocusAction : unsigned char { set, drop };

struct ProgressionCommandResult {
    bool constructed_verified{};
    bool can_execute{};
    bool posted{};
    bool queue_accepted{};
};

struct ProgressionApi {
    void* context{};
    bool (*read)(void*, std::string_view, ProgressionSnapshot&){};
    bool (*lookup_focus)(void*, const ProgressionSnapshot&, std::string_view, ContinuousFocus&){};
    bool (*command)(void*, const ProgressionSnapshot&, const ContinuousFocus*,
                    ContinuousFocusAction, bool post, ProgressionCommandResult&){};
    bool (*diagnose)(void*, ProgressionSnapshot&){};
};

std::string progression_command(const ProgressionApi&, std::string_view payload);

}  // namespace iron

