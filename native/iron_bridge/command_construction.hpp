#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron {

enum class GeneralLineKind : unsigned char { building, ship_refit, railway };
enum class ConstructionAction : unsigned char { reorder, remove };

struct ConstructionLine {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uintptr_t vtable{};
    int priority{};
    int amount_raw{};
    bool amount_known{};
    GeneralLineKind kind{GeneralLineKind::building};
};

struct ConstructionSnapshot {
    int country{};
    int played{};
    int date_raw{};
    bool paused{};
    std::vector<ConstructionLine> lines;
};

struct ConstructionCommandResult {
    bool constructed_verified{};
    bool can_execute{};
    bool posted{};
    bool queue_accepted{};
};

struct ConstructionApi {
    void* context{};
    bool (*read)(void*, std::string_view, ConstructionSnapshot&){};
    bool (*command)(void*, const ConstructionLine&, ConstructionAction,
                    int value, bool post, ConstructionCommandResult&){};
};

std::string construction_command(const ConstructionApi&, std::string_view payload);

}  // namespace iron
