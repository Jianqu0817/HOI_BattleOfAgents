#include "logistics_construction_sidecar.cpp"
#include "construction_add_engine_pe.hpp"

#include <cassert>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <unordered_map>
#include <vector>

namespace {
using U = std::uintptr_t;
struct NativeString { char text[16]; std::uint64_t size, capacity; };

U game_state{}, idler{}, country_table{}, ita{}, ger{}, ita_manager{}, ger_manager{};
U database{}, database_entries{}, state_array{}, province_array{}, state2{}, state3{}, province2{};
U sentinel{}, civilian_factory{}, arms_factory{};
U queue_data{}, queue_token{};
std::unordered_map<std::uint64_t, U> resolved_lines;
std::vector<U> posted_commands;
bool can_execute_result = true;
bool post_accept = true;
bool mutate_during_can{};
int allocations{}, can_execute_calls{};
int get_queue_calls{}, post_calls{}, destroyed_commands{};


template<class T> void put(U address, T value) {
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
}

template<class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}

U allocate(std::size_t size) {
    auto* value = std::calloc(1, size);
    assert(value);
    return reinterpret_cast<U>(value);
}

void* fake_parse_tag(void* destination, const NativeString* input) {
    assert(input && input->size == 3);
    int index{};
    if (std::memcmp(input->text, "ITA", 3) == 0) index = 8;
    else if (std::memcmp(input->text, "GER", 3) == 0) index = 7;
    else return nullptr;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}

void* fake_resolve_line(const std::uint64_t* handle) {
    assert(handle);
    const auto found = resolved_lines.find(*handle);
    return found == resolved_lines.end() ? nullptr : reinterpret_cast<void*>(found->second);
}

void* fake_context_province(void*) { return reinterpret_cast<void*>(province2); }
void* fake_context_state(void* context) {
    return reinterpret_cast<void*>(get<int>(reinterpret_cast<U>(context) + 0x6c) == 2 ? state2 : state3);
}
U new_building(int state, U building_template) {
    const U context = allocate(0x80);
    put(context + 0x6c, state);
    if (state == 2) put(context + 0x68, static_cast<unsigned char>(1));
    const U building = allocate(0x1f0);
    put(building, image + 0x2a065c8);
    put(building + 8, get<int>(building_template + 8));
    put(building + 0x1d8, context);
    put(building + 0x1e0, building_template);
    return building;
}

void* fake_allocate(std::size_t size) {
    assert(size == 0x50);
    ++allocations;
    return reinterpret_cast<void*>(allocate(size));
}

void fake_native_text(U address, std::string_view value) {
    assert(value.size() <= 15);
    std::memset(reinterpret_cast<void*>(address), 0, 32);
    std::memcpy(reinterpret_cast<void*>(address), value.data(), value.size());
    put(address + 16, static_cast<std::uint64_t>(value.size()));
    put(address + 24, std::uint64_t{15});
}

bool fake_can_execute(void* command, void*) {
    ++can_execute_calls;
    const U address = reinterpret_cast<U>(command);
    assert(get<U>(address) == image + 0x2a10b88);
    assert(get<int>(address + 0x28) == 8);
    assert(get<U>(address + 0x30) == image + 0x29ee730);
    assert(get<int>(address + 0x38) == 2);
    assert(get<int>(address + 0x40) == 0);
    assert(get<int>(address + 0x3c) == 20013);
    assert(get<int>(address + 0x48) == 1);
    assert(get<unsigned char>(address + 0x4c) == 1);
    if (mutate_during_can) {
        const U line = get<U>(queue_data + 3 * sizeof(U));
        put(line + 0x48, get<int>(line + 0x48) + 1);
        mutate_during_can = false;
    }
    return can_execute_result;
}

void* fake_destroy(void* command, unsigned int) {
    ++destroyed_commands;
    std::free(command);
    return nullptr;
}

void* fake_get_queue(void* object) {
    ++get_queue_calls;
    assert(reinterpret_cast<U>(object) == idler);
    return reinterpret_cast<void*>(&queue_token);
}

