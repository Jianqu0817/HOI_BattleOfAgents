#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron {

struct NativeArmyUnit {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uint64_t army_handle{};
    std::uint64_t theatre_handle{};
};

struct NativeArmyGroup {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uint64_t theatre_handle{};
    std::vector<std::uint64_t> member_handles;
};

struct NativeArmyTheatre {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
};

struct NativeArmySnapshot {
    int country{};
    int played{};
    int date_raw{};
    bool paused{};
    std::vector<NativeArmyUnit> units;
    std::vector<NativeArmyGroup> armies;
    std::vector<NativeArmyTheatre> theatres;
};

bool read_native_army_snapshot(std::uintptr_t image_base, std::string_view tag,
                               NativeArmySnapshot&, std::string& error);

}  // namespace iron
