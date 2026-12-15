// Included-sidecar host with synthetic memory. Native constructors, CanExecute,
// Post and group mutation are deterministic stubs; no game process is touched.
#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_reassignment_v7_sidecar.cpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <unordered_map>

namespace {
using U = std::uintptr_t;

struct HostNativeString { char text[16]; std::uint64_t size, capacity; };
struct PdxArray { void** data; int capacity; int count; void* allocator; };

U game_state{}, idler{}, country_table{}, ger{}, theatre{};
std::array<U, 4> units{};
U queue_token{}, vector_allocator{};
std::unordered_map<std::uint64_t, U> resolved;
std::unordered_map<U, std::vector<U>> group_members;
std::vector<U> allocated;
int constructor_calls{}, delete_constructor_calls{}, can_execute_calls{}, delete_can_calls{};
int destructor_calls{}, post_calls{};
bool can_execute_result = true;
bool delete_can_result = true;
bool post_accept = true, post_mutates = true;

template <class T> void put(U address, T value) {
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
}
template <class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}
U alloc(std::size_t size) {
    auto* value = std::calloc(1, size);
    assert(value);
    allocated.push_back(reinterpret_cast<U>(value));
    return reinterpret_cast<U>(value);
}

void* __fastcall fake_parse_tag(void* destination, const HostNativeString* input) {
    assert(input && input->size == 3 && std::memcmp(input->text, "GER", 3) == 0);
    const int index = 8;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}
void* fake_country_of(const void* tag) {
    int index{};
    std::memcpy(&index, tag, sizeof(index));
    return index == 8 ? reinterpret_cast<void*>(ger) : nullptr;
}
void* fake_resolve(const std::uint64_t* handle) {
    if (!handle) return nullptr;
    const auto found = resolved.find(*handle);
    return found == resolved.end() ? nullptr : reinterpret_cast<void*>(found->second);
}
void* fake_theatre_of(void* army) {
    return reinterpret_cast<void*>(get<U>(reinterpret_cast<U>(army) + 0x2a0));
}
void* __fastcall fake_allocate(std::size_t size) { return reinterpret_cast<void*>(alloc(size)); }

void write_group_members(U group) {
    const auto found = group_members.find(group);
    assert(found != group_members.end());
    const auto& members = found->second;
    const U data = alloc(std::max<std::size_t>(1, members.size()) * sizeof(U));
    for (std::size_t i = 0; i < members.size(); ++i) {
        const auto member = members[i];
        put<U>(member + 0xb8, image + 0x29d6fe8);
        put<U>(member + 0xc0, group);
        put<U>(member + 0xc0 + 0x10, 0); // unrelated field remains deterministic
        put<U>(member + 0xb8 + 8, group);
        put<U>(data + i * sizeof(U), member + 0xb8);
    }
    put<U>(group + 0x50, data);
    put<int>(group + 0x58, static_cast<int>(members.size()));
    put<int>(group + 0x5c, static_cast<int>(members.size()));
    put<U>(group + 0x60, vector_allocator);
}

U make_group(std::uint64_t handle, const std::vector<U>& members) {
    const U group = alloc(0x2c0);
    put<U>(group, image + 0x29cedc0);
    put<std::uint64_t>(group + 8, handle);
    put<unsigned char>(group + 0x39, 0);
    put<U>(group + 0x40, theatre);
    group_members[group] = members;
    write_group_members(group);
    resolved[handle] = group;
    return group;
}

void* __fastcall fake_reassign_ctor(void* command, const PdxArray* divisions,
                                    void* target_group, int order_id, unsigned char flag) {
    ++constructor_calls;
    const U cmd = reinterpret_cast<U>(command);
    assert(divisions && divisions->data && divisions->count > 0);
    assert(target_group && group_members.contains(reinterpret_cast<U>(target_group)));
    assert(order_id == 0 && flag == 0);
    const auto group_handle = get<std::uint64_t>(reinterpret_cast<U>(target_group) + 8);
    put<U>(cmd, image + 0x2a84ce0);
    put<U>(cmd + 0x38, vector_allocator);
    put<std::uint64_t>(cmd + 0x40, group_handle);
    put<int>(cmd + 0x48, order_id);
    put<unsigned char>(cmd + 0x4c, flag);
    const U handles = alloc(static_cast<std::size_t>(divisions->count) * sizeof(std::uint64_t));
    for (int i = 0; i < divisions->count; ++i) {
        const U unit = reinterpret_cast<U>(divisions->data[i]);
        put<std::uint64_t>(handles + static_cast<U>(i) * sizeof(std::uint64_t), get<std::uint64_t>(unit + 0x18));
    }
    put<U>(cmd + 0x28, handles);
    put<int>(cmd + 0x30, divisions->count);
    put<int>(cmd + 0x34, divisions->count);
    return command;
}

