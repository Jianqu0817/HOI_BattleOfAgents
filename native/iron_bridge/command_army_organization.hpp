#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron {

struct ArmyOrganizationUnit {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uint64_t army_handle{};
    std::uint64_t theatre_handle{};
};

struct ArmyOrganizationArmy {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uint64_t theatre_handle{};
    std::vector<std::uint64_t> member_handles;
};

struct ArmyOrganizationTheatre {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
};

struct ArmyOrganizationSnapshot {
    int country{};
    int played{};
    int date_raw{};
    bool paused{};
    std::vector<ArmyOrganizationUnit> units;
    std::vector<ArmyOrganizationArmy> armies;
    std::vector<ArmyOrganizationTheatre> theatres;
};

struct ArmyOrganizationCreateResult {
    std::string error;
    std::uint64_t command_theatre_handle{};
    int command_member_count{};
    bool constructed_verified{};
    bool can_execute{};
    bool posted{};
    bool queue_accepted{};
};

struct ArmyOrganizationApi {
    void* context{};
    bool (*read)(void*, std::string_view, ArmyOrganizationSnapshot&){};
    bool (*create_army)(void*, const ArmyOrganizationSnapshot&,
                        const std::vector<const ArmyOrganizationUnit*>&,
                        const ArmyOrganizationTheatre&, bool post,
                        ArmyOrganizationCreateResult&){};
};

std::string army_organization_command(const ArmyOrganizationApi&, std::string_view payload);

}  // namespace iron
