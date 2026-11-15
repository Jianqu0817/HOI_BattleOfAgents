// Readback-only v2 fake-memory host. It includes the shipped adapter and uses
// only synthetic process memory plus read-only lookup stubs.
#define IRON_ARMY_ORGANIZATION_V2_TEST_HOST 1
#include "army_organization_exp_v2_sidecar.cpp"

#include <cassert>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <unordered_map>

namespace {
using U = std::uintptr_t;
struct NativeString { char text[16]; std::uint64_t size, capacity; };

U game_state{}, idler{}, country_table{}, ita{}, theatre{}, army_one{}, army_two{}, army_three{}, group{};
U allocator_token{};
std::unordered_map<std::uint64_t, U> resolved;
std::vector<U> allocations;

template <class T> void put(U address, T value) { std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value)); }
template <class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}
U alloc(std::size_t size) {
    auto* value = std::calloc(1, size);
    assert(value);
    allocations.push_back(reinterpret_cast<U>(value));
    return reinterpret_cast<U>(value);
}

void* __fastcall fake_parse_tag(void* destination, const NativeString* input) {
    assert(input && input->size == 3 && std::memcmp(input->text, "ITA", 3) == 0);
    const int index = 16;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}
void* __fastcall fake_country_of(const void* tag_ref) {
    int index{};
    std::memcpy(&index, tag_ref, sizeof(index));
    return index == 16 ? reinterpret_cast<void*>(ita) : nullptr;
}
void* __fastcall fake_resolve(const std::uint64_t* handle) {
    if (!handle) return nullptr;
    const auto found = resolved.find(*handle);
    return found == resolved.end() ? nullptr : reinterpret_cast<void*>(found->second);
}
void* __fastcall fake_theatre_of(void* army) {
    return reinterpret_cast<void*>(get<U>(reinterpret_cast<U>(army) + 0x2a0));
}
template <class Function> void hook(std::uintptr_t rva, Function function) {
    const U target = reinterpret_cast<U>(function);
    unsigned char bytes[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    std::memcpy(bytes + 2, &target, sizeof(target));
    std::memcpy(reinterpret_cast<void*>(image + rva), bytes, sizeof(bytes));
}

void setup() {
    image = reinterpret_cast<U>(VirtualAlloc(nullptr, 0x4000000, MEM_RESERVE | MEM_COMMIT,
                                              PAGE_EXECUTE_READWRITE));
    assert(image);
    hook(0x1168ae0, fake_parse_tag);
    hook(0xc07690, fake_country_of);
    hook(0x2284870, fake_resolve);
    hook(0xc4f0e0, fake_theatre_of);

    game_state = alloc(0x700);
    idler = alloc(0x700);
    country_table = alloc(17 * sizeof(U));
    ita = alloc(0x1100);
    army_one = alloc(0x400);
    army_two = alloc(0x400);
    army_three = alloc(0x400);
    allocator_token = alloc(0x40);
    const U unit_array = alloc(3 * sizeof(U));

    put<U>(image + 0x33dd6b0, game_state);
    put<U>(image + 0x33ddb10, idler);
    put<U>(game_state + 0x310, country_table);
    put<int>(game_state + 0x31c, 17);
    put<U>(country_table + 16 * sizeof(U), ita);
    put<int>(game_state + 0x468, 60793796);
    put<int>(game_state + 0x520, 16);
    put<U>(idler, image + 0x29e58d8);
    put<unsigned char>(idler + 0x6c1, 1);

    put<U>(ita, image + 0x2864730);
    put<int>(ita + 8, 16);
    put<U>(ita + 0x290, unit_array);
    put<int>(ita + 0x298, 3);
    put<int>(ita + 0x29c, 3);

    theatre = alloc(0x100);
    put<U>(theatre, image + 0x29f22b8);
    put<std::uint64_t>(theatre + 8, (std::uint64_t{16} << 32) | 67);
    resolved[get<std::uint64_t>(theatre + 8)] = theatre;

    const std::array<U, 3> units{army_one, army_two, army_three};
    for (std::size_t i = 0; i < units.size(); ++i) {
        const U unit = units[i];
        const auto handle = (static_cast<std::uint64_t>(1090 + i) << 32) | 51;
        put<U>(unit, image + 0x29d6d98);
        put<std::uint64_t>(unit + 0x18, handle);
        put<U>(unit + 0x2a0, theatre);
        put<U>(unit_array + i * sizeof(U), unit);
        resolved[handle] = unit + 0x10;
    }

    group = alloc(0x2c0);
    put<U>(group, image + 0x29cedc0);
    put<std::uint64_t>(group + 8, (std::uint64_t{1662} << 32) | 53);
    put<U>(group + 0x40, theatre);
    put<unsigned char>(group + 0x39, 0);
    const U member_array = alloc(2 * sizeof(U));
    put<U>(member_array, army_one + 0xb8);
    put<U>(member_array + sizeof(U), army_two + 0xb8);
    put<U>(group + 0x50, member_array);
    put<int>(group + 0x58, 2);
    put<int>(group + 0x5c, 2);
    put<U>(group + 0x60, allocator_token);
    put<U>(army_one + 0xc0, group);
    put<U>(army_two + 0xc0, group);
    put<U>(army_three + 0xc0, 0);
    for (const U member : {army_one + 0xb8, army_two + 0xb8}) {
        put<U>(member, image + 0x29d6fe8);
    }
    resolved[get<std::uint64_t>(group + 8)] = group;
}

void require(bool condition, const char* message) {
    if (!condition) { std::cerr << "FAILED: " << message << '\n'; std::abort(); }
}
std::string run(const char* payload) {
    const char* result = callback(image, payload);
    require(result != nullptr, "v2 sidecar returned a response");
    return result;
}

}  // namespace

