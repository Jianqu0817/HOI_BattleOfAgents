#pragma once
#include "army_organization_native_reader.hpp"
namespace iron {
struct NativeHierarchyGroup {
    std::uintptr_t pointer{};
    std::uint64_t handle{}, theatre_handle{}, parent_handle{};
    bool army_group{};
    std::vector<std::uint64_t> member_handles, child_handles;
};
struct NativeHierarchyTheatre {
    std::uint64_t handle{};
    std::vector<std::uint64_t> registered_group_handles;
};
struct NativeArmyHierarchy {
    NativeArmySnapshot membership;
    std::vector<NativeHierarchyTheatre> theatres;
    std::vector<NativeHierarchyGroup> groups;
};
bool read_native_army_hierarchy(std::uintptr_t image, std::string_view tag,
                               NativeArmyHierarchy&, std::string& error);
std::string native_army_hierarchy_json(const NativeArmyHierarchy&, std::string_view tag);
} // namespace iron
