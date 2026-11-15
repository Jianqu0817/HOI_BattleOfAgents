#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron {

struct ArmyReadbackUnitV2 {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uint64_t army_handle{};
    std::uint64_t theatre_handle{};
};

struct ArmyReadbackArmyV2 {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uint64_t theatre_handle{};
    std::vector<std::uint64_t> member_handles;
};

struct ArmyReadbackTheatreV2 {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
};

struct ArmyReadbackSnapshotV2 {
    int country{};
    int played{};
    int date_raw{};
    bool paused{};
    std::vector<ArmyReadbackUnitV2> units;
    std::vector<ArmyReadbackArmyV2> armies;
    std::vector<ArmyReadbackTheatreV2> theatres;
};

struct ArmyReadbackApiV2 {
    void* context{};
    bool (*read)(void*, std::string_view, ArmyReadbackSnapshotV2&, std::string& error){};
};

std::string army_organization_readback_v2_command(const ArmyReadbackApiV2&, std::string_view payload);

}  // namespace iron