int main() {
    setup();
    const auto status = run("status");
    require(status.find("\"readback_only\":true") != std::string::npos &&
            status.find("\"post_enabled\":false") != std::string::npos,
            "v2 has no write path");

    const auto list = run("list ITA");
    require(list.find("\"army_handle\":\"0x67e00000035\"") != std::string::npos &&
            list.find("\"member_count\":2") != std::string::npos &&
            list.find("\"member_handles\":[\"0x44200000033\",\"0x44300000033\"]") != std::string::npos,
            "v2 maps CArmy+0xb8 member subobjects back to the complete owned CArmy roster");

    require(run("post_create_army 60793796 ITA 0x1000000043 3 1 2 1090 0x44200000033 1091 0x44300000033")
                .find("mutation is disabled") != std::string::npos,
            "readback-only v2 cannot replay the accepted create command");

    const U member_array = get<U>(group + 0x50);
    put<U>(army_one + 0xb8, image + 0x29d6d98);
    require(run("list ITA").find("member_subobject_vtable_mismatch") != std::string::npos,
            "corrupt member subobject vtable is rejected");
    put<U>(army_one + 0xb8, image + 0x29d6fe8);

    const U foreign = alloc(0x400);
    put<U>(foreign, image + 0x29d6d98);
    put<std::uint64_t>(foreign + 0x18, (std::uint64_t{9000} << 32) | 51);
    put<U>(foreign + 0xc0, group);
    put<U>(foreign + 0x2a0, theatre);
    put<U>(foreign + 0xb8, image + 0x29d6fe8);
    put<U>(member_array, foreign + 0xb8);
    require(run("list ITA").find("foreign_member_subobject_not_in_current_own_division_array") != std::string::npos,
            "foreign-but-well-formed member subobject is rejected");
    put<U>(member_array, army_one + 0xb8);

    put<U>(member_array, army_one);
    require(run("list ITA").find("member_subobject_vtable_mismatch") != std::string::npos,
            "base CArmy pointer is not accepted as a member subobject");
    put<U>(member_array, army_one + 0xb8);

    const U other_group = alloc(0x2c0);
    put<U>(other_group, image + 0x29cedc0);
    put<std::uint64_t>(other_group + 8, (std::uint64_t{1663} << 32) | 53);
    put<U>(other_group + 0x40, theatre);
    put<unsigned char>(other_group + 0x39, 0);
    const U other_members = alloc(sizeof(U));
    put<U>(other_members, army_one + 0xb8);
    put<U>(other_group + 0x50, other_members);
    put<int>(other_group + 0x58, 1);
    put<int>(other_group + 0x5c, 1);
    put<U>(other_group + 0x60, allocator_token);
    resolved[get<std::uint64_t>(other_group + 8)] = other_group;
    put<U>(army_one + 0xc0, other_group);
    const auto bad_parent = run("list ITA");
    require(bad_parent.find("member_subobject_parent_backlink_mismatch") != std::string::npos,
            "valid own member with the wrong parent backlink is rejected");
    put<U>(army_one + 0xc0, group);

    std::cout << "{\"included_sidecar\":true,\"readback_only\":true,\"member_subobject_layout\":\"CArmy+0xb8\",\"corrupt_foreign_and_wrong_parent_members_rejected\":true,\"post_calls\":0}\n";
    for (const auto pointer : allocations) std::free(reinterpret_cast<void*>(pointer));
    return 0;
}
