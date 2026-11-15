#pragma once

#include "command_army_organization.hpp"

namespace iron {
std::string army_organization_v3_command(const ArmyOrganizationApi&, std::string_view payload);
}
