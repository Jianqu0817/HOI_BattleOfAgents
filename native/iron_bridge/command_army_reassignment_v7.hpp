#pragma once

#include "command_army_organization.hpp"

namespace iron {

struct ArmyOrganizationExpActionResult {
    std::string error;
    bool constructed_verified{};
    bool can_execute{};
    bool posted{};
    bool queue_accepted{};
};

struct ArmyOrganizationExpApi {
    void* context{};
    bool (*read)(void*, std::string_view, ArmyOrganizationSnapshot&){};
    bool (*reassign_members)(void*, const ArmyOrganizationSnapshot&,
                             const ArmyOrganizationArmy&,
                             const std::vector<const ArmyOrganizationUnit*>&,
                             bool post, ArmyOrganizationExpActionResult&){};
    bool (*delete_army)(void*, const ArmyOrganizationSnapshot&,
                        const ArmyOrganizationArmy&, bool post,
                        ArmyOrganizationExpActionResult&){};
};

std::string army_reassignment_v7_command(const ArmyOrganizationExpApi&,
                                         std::string_view payload, bool roster_only = false);

}  // namespace iron