bool fake_post(void* queue, void* command, unsigned char flag) {
    ++post_calls;
    assert(queue == &queue_token && flag == 0);
    const U address = reinterpret_cast<U>(command);
    assert(get<U>(address) == image + 0x2a10b88);
    if (!post_accept) {
        fake_destroy(command, 1);  // Normal Post consumes the command on rejection too.
        return false;
    }

    const int count = get<int>(ita_manager + 0x7c);
    for (int i = 0; i < count; ++i) {
        const U current = get<U>(queue_data + static_cast<U>(i) * sizeof(U));
        if (get<U>(current) != image + 0x29f8268) continue;
        const U building = get<U>(current + 0x78);
        const U context = get<U>(building + 0x1d8);
        if (get<int>(context + 0x6c) == get<int>(address + 0x38) && get<int>(building + 8) == get<int>(address + 0x3c)) {
            put(current + 0x48, get<int>(current + 0x48) + get<int>(address + 0x48));
            posted_commands.push_back(address);
            return true;
        }
    }
    assert(count >= 0 && count < 16);
    const auto handle = std::uint64_t{0x9100000003b};
    const U line = allocate(0xb8);
    put(line, image + 0x29f8268);
    put(line + 8, handle);
    put(line + 0x20, ita_manager);
    put(line + 0x44, count);
    put(line + 0x48, get<int>(address + 0x48));
    put(line + 0x78, new_building(get<int>(address + 0x38), civilian_factory));
    put(queue_data + static_cast<U>(count) * sizeof(U), line);
    resolved_lines[handle] = line;
    put(ita_manager + 0x7c, count + 1);
    posted_commands.push_back(address);  // Accepted Post owns the command.
    return true;
}

template<class Function> void hook(U rva, Function function) {
    const U target = reinterpret_cast<U>(function);
    unsigned char bytes[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    std::memcpy(bytes + 2, &target, sizeof(target));
    std::memcpy(reinterpret_cast<void*>(image + rva), bytes, sizeof(bytes));
}

U new_line(U owner, std::uint64_t handle, U vtable, int priority, int amount = 0) {
    const U line = allocate(0xb8);
    put(line, vtable);
    put(line + 8, handle);
    put(line + 0x20, owner);
    put(line + 0x44, priority);
    if (vtable == image + 0x29f8268) put(line + 0x48, amount);
    resolved_lines[handle] = line;
    return line;
}

void setup() {
    image = reinterpret_cast<U>(VirtualAlloc(nullptr, 0x3700000, MEM_RESERVE | MEM_COMMIT,
                                             PAGE_EXECUTE_READWRITE));
    assert(image);
    hook(0x1168ae0, fake_parse_tag);
    install_construction_add_pe_fixture(image);
    hook(0x1203c40, fake_context_province);
    hook(0x1203d70, fake_context_state);
    hook(0x2284870, fake_resolve_line);
    hook(0x25a01dc, fake_allocate);
    hook(0x11ecdb0, fake_can_execute);
    hook(0xe22120, fake_destroy);
    hook(0xb8e400, fake_get_queue);
    hook(0x22c4250, fake_post);

    game_state = allocate(0x700);
    idler = allocate(0x700);
    country_table = allocate(12 * sizeof(U));
    ita = allocate(0x1100);
    ger = allocate(0x1100);
    ita_manager = allocate(0x300);
    ger_manager = allocate(0x300);
    state2 = allocate(0x300);
    state3 = allocate(0x300);
    put(state3 + 0x58, 3);
    database = allocate(0x100);
    database_entries = allocate(3 * sizeof(U));
    state_array = allocate(8 * 3);
    province_array = allocate(8 * 3);
    sentinel = allocate(0x300);
    civilian_factory = allocate(0x300);
    arms_factory = allocate(0x300);
    province2 = allocate(0x240);
    queue_data = allocate(16 * sizeof(U));

    put(image + 0x33dd6b0, game_state);
    put(image + 0x33ddb10, idler);
    put(game_state + 0x310, country_table);
    put(game_state + 0x31c, 12);
    put(country_table + 7 * sizeof(U), ger);
    put(country_table + 8 * sizeof(U), ita);
    put(game_state + 0x468, 60793789);
    put(game_state + 0x520, 8);
    put(idler, image + 0x29e58d8);
    put(idler + 0x6c1, static_cast<unsigned char>(1));

    put(ita, image + 0x2864730);
    put(ita + 8, 8);
    put(ita + 0xf68, ita_manager);
    put(ita + 0x460, state_array);
    put(ita + 0x468, 3);
    put(ita + 0x46c, 1);
    put(ita_manager + 0x2a8, ita);
    put(ita_manager + 0x70, queue_data);
    put(ita_manager + 0x78, 16);
    put(ita_manager + 0x7c, 3);
    put(queue_data, new_line(ita_manager, 0xdc60000003b, image + 0x29f8268, 0, 3));
    put(queue_data + sizeof(U), new_line(ita_manager, 0xde30000003b, image + 0x29f8c60, 1));
    put(queue_data + 2 * sizeof(U), new_line(ita_manager, 0xf1e0000003b, image + 0x2aa4860, 2));

    put(ger, image + 0x2864730);
    put(ger + 8, 7);
    put(ger + 0xf68, ger_manager);
    put(ger_manager + 0x2a8, ger);
    put(ger_manager + 0x78, 0);
    put(ger_manager + 0x7c, 0);

    put(state2, image + 0x29b4d58);
    put(state2 + 0x58, 2);
    put(state2 + 0xc8, 8);
    put(state2 + 0xcc, 8);
    put(state2 + 0x18, province_array);
    put(state2 + 0x20, 3);
    put(state2 + 0x24, 1);
    put(state_array, state2);
    put(province_array, province2);
    put(province2, image + 0x29ee358);
    put(province2 + 0xa4, 2);
    put(province2 + 0xc0, state2);

    put(image + 0x33dd268, database);
    put(database, image + 0x28618b8);
    put(database + 0x40, database_entries);
    put(database + 0x4c, 3);
    put(sentinel, image + 0x2861a70);
    put(sentinel + 8, 357);
    put(civilian_factory, image + 0x2861988);
    put(civilian_factory + 8, 20013);
    put(civilian_factory + 0x20, static_cast<unsigned char>(1));
    put(civilian_factory + 0x2bc, 0);
    fake_native_text(civilian_factory + 0x210, "民用工厂");
    fake_native_text(civilian_factory + 0x230, "民用工厂");
    put(arms_factory, image + 0x2861988);
    put(arms_factory + 8, 20002);
    put(arms_factory + 0x20, static_cast<unsigned char>(1));
    put(arms_factory + 0x2bc, 1); // Province-type fixture, not a claim about vanilla arms factories.
    fake_native_text(arms_factory + 0x210, "军用工厂");
    fake_native_text(arms_factory + 0x230, "军用工厂");
    put(database_entries, sentinel);
    put(database_entries + sizeof(U), civilian_factory);
    put(database_entries + 2 * sizeof(U), arms_factory);
    put(get<U>(queue_data) + 0x78, new_building(3, civilian_factory));
}

void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAILED: " << message << '\n';
        std::abort();
    }
}

