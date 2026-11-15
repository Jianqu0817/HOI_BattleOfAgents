#pragma once
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>
namespace iron {
struct ProductionLine { std::uintptr_t pointer{}; std::uint64_t handle{}; int priority{}, requested{}, active{}, auxiliary{}; };
struct ProductionSnapshot { int country{}, played{}, date_raw{}; bool paused{}; std::vector<ProductionLine> lines; };
struct ProductionCommandResult { bool constructed_verified{}, can_execute{}, posted{}, queue_accepted{}; };
struct ProductionApi {
 void* context{};
 bool (*read)(void*, std::string_view, ProductionSnapshot&){};
 bool (*command)(void*, const ProductionLine&, bool priority, int value, bool post, ProductionCommandResult&){};
};
std::string production_command(const ProductionApi&, std::string_view);
}