bool fake_reassign_can_execute(void* command, void* reason_arg) {
    ++can_execute_calls;
    const U cmd = reinterpret_cast<U>(command);
    assert(get<U>(cmd) == image + 0x2a84ce0);
    assert(get<int>(cmd + 0x48) == 0 && get<unsigned char>(cmd + 0x4c) == 0);
    const int count = get<int>(cmd + 0x34);
    assert(count > 0 && count == get<int>(cmd + 0x30));
    const U data = get<U>(cmd + 0x28);
    assert(data);
    for (int i = 0; i < count; ++i) {
        const auto handle = get<std::uint64_t>(data + static_cast<U>(i) * sizeof(std::uint64_t));
        const auto found = resolved.find(handle);
        assert(found != resolved.end());
        assert(get<U>(found->second - 0x10 + 0x2a0) == theatre);
        assert(get<U>(found->second - 0x10 + 0xc0) != resolved.at(get<std::uint64_t>(cmd + 0x40)));
    }
    if (!can_execute_result && reason_arg) {
        auto* reason = static_cast<HostNativeString*>(reason_arg);
        std::memcpy(reason->text, "rejected", 8);
        reason->size = 8;
        reason->capacity = 15;
    }
    return can_execute_result;
}

void* __fastcall fake_delete_ctor(void* command, void* target_group) {
    ++delete_constructor_calls;
    const U cmd = reinterpret_cast<U>(command);
    assert(target_group && group_members.contains(reinterpret_cast<U>(target_group)));
    put<U>(cmd, image + 0x2a84620);
    put<std::uint64_t>(cmd + 0x28, get<std::uint64_t>(reinterpret_cast<U>(target_group) + 8));
    return command;
}
bool fake_delete_can_execute(void* command) {
    ++delete_can_calls;
    const U cmd = reinterpret_cast<U>(command);
    assert(get<U>(cmd) == image + 0x2a84620);
    const auto handle = get<std::uint64_t>(cmd + 0x28);
    assert(resolved.contains(handle));
    return delete_can_result;
}
void* __fastcall fake_destroy(void* command, unsigned flags) {
    ++destructor_calls;
    assert(flags == 1);
    (void)command;
    return nullptr;
}
void* __fastcall fake_get_queue(void* object) {
    assert(reinterpret_cast<U>(object) == idler);
    return &queue_token;
}

void move_unit_to_target(U unit, U target) {
    const U current = get<U>(unit + 0xc0);
    if (current) {
        auto& members = group_members.at(current);
        const auto member = std::find(members.begin(), members.end(), unit);
        assert(member != members.end());
        members.erase(member);
        write_group_members(current);
    }
    auto& target_members = group_members.at(target);
    target_members.push_back(unit);
    put<U>(unit + 0xc0, target);
    put<U>(unit + 0xb8 + 8, target);
    write_group_members(target);
}

