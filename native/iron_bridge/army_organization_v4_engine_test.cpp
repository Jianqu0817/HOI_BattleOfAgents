// The production adapter and wire path run against a private in-process memory
// image. Engine entry points are deterministic host fakes; no game is launched,
// attached to, or modified by this test.
#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_organization_exp_v4_sidecar.cpp"

#include <cassert>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <unordered_map>

namespace {
using U = std::uintptr_t;

struct NativeString { char text[16]; std::uint64_t size, capacity; };
struct PdxArray { void** data; int capacity; int count; void* allocator; };

U game_state{}, idler{}, country_table{}, ger{}, ita{}, ger_units_data{};
U theatre{}, army_one{}, army_two{}, army_three{};
U queue_token{}, vector_allocator{};
std::unordered_map<std::uint64_t, U> resolved;
std::unordered_map<U, U> army_by_id;
std::vector<U> allocated;
std::vector<U> posted;
int allocations{}, constructor_calls{}, can_execute_calls{}, destructor_calls{}, post_calls{};
bool can_execute_result = true;
bool post_accept = true;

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

void* __fastcall fake_parse_tag(void* destination, const NativeString* input) {
    assert(input && input->size == 3);
    int index{};
    if (std::memcmp(input->text, "GER", 3) == 0) index = 8;
    else if (std::memcmp(input->text, "ITA", 3) == 0) index = 7;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}
void* fake_country_of(const void* tag) {
    int index{};
    std::memcpy(&index, tag, sizeof(index));
    return index == 8 ? reinterpret_cast<void*>(ger) : index == 7 ? reinterpret_cast<void*>(ita) : nullptr;
}
void* fake_resolve(const std::uint64_t* handle) {
    if (!handle) return nullptr;
    const auto found = resolved.find(*handle);
    return found == resolved.end() ? nullptr : reinterpret_cast<void*>(found->second);
}
void* fake_theatre_of(void* army) { return reinterpret_cast<void*>(get<U>(reinterpret_cast<U>(army) + 0x2a0)); }
void* __fastcall fake_allocate(std::size_t size) {
    ++allocations;
    return reinterpret_cast<void*>(alloc(size));
}
void* __fastcall fake_create_army_ctor(void* command, const PdxArray* divisions, void* target_theatre, void* parent_army_group) {
    ++constructor_calls;
    const U cmd = reinterpret_cast<U>(command);
    assert(divisions && divisions->data && divisions->count > 0);
    assert(reinterpret_cast<U>(target_theatre) == theatre && parent_army_group == nullptr);
    put<U>(cmd, image + 0x2a84560);
    put<unsigned char>(cmd + 0x28, 0);
    put<U>(cmd + 0x40, vector_allocator);
    put<U>(cmd + 0x48, get<std::uint64_t>(theatre + 8));
    put<std::uint64_t>(cmd + 0x50, 0);
    put<std::uint64_t>(cmd + 0x58, 0);
    const U handles = alloc(static_cast<std::size_t>(divisions->count) * sizeof(std::uint64_t));
    for (int i = 0; i < divisions->count; ++i) {
        const U unit = reinterpret_cast<U>(divisions->data[i]);
        const auto handle = get<std::uint64_t>(unit + 0x18);
        put(handles + static_cast<U>(i) * sizeof(handle), handle);
    }
    put<U>(cmd + 0x30, handles);
    put<int>(cmd + 0x38, divisions->count);
    put<int>(cmd + 0x3c, divisions->count);
    return command;
}
bool fake_can_execute(void* command, void* reason_arg) {
    ++can_execute_calls;
    const U cmd = reinterpret_cast<U>(command);
    assert(get<U>(cmd) == image + 0x2a84560);
    assert(get<std::uint64_t>(cmd + 0x48) == get<std::uint64_t>(theatre + 8));
    assert(get<std::uint64_t>(cmd + 0x50) == 0 && get<std::uint64_t>(cmd + 0x58) == 0);
    const int count = get<int>(cmd + 0x3c);
    assert(count > 0 && count == get<int>(cmd + 0x38));
    const U data = get<U>(cmd + 0x30);
    assert(data);
    for (int i = 0; i < count; ++i) {
        const auto handle = get<std::uint64_t>(data + static_cast<U>(i) * sizeof(std::uint64_t));
        const auto found = resolved.find(handle);
        assert(found != resolved.end());
        assert(get<U>(found->second - 0x10 + 0xc0) == 0);
    }
    if (!can_execute_result && reason_arg) {
        auto* reason = static_cast<NativeString*>(reason_arg);
        std::memcpy(reason->text, "rejected", 8);
        reason->size = 8;
        reason->capacity = 15;
    }
    return can_execute_result;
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
U make_group(std::uint64_t handle, const std::vector<U>& members) {
    const U group = alloc(0x2c0);
    put<U>(group, image + 0x29cedc0);
    put<std::uint64_t>(group + 8, handle);
    put<U>(group + 0x40, theatre);
    put<unsigned char>(group + 0x39, 0);
    const U data = alloc(members.size() * sizeof(U));
    for (std::size_t i = 0; i < members.size(); ++i) {
        put<U>(data + i * sizeof(U), members[i] + 0xb8);
        put<U>(members[i] + 0xb8, image + 0x29d6fe8);
    }
    put<U>(group + 0x50, data);
    put<int>(group + 0x58, static_cast<int>(members.size()));
    put<int>(group + 0x5c, static_cast<int>(members.size()));
    put<U>(group + 0x60, vector_allocator);
    for (auto member : members) put<U>(member + 0xc0, group);
    resolved[handle] = group;
    return group;
}
bool __fastcall fake_post(void* queue, void* command, unsigned char flag) {
    ++post_calls;
    assert(queue == &queue_token && flag == 0);
    const U cmd = reinterpret_cast<U>(command);
    assert(get<U>(cmd) == image + 0x2a84560);
    if (!post_accept) {
        posted.push_back(cmd);  // Post owns the command even when it rejects it.
        return false;
    }
    const U data = get<U>(cmd + 0x30);
    const int count = get<int>(cmd + 0x3c);
    std::vector<U> members;
    for (int i = 0; i < count; ++i) {
        const auto handle = get<std::uint64_t>(data + static_cast<U>(i) * sizeof(std::uint64_t));
        members.push_back(army_by_id.at(static_cast<U>(handle >> 32)));
    }
    const auto new_handle = (std::uint64_t{1000} << 32) | 53;
    make_group(new_handle, members);
    posted.push_back(cmd);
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
    hook(0x18c8f70, fake_create_army_ctor);
    hook(0x18df050, fake_can_execute);
    hook(0x18cc730, fake_destroy);
    hook(0xb8e400, fake_get_queue);
    hook(0x22c4250, fake_post);

    game_state = alloc(0x700);
    idler = alloc(0x700);
    country_table = alloc(9 * sizeof(U));
    ger = alloc(0x1100);
    ita = alloc(0x1100);
    theatre = alloc(0x100);
    army_one = alloc(0x300);
    army_two = alloc(0x300);
    army_three = alloc(0x300);
    vector_allocator = alloc(0x40);
    const U unit_array = alloc(3 * sizeof(U));

    put<U>(image + 0x33dd6b0, game_state);
    put<U>(image + 0x33ddb10, idler);
    put<U>(game_state + 0x310, country_table);
    put<int>(game_state + 0x31c, 9);
    put<U>(country_table + 7 * sizeof(U), ita);
    put<U>(country_table + 8 * sizeof(U), ger);
    put<int>(game_state + 0x468, 60793795);
    put<int>(game_state + 0x520, 8);
    put<U>(idler, image + 0x29e58d8);
    put<unsigned char>(idler + 0x6c1, 1);

    put<U>(ger, image + 0x2864730);
    put<int>(ger + 8, 8);
    put<U>(ger + 0x290, unit_array);
    put<int>(ger + 0x298, 3);
    put<int>(ger + 0x29c, 3);
    put<U>(ita, image + 0x2864730);
    put<int>(ita + 8, 7);

    put<U>(theatre, image + 0x29f22b8);
    put<std::uint64_t>(theatre + 8, (std::uint64_t{1} << 32) | 67);
    put<int>(theatre + 0x8c, 0);
    resolved[get<std::uint64_t>(theatre + 8)] = theatre;

    const std::array<U, 3> units{army_one, army_two, army_three};
    for (std::size_t i = 0; i < units.size(); ++i) {
        const U unit = units[i];
        const auto handle = i == 2 ? (std::uint64_t{3939} << 32) | 0x1269 : (static_cast<std::uint64_t>(i + 1) << 32) | 51;
        put<U>(unit, image + 0x29d6d98);
        put<std::uint64_t>(unit + 0x18, handle);
        put<U>(unit + 0x2a0, theatre);
        put<U>(unit_array + i * sizeof(U), unit);
        resolved[handle] = unit + 0x10;
        army_by_id[static_cast<U>(handle >> 32)] = unit;
    }
    make_group((std::uint64_t{11} << 32) | 53, {army_one, army_two});
    put<U>(army_three + 0xc0, 0);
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
    require(status.find("\"operation\":\"native_army_organization_v4\"") != std::string::npos &&
            status.find("\"ready\":true") != std::string::npos &&
            status.find("\"abi_ready\":true") != std::string::npos &&
            status.find("\"abi_confirmed\":true") != std::string::npos &&
            status.find("\"live_validated\":true") != std::string::npos &&
            status.find("\"normal_command_queue\":true") != std::string::npos &&
            status.find("\"create_army_from_unassigned_divisions\":true") != std::string::npos &&
            status.find("\"empty_army_discovery\":false") != std::string::npos,
            "formal v4 preserves the live-validated create-only metadata");

    const auto listed = run("list GER");
    require(listed.find("\"country_index\":8") != std::string::npos &&
            listed.find("\"army_handle\":\"0xb00000035\"") != std::string::npos &&
            listed.find("\"member_count\":2") != std::string::npos &&
            listed.find("\"theatre_handle\":\"0x100000043\"") != std::string::npos,
            "actual sidecar reads own native division, group and theatre handles plus full group member array");

    const auto build = run("build_create_army 60793795 GER 0x100000043 3 1 1 3939 0xf6300001269");
    require(build.find("\"constructed_verified\":true") != std::string::npos &&
            build.find("\"can_execute\":true") != std::string::npos &&
            build.find("\"posted\":false") != std::string::npos &&
            get<U>(army_three + 0xc0) == 0 && allocations == 1 && destructor_calls == 1,
            "build-only uses the included sidecar and leaves membership unchanged");

    can_execute_result = false;
    const auto rejected = run("post_create_army 60793795 GER 0x100000043 3 1 1 3939 0xf6300001269");
    can_execute_result = true;
    require(rejected.find("\"can_execute\":false") != std::string::npos &&
            rejected.find("\"posted\":false") != std::string::npos && destructor_calls == 2,
            "CanExecute rejection destroys the command without Post");

    const auto accepted = run("post_create_army 60793795 GER 0x100000043 3 1 1 3939 0xf6300001269");
    require(accepted.find("\"queue_accepted\":true") != std::string::npos &&
            accepted.find("\"effect_verified\":true") != std::string::npos &&
            accepted.find("\"created_army_handle\":\"0x3e800000035\"") != std::string::npos &&
            get<U>(army_three + 0xc0) != 0 && post_calls == 1,
            "normal Post is followed by full own-member readback and identifies the new army");

    const auto allocations_before_stale = allocations;
    require(run("build_create_army 60793795 GER 0x100000043 3 1 1 3939 0xf6300001269").find("inventory changed") != std::string::npos &&
            allocations == allocations_before_stale,
            "stale army inventory is rejected before construction");

    const auto posted_before_assigned = post_calls;
    require(run("post_create_army 60793795 GER 0x100000043 3 2 1 3939 0xf6300001269").find("unassigned divisions only") != std::string::npos &&
            post_calls == posted_before_assigned,
            "already assigned division cannot be silently treated as a new-army member");

    std::cout << "{\"included_sidecar\":true,\"fake_memory_host\":true,\"units\":3,\"initial_armies\":1,\"created_army_effect_readback\":true,\"dynamic_handle_low_type\":4713,\"metadata_ready\":true}\n";
    for (const auto pointer : allocated) std::free(reinterpret_cast<void*>(pointer));
    return 0;
}
