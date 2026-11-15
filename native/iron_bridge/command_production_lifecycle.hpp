#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron::production_lifecycle {

struct Line {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    int priority{};
    int requested_factories{};
    int active_factories{};
    int auxiliary_factory_count_raw{};
    std::uint64_t equipment_variant_handle{};
    std::uint64_t manufacturer_handle{};
    bool equipment_type_key_known{};
    std::string equipment_type_key;
    bool efficiency_known{};
    bool efficiency_cap_known{};
    std::int64_t efficiency_current_raw{};
    std::int64_t efficiency_cap_raw{};
    std::uint64_t refit_source_ship_handle{};
    bool naval_work_known{};
    std::int64_t naval_produced_raw{}, naval_unit_cost_raw{}, naval_speed_raw{};
    int naval_reserved_manpower{}, naval_amount{};
    bool line_manufacturer_known{};
    std::uint64_t line_manufacturer_handle{};
};

struct Model {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uint64_t manufacturer_handle{};
    bool equipment_type_key_known{};
    std::string equipment_type_key;
    std::string factory_category{"unknown"};
};

struct Snapshot {
    int country{};
    int played{};
    int date_raw{};
    bool paused{};
    std::int64_t political_power_raw{};
    bool political_power_known{};
    int queue_count{};
    std::vector<Line> lines;
    bool available_models_known{};
    std::vector<Model> available_models;
};

enum class Action { add_line, set_model, remove_line };

struct Request {
    Action action{};
    bool manufacturer_none_selected{};
    std::uint64_t line_handle{};
    std::uint64_t expected_equipment_variant_handle{};
    std::uint64_t target_equipment_variant_handle{};
    int expected_priority{};
    int expected_requested_factories{};
    int expected_queue_count{};
    int expected_active_factories{}, expected_reserved_manpower{};
    std::int64_t expected_produced_raw{}, expected_unit_cost_raw{};
};

struct Result {
    std::string error;
    std::uint64_t resolved_equipment_variant_handle{};
    std::uint64_t resolved_manufacturer_handle{};
    bool source_identity_verified{};
    bool target_identity_verified{};
    bool constructed_verified{};
    bool can_execute{};
    bool posted{};
    bool queue_accepted{};
};

struct Api {
    void* context{};
    bool (*read)(void*, std::string_view, Snapshot&){};
    bool (*command)(void*, const Snapshot&, const Request&, bool post, Result&){};
};

std::string command(const Api&, std::string_view payload);

}  // namespace iron::production_lifecycle
