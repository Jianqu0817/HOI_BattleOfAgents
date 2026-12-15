#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <Windows.h>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include "command_move.hpp"

namespace {
using Address = std::uintptr_t;
constexpr int date = 60793839;
constexpr std::uint64_t division_handle = 0xf6300001269;
Address image{}, division{}, country{}, idler{};
int allocations{}, deletions{}, can_calls{}, posts{};
bool route_available = true;
int observed_path[]{3773, 6790, 3780};
struct Tag { char text[16]; std::uint64_t size, capacity; };

void expect(bool condition, const char* text) {
    if (!condition) { std::cerr << text << '\n'; std::abort(); }
}
template<class Value> void put(Address location, Value data) {
    std::memcpy(reinterpret_cast<void*>(location), &data, sizeof(data));
}
template<class Value> Value get(Address location) {
    Value data{};
    std::memcpy(&data, reinterpret_cast<const void*>(location), sizeof(data));
    return data;
}
template<class Function> void hook(Address offset, Function function) {
    unsigned char trampoline[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    const auto pointer = reinterpret_cast<Address>(function);
    std::memcpy(trampoline + 2, &pointer, sizeof(pointer));
    std::memcpy(reinterpret_cast<void*>(image + offset), trampoline, sizeof(trampoline));
}
void* parse(void* output, const Tag* tag) {
    put(reinterpret_cast<Address>(output), tag->size == 3 && std::memcmp(tag->text, "ITA", 3) == 0 ? 1 : 0);
    return output;
}
void* country_of(const int* index) { return *index == 1 ? reinterpret_cast<void*>(country) : nullptr; }
void* resolve(const std::uint64_t* handle) {
    return *handle == division_handle ? reinterpret_cast<void*>(division + 0x10) : nullptr;
}
void* queue(void* idler_argument) {
    expect(reinterpret_cast<Address>(idler_argument) == idler, "queue belongs to the verified in-game idler");
    return idler_argument;
}
void* allocate(std::size_t size) {
    expect(size == 0x50, "normal strategic command object size");
    ++allocations;
    return std::calloc(1, size);
}
void* strategic_constructor(void* object, void* army, int target, unsigned char replace, int priority) {
    expect(reinterpret_cast<Address>(army) == division && target == 3780 &&
           replace == 1 && priority == 2, "exact normal map click parameters");
    const auto command = reinterpret_cast<Address>(object);
    put(command, image + 0x2a2df20);
    put(command + 0x28, image + 0x2a1fc68);
    put(command + 0x30, std::uint32_t{0x364a});
    put(command + 0x38, division_handle);
    put(command + 0x40, target);
    put(command + 0x44, replace);
    put(command + 0x48, priority);
    return object;
}
void* destroy(void* object, unsigned flags) {
    expect(flags == 1, "normal scalar deleting destructor");
    ++deletions;
    std::free(object);
    return nullptr;
}
bool can(void*, void* tooltip) {
    expect(!tooltip, "native route probe with no UI tooltip");
    ++can_calls;
    return route_available;
}
unsigned char read_mode(void* army) {
    return get<unsigned char>(reinterpret_cast<Address>(army) + 0x2af);
}
bool post(void*, void* object, unsigned char flag) {
    expect(!flag, "normal queue flags");
    ++posts;
    put(division + 0x2af, static_cast<unsigned char>(1));
    put(division + 0x200, reinterpret_cast<Address>(observed_path));
    put(division + 0x20c, 3);
    destroy(object, 1);
    return true;
}
}

int main() {
    image = reinterpret_cast<Address>(VirtualAlloc(nullptr, 0x3500000, MEM_RESERVE | MEM_COMMIT,
                                                  PAGE_EXECUTE_READWRITE));
    expect(image != 0, "allocate synthetic image");
    alignas(8) unsigned char world[0x600]{}, owner[0x400]{}, clock[0x700]{}, army[0x400]{}, province[0x180]{};
    division = reinterpret_cast<Address>(army);
    country = reinterpret_cast<Address>(owner);
    idler = reinterpret_cast<Address>(clock);
    const auto state = reinterpret_cast<Address>(world);
    const auto location = reinterpret_cast<Address>(province);
    Address rows[]{division};
    Address countries[]{0, country};
    put(image + 0x33dd6b0, state);
    put(image + 0x33ddb08, idler);
    put(state + 0x310, reinterpret_cast<Address>(countries));
    put(state + 0x31c, 2);
    put(state + 0x468, date);
    put(state + 0x520, 1);
    put(country, image + 0x2864730);
    put(country + 8, 1);
    put(country + 0x290, reinterpret_cast<Address>(rows));
    put(country + 0x298, 1);
    put(country + 0x29c, 1);
    put(idler, image + 0x29e58d8);
    put(idler + 0x6c1, static_cast<unsigned char>(1));
    put(division, image + 0x29d6d98);
    put(division + 0x18, division_handle);
    put(division + 0x1f0, location);
    put(location + 0xa4, 11891);

    hook(0x1168ae0, parse);
    hook(0xc07690, country_of);
    hook(0x2284870, resolve);
    hook(0xb8e400, queue);
    hook(0x25a01dc, allocate);
    hook(0x13f7ff0, strategic_constructor);
    hook(0x14022d0, can);
    hook(0xe22120, destroy);
    hook(0xc570e0, read_mode);
    hook(0x22c4250, post);
    FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(image), 0x3500000);

