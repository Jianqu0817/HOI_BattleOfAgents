#pragma once
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>
namespace iron::military_access_revoke {
struct Relation {
    std::uintptr_t handle{}, vtable_rva{};
    int owner{}, first{}, second{}, start_date_raw{};
    bool operator==(const Relation&) const = default;
};
struct PairSnapshot {
    bool paused{}; int date_raw{}, played{}, actor{}, recipient{};
    std::vector<Relation> rows;
    bool operator==(const PairSnapshot&) const = default;
};
}