std::string run(const char* request) {
    const char* result = callback(image, request);
    require(result != nullptr, "sidecar callback returned data");
    return result;
}
}  // namespace

int main() {
    setup();
    // Real province reference and real CAdd leaf constructor, simulated engine endpoints.
    put(civilian_factory + 0x2bc, 1);
    put(arms_factory + 0x2bc, 0);
    put(get<U>(queue_data) + 0x78, new_building(3, arms_factory));
    put(province2 + 0x188, 8);
    put(game_state + 0x2b0, province_array);
    put(game_state + 0x2bc, 3);
    put(province_array + 2 * sizeof(U), province2);
    auto r = run("construction_enqueue_province_build ITA 60793789 3 0 2 20013 1");
    require(r.find("\"ok\":true") != std::string::npos && post_calls == 0 && destroyed_commands == 1, "construct only real province reference and ctor");
    r = run("construction_enqueue_province_post ITA 60793789 3 0 2 20013 1");
    require(r.find("\"queue_accepted\":true") != std::string::npos && post_calls == 1, "normal Post");
    r = run("line_targets ITA");
    require(r.find("\"location_kind\":\"province\"") != std::string::npos, "independent getter province target");
    const int before = post_calls;
    r = run("construction_enqueue_province_post ITA 60793789 4 0 2 20013 1");
    require(r.find("target construction amount changed") != std::string::npos && post_calls == before, "stale aggregate rejected");
    r = run("construction_enqueue_province_post ITA 60793789 4 1 2 20013 1");
    require(r.find("\"queue_accepted\":true") != std::string::npos && post_calls == 2, "same-count merge");
    put(province2 + 0x188, 7);
    r = run("construction_enqueue_province_build ITA 60793789 4 2 2 20013 1");
    require(r.find("owned and controlled") != std::string::npos && post_calls == 2, "foreign province controller rejected");
    put(province2 + 0x188, 8);
    can_execute_result = false;
    r = run("construction_enqueue_province_post ITA 60793789 4 2 2 20013 1");
    require(r.find("\"can_execute\":false") != std::string::npos && post_calls == 2, "normal Can rejection");
    std::cout << "logistics province engine host passed\n";
}