bool __fastcall fake_post(void* queue, void* command, unsigned char flag) {
    ++post_calls;
    assert(queue == &queue_token && flag == 0);
    const U cmd = reinterpret_cast<U>(command);
    if (!post_accept) return false;
    const auto vtable = get<U>(cmd);
    if (!post_mutates) return true;
    if (vtable == image + 0x2a84ce0) {
        const auto target_handle = get<std::uint64_t>(cmd + 0x40);
        const U target = resolved.at(target_handle);
        const U data = get<U>(cmd + 0x28);
        const int count = get<int>(cmd + 0x34);
        for (int i = 0; i < count; ++i) {
            const auto handle = get<std::uint64_t>(data + static_cast<U>(i) * sizeof(std::uint64_t));
            move_unit_to_target(resolved.at(handle) - 0x10, target);
        }
        return true;
    }
    assert(vtable == image + 0x2a84620);
    const auto target_handle = get<std::uint64_t>(cmd + 0x28);
    const U target = resolved.at(target_handle);
    for (const auto member : group_members.at(target)) {
        put<U>(member + 0xc0, 0);
        put<U>(member + 0xb8 + 8, 0);
    }
    group_members.erase(target);
    resolved.erase(target_handle);
    return true;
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
    vector_allocator = image + 0x1000;
    hook(0x1168ae0, fake_parse_tag);
    hook(0xc07690, fake_country_of);
    hook(0x2284870, fake_resolve);
    hook(0xc4f0e0, fake_theatre_of);
    hook(0x25a01dc, fake_allocate);
    hook(0x18c7860, fake_reassign_ctor);
    hook(0x18de970, fake_reassign_can_execute);
    hook(0x18c6f30, fake_delete_ctor);
    hook(0x18de370, fake_delete_can_execute);
    hook(0x13e06d0, fake_destroy);
    hook(0xb8e400, fake_get_queue);
    hook(0x22c4250, fake_post);

    game_state = alloc(0x700);
    idler = alloc(0x700);
    country_table = alloc(9 * sizeof(U));
    ger = alloc(0x1100);
    theatre = alloc(0x100);
    vector_allocator = alloc(0x40);
    const U unit_array = alloc(units.size() * sizeof(U));
    for (auto& unit : units) unit = alloc(0x400);

    put<U>(image + 0x33dd6b0, game_state);
    put<U>(image + 0x33ddb10, idler);
    put<U>(game_state + 0x310, country_table);
    put<int>(game_state + 0x31c, 9);
    put<U>(country_table + 8 * sizeof(U), ger);
    put<int>(game_state + 0x468, 60793795);
    put<int>(game_state + 0x520, 8);
    put<U>(idler, image + 0x29e58d8);
    put<unsigned char>(idler + 0x6c1, 1);
    put<U>(ger, image + 0x2864730);
    put<int>(ger + 8, 8);
    put<U>(ger + 0x290, unit_array);
    put<int>(ger + 0x298, static_cast<int>(units.size()));
    put<int>(ger + 0x29c, static_cast<int>(units.size()));
    put<U>(theatre, image + 0x29f22b8);
    put<std::uint64_t>(theatre + 8, (std::uint64_t{1} << 32) | 67);
    resolved[get<std::uint64_t>(theatre + 8)] = theatre;

    for (std::size_t i = 0; i < units.size(); ++i) {
        const U unit = units[i];
        const auto handle = i == 3 ? (std::uint64_t{4} << 32) | 0x1269
                                   : (static_cast<std::uint64_t>(i + 1) << 32) | 51;
        put<U>(unit, image + 0x29d6d98);
        put<std::uint64_t>(unit + 0x18, handle);
        put<U>(unit + 0x2a0, theatre);
        put<U>(unit_array + i * sizeof(U), unit);
        resolved[handle] = unit + 0x10;
    }
    make_group((std::uint64_t{11} << 32) | 53, {units[0], units[1]});
    make_group((std::uint64_t{12} << 32) | 53, {units[2]});
    put<U>(units[3] + 0xc0, 0);
}

void require(bool condition, const char* message) {
    if (!condition) { std::cerr << "FAILED: " << message << '\n'; std::abort(); }
}

std::string run(const char* payload) {
    const char* result = callback(image, payload);
    require(result != nullptr, "sidecar returned a response");
    return result;
}

}  // namespace

