#pragma once

#include "command_construction.hpp"

#include <optional>
#include <string>
#include <vector>

namespace iron {

struct ConstructionAddRequest {
    int province_id{};
    int building_type_id{};
    int amount{};
    int expected_queue_count{};
    std::int64_t expected_target_amount_raw{};
};

struct ConstructionLineTarget {
    std::uint64_t handle{};
    int amount_raw{}, location_id{}, building_type_id{}, slot_id{};
    std::string location_kind;
};

std::int64_t construction_target_amount(const std::vector<ConstructionLineTarget>&, int province_id, int building_type_id);

struct ConstructionAddResult {
    std::string error;
    std::int64_t before_target_amount_raw{};
    bool reference_verified{};
    bool target_identity_verified{};
    int reference_state{};
    int reference_building{};
    int reference_slot{};
    int context_province_id{};
    bool constructed_verified{};
    bool can_execute{};
    bool posted{};
    bool queue_accepted{};
};

struct ConstructionBuildingCatalogItem {
    int building_type_id{};
    std::string localized_name;
    std::string localized_plural;
    std::optional<bool> state_applicable;
    std::optional<bool> province_applicable;
    std::string applicability_evidence;
};

struct ConstructionAddApi {
    ConstructionApi queue;
    bool (*add)(void*, const ConstructionSnapshot&, const ConstructionAddRequest&,
                bool post, ConstructionAddResult&){};
    bool (*catalog)(void*, std::vector<ConstructionBuildingCatalogItem>&, std::string& error){};
    bool (*targets)(void*, const ConstructionSnapshot&, std::vector<ConstructionLineTarget>&, std::string& error){};
};

std::string construction_add_command(const ConstructionAddApi&, std::string_view payload);

}  // namespace iron
