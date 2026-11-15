#pragma once
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>
#ifdef IRON_POLITICS_VALIDATED_V2
#define IRON_POLITICS_OPERATION "native_politics_v2"
#define IRON_POLITICS_VALIDATION_JSON "true"
#else
#define IRON_POLITICS_OPERATION "native_politics_v1"
#define IRON_POLITICS_VALIDATION_JSON "false"
#endif
namespace iron {
struct Law { std::uintptr_t pointer{},group{}; std::string id,slot; bool owned{}; std::int64_t cost_raw{},removal_raw{}; };
struct PoliticsSnapshot { int country{},played{},date_raw{}; bool paused{}; std::int64_t political_power_raw{}; std::vector<Law> laws; };
struct PoliticsResult { bool constructed_verified{},can_execute{},posted{},queue_accepted{}; };
struct PoliticsApi { void* context{}; bool(*read)(void*,std::string_view,PoliticsSnapshot&){}; bool(*command)(void*,int,const Law&,const Law&,bool,PoliticsResult&){}; };
std::string politics_command(const PoliticsApi&,std::string_view);
}