int main() {
    setup();
    const auto status = run("status");
    require(status.find("\"ready\":true") != std::string::npos &&
            status.find("\"abi_ready\":true") != std::string::npos &&
            status.find("\"live_validated\":true") != std::string::npos &&
            status.find("\"experimental\":false") != std::string::npos &&
            status.find("\"delete_effect_unverified_for_nonempty_groups\":true") != std::string::npos,
            "formal existing-army membership metadata uses completed live evidence");

    const auto listed = run("list GER");
    require(listed.find("\"army_handle\":\"0xb00000035\"") != std::string::npos &&
            listed.find("\"army_handle\":\"0xc00000035\"") != std::string::npos &&
            listed.find("\"unit_handle\":\"0x400001269\"") != std::string::npos,
            "shared native reader returns complete current groups and dynamic typed unit handle");

    const char* move_build_wire = "build_reassign_members 60793795 GER 4 2 0xc00000035 1 0x300000033 1 1 0x100000033 0xb00000035";
    const auto build = run(move_build_wire);
    require(build.find("\"constructed_verified\":true") != std::string::npos &&
            build.find("\"can_execute\":true") != std::string::npos &&
            build.find("\"posted\":false") != std::string::npos &&
            get<U>(units[0] + 0xc0) == resolved.at((std::uint64_t{11} << 32) | 53),
            "build-only reassign validates target, theatre, unit handles and expected current parent without mutation");

    const int posts_before_stale = post_calls;
    const auto stale = run("post_reassign_members 60793795 GER 4 2 0xc00000035 1 0x300000033 1 1 0x100000033 0xdead000035");
    require(stale.find("current parent changed") != std::string::npos && post_calls == posts_before_stale,
            "stale expected-parent guard rejects before construction and Post");

    can_execute_result = false;
    const int posts_before_can = post_calls;
    const auto denied = run("post_reassign_members 60793795 GER 4 2 0xc00000035 1 0x300000033 1 1 0x100000033 0xb00000035");
    require(denied.find("\"can_execute\":false") != std::string::npos && post_calls == posts_before_can,
            "native Can rejection never Posts");
    can_execute_result = true;
    post_mutates = false;
    const auto accepted_no_effect = run("post_reassign_members 60793795 GER 4 2 0xc00000035 1 0x300000033 1 1 0x100000033 0xb00000035");
    require(accepted_no_effect.find("\"queue_accepted\":true") != std::string::npos &&
            accepted_no_effect.find("\"effect_verified\":false") != std::string::npos,
            "accepted queue with unchanged complete membership is not a verified effect");
    post_mutates = true;

    const auto moved = run("post_reassign_members 60793795 GER 4 2 0xc00000035 1 0x300000033 1 1 0x100000033 0xb00000035");
    require(moved.find("\"queue_accepted\":true") != std::string::npos &&
            moved.find("\"effect_verified\":true") != std::string::npos &&
            get<U>(units[0] + 0xc0) == resolved.at((std::uint64_t{12} << 32) | 53) &&
            group_members.at(resolved.at((std::uint64_t{11} << 32) | 53)).size() == 1,
            "normal COrderAssign target-group wire is separated from full old/new member readback");

    const auto no_op = run("build_reassign_members 60793795 GER 4 2 0xc00000035 2 0x100000033 0x300000033 1 3 0x300000033 0xc00000035");
    require(no_op.find("already belongs to the target") != std::string::npos,
            "no-op target membership is rejected before native command construction");

    const int before_roster = post_calls;
    roster_only = true;
    const auto status_only = run("status");
    const auto list_only = run("list GER");
    require(status_only.find("\"reassign_existing_army_members\":false") != std::string::npos
            && list_only.find("\"native_handles\":true") != std::string::npos
            && list_only.find("\"normal_command_queue\":false") != std::string::npos,
            ".5 roster remains readable but does not advertise writes");
    require(run("post_reassign_members 60793795 GER 4 2 0xc00000035 2 0x100000033 0x300000033 1 4 0x400001269 0x0")
                .find("only the own army roster") != std::string::npos
            && post_calls == before_roster, ".5 dependency cannot Post army reassignment");
    roster_only = false;

    const int before_delete = post_calls;
    const auto blocked_delete = run("post_delete_army 60793795 GER 4 2 0xc00000035 2 0x100000033 0x300000033");
    require(blocked_delete.find("delete lifecycle remains unvalidated") != std::string::npos && post_calls == before_delete,
            "v7 does not expose an unvalidated delete path");
    const auto dynamic = run("post_reassign_members 60793795 GER 4 2 0xc00000035 2 0x100000033 0x300000033 1 4 0x400001269 0x0");
    require(dynamic.find("\"effect_verified\":true") != std::string::npos && group_members.size() == 2,
            "unassigned dynamic typed division joins existing army without creating a new group");

    std::cout << "{\"included_sidecar\":true,\"fake_memory_host\":true,\"reassign_wire_and_parent_guard\":true,\"full_old_new_group_readback\":true,\"delete_disabled\":true,\"dynamic_handle_type_4713\":true,\"live_validated\":false}\n";
    for (const auto pointer : allocated) std::free(reinterpret_cast<void*>(pointer));
    return 0;
}