    const auto request = [&](std::string_view command) { return iron::command_army(image, command, false, true); };
    const auto before = request("inspect_strategic 60793839 ITA 3939");
    expect(before.find("\"strategic_redeployment\":false") != before.npos && before.find("\"path\":[]") != before.npos,
           "independent mode and initial empty path");
    expect(request("post_transport 60793839 ITA 3939 11891 - 3780").find("not enabled") != before.npos,
           ".5 still does not route naval transport");
    expect(iron::command_army(image, "build_strategic 60793839 ITA 3939 11891 - 3780").find("not enabled") != before.npos,
           "old profiles are not opted into strategic actions");
    expect(request("build_strategic 60793838 ITA 3939 11891 - 3780").find("paused date") != before.npos
           && allocations == 0, "guard stale date before allocation");
    expect(request("post_strategic 60793839 GER 3939 11891 - 3780").find("played country") != before.npos
           && posts == 0, "guard foreign target before posting");

    put(division + 0x24d, static_cast<unsigned char>(1));
    put(division + 0x1b4, 1);
    const auto limited = request("inspect_strategic 60793839 ITA 3939");
    expect(limited.find("\"linked_count\":1") != limited.npos &&
           limited.find("\"first_hop_limited\":true") != limited.npos &&
           limited.find("\"full_route_eligible\":false") != limited.npos,
           "independent readback identifies a stock first-hop restriction");
    expect(request("build_strategic 60793839 ITA 3939 11891 - 3780").find("full route requires") != limited.npos &&
           allocations == 0 && can_calls == 0 && posts == 0,
           "first-hop division rejected before allocating a strategic command");
    put(division + 0x24d, static_cast<unsigned char>(0));
    expect(request("post_strategic 60793839 ITA 3939 11891 - 3780").find("full route requires") != limited.npos &&
           allocations == 0 && can_calls == 0 && posts == 0,
           "existing linked assignments can set the stock first-hop flag on commit");
    put(division + 0x1b4, 0);

    const auto quote = request("build_strategic 60793839 ITA 3939 11891 - 3780");
    expect(quote.find("\"can_execute\":true") != quote.npos && quote.find("\"target\":3780") != quote.npos &&
           quote.find("\"full_route_preflight_verified\":true") != quote.npos &&
           can_calls == 1 && posts == 0 && request("inspect_strategic 60793839 ITA 3939") == before,
           "built verifies stock mode without changing the route");
    route_available = false;
    const auto refused = request("post_strategic 60793839 ITA 3939 11891 - 3780");
    expect(refused.find("\"can_execute\":false") != refused.npos && posts == 0,
           "stock unreachable result never posts");
    route_available = true;
    const auto receipt = request("post_strategic 60793839 ITA 3939 11891 - 3780");
    expect(receipt.find("\"posted\":true") != receipt.npos && receipt.find("\"effect_verified\":false") != receipt.npos &&
           allocations == deletions && posts == 1, "one normal Post cannot claim its own effect");
    const auto after = request("inspect_strategic 60793839 ITA 3939");
    expect(after.find("\"strategic_redeployment\":true") != after.npos && after.find("\"path\":[3773,6790,3780]") != after.npos,
           "independent mode and full route readback");
    expect(request("post_strategic 60793839 ITA 3939 11891 - 3780").find("expected path changed") != after.npos
           && posts == 1, "stale route cannot replay");
    VirtualFree(reinterpret_cast<void*>(image), 0, MEM_RELEASE);
    std::cout << "Strategic redeployment host passed: exact constructor, native Can, one normal Post, independent mode/path.\n";
}
