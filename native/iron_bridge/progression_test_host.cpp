// Stateful synthetic engine host for the real progression sidecar and core.
// The image, objects, command constructors, CanExecute, and normal Post are all fake.
#include "progression_sidecar.cpp"

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace {
using U = std::uintptr_t;

U game_state{}, idler{}, country_table{}, country{}, country_palette{}, foreign_palette{};
U progress{}, political_manager{}, continuous_database{}, focus_entries{}, queue_marker{};
U regular_focus{}, own_focus{}, foreign_focus{};
std::vector<U> focus_objects;
std::vector<void*> allocations;
std::unordered_map<U, bool> trigger_results;
int country_index = 12;
std::int64_t political_power_raw = 60793790;
bool engine_can_execute = true;
bool accept_post = true;
bool snapshot_available = true;
bool mutate_pp_between_reads{};
int command_parse_calls{};
int allocations_count{}, destructions{}, set_constructors{}, drop_constructors{};
int set_can_calls{}, drop_can_calls{}, lookup_calls{}, posts{};
int trigger_evaluations{}, scope_constructions{}, scope_destructions{};
std::string last_posted_action = "none";

template<class T> void put(U address, T value) {
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
}

template<class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}

void* allocate(std::size_t size) {
    auto* value = std::calloc(1, size);
    assert(value);
    allocations.push_back(value);
    return value;
}

void release(void* value) {
    auto found = std::find(allocations.begin(), allocations.end(), value);
    if (found == allocations.end()) return;
    std::free(value);
    allocations.erase(found);
}

void put_string(U address, const std::string& value) {
    assert(value.size() <= 200);
    std::memset(reinterpret_cast<void*>(address), 0, 32);
    if (value.size() <= 15) {
        if (!value.empty()) std::memcpy(reinterpret_cast<void*>(address), value.data(), value.size());
        put(address + 16, static_cast<std::uint64_t>(value.size()));
        put(address + 24, std::uint64_t{15});
        return;
    }
    auto* data = static_cast<char*>(allocate(value.size() + 1));
    std::memcpy(data, value.data(), value.size());
    data[value.size()] = '\0';
    put(address, reinterpret_cast<U>(data));
    put(address + 16, static_cast<std::uint64_t>(value.size()));
    put(address + 24, static_cast<std::uint64_t>(value.size()));
}

std::string get_string(U address) {
    std::uint64_t size{}, capacity{};
    std::memcpy(&size, reinterpret_cast<const void*>(address + 16), sizeof(size));
    std::memcpy(&capacity, reinterpret_cast<const void*>(address + 24), sizeof(capacity));
    assert(size <= 200 && capacity >= size);
    std::string value(static_cast<std::size_t>(size), '\0');
    if (!size) return value;
    if (capacity <= 15) {
        std::memcpy(value.data(), reinterpret_cast<const void*>(address), value.size());
    } else {
        const U data = get<U>(address);
        std::memcpy(value.data(), reinterpret_cast<const void*>(data), value.size());
    }
    return value;
}

void* make_continuous_focus(U palette, const std::string& id, const std::string& name,
                            std::int64_t daily_cost_raw, bool available, bool enabled) {
    const U value = reinterpret_cast<U>(allocate(0x368));
    put(value, image + 0x2863c58);
    put(value + 8, palette);
    put_string(value + 0x18, id);
    put_string(value + 0x38, name);
    put(value + 0xd8, image + 0x27964c8);
    put(value + 0x130, image + 0x27964c8);
    put(value + 0x358, daily_cost_raw);
    trigger_results[value + 0xd8] = available;
    trigger_results[value + 0x130] = enabled;
    focus_objects.push_back(value);
    return reinterpret_cast<void*>(value);
}

struct NativeTag { char text[16]; std::uint64_t size, capacity; };

void* __fastcall fake_parse_country(void* destination, const NativeTag* input) {
    if (!snapshot_available || !input || input->size != 3 ||
        std::memcmp(input->text, "ITA", 3) != 0) return nullptr;
    ++command_parse_calls;
    if (mutate_pp_between_reads && command_parse_calls == 2) {
        put(political_manager + 0xe0, get<std::int64_t>(political_manager + 0xe0) + 1);
        mutate_pp_between_reads = false;
    }
    std::memcpy(destination, &country_index, sizeof(country_index));
    return destination;
}

void* __fastcall fake_lookup(void* database, const char* id) {
    ++lookup_calls;
    assert(reinterpret_cast<U>(database) == continuous_database);
    if (!id) return nullptr;
    for (const U focus : focus_objects) {
        if (get_string(focus + 0x18) == id) return reinterpret_cast<void*>(focus);
    }
    return nullptr;
}

bool __fastcall fake_evaluate_trigger(void* trigger, void* scope) {
    ++trigger_evaluations;
    const U scope_address = reinterpret_cast<U>(scope);
    assert(scope && get<U>(scope_address) == image + 0x2852168);
    assert(get<int>(scope_address + 8) == country_index);
    const auto found = trigger_results.find(reinterpret_cast<U>(trigger));
    assert(found != trigger_results.end());
    return found->second;
}

void __fastcall fake_scope_constructor(void* scope, int) {
    const U address = reinterpret_cast<U>(scope);
    put(address, image + 0x2852168);
    put(address + 8, 0);
    ++scope_constructions;
}

void __fastcall fake_scope_country(void* scope, const int* index, unsigned char copy) {
    assert(index && copy == 1);
    put(reinterpret_cast<U>(scope) + 8, *index);
}

void __fastcall fake_scope_destroy(void*) { ++scope_destructions; }

void* __fastcall fake_allocate(std::size_t size) {
    assert(size == 0x38 || size == 0x30);
    ++allocations_count;
    return allocate(size);
}

void* __fastcall fake_set_constructor(void* command, const void* tag, void* target) {
    const U address = reinterpret_cast<U>(command);
    int index{};
    std::memcpy(&index, tag, sizeof(index));
    put(address, image + 0x2a12b08);
    put(address + 0x28, index);
    put(address + 0x30, reinterpret_cast<U>(target));
    ++set_constructors;
    return command;
}

void* __fastcall fake_drop_constructor(void* command, const void* tag) {
    const U address = reinterpret_cast<U>(command);
    int index{};
    std::memcpy(&index, tag, sizeof(index));
    put(address, image + 0x2a12bc8);
    put(address + 0x28, index);
    ++drop_constructors;
    return command;
}

bool __fastcall fake_set_can_execute(void* command, void*) {
    ++set_can_calls;
    const U address = reinterpret_cast<U>(command);
    const U target = get<U>(address + 0x30);
    const U current_palette = get<U>(country + 0x1378);
    const auto available = trigger_results.find(target + 0xd8);
    const auto enabled = trigger_results.find(target + 0x130);
    return engine_can_execute && target && get<int>(address + 0x28) == country_index &&
           get<U>(target + 8) == current_palette && available != trigger_results.end() &&
           enabled != trigger_results.end() && available->second && enabled->second;
}

bool __fastcall fake_drop_can_execute(void* command) {
    ++drop_can_calls;
    const U address = reinterpret_cast<U>(command);
    return engine_can_execute && get<int>(address + 0x28) == country_index &&
           get<U>(progress + 0x18) != 0;
}

void* __fastcall fake_destroy(void* command, unsigned) {
    ++destructions;
    release(command);
    return nullptr;
}

void* __fastcall fake_queue(void* owner) {
    assert(reinterpret_cast<U>(owner) == idler);
    return reinterpret_cast<void*>(queue_marker);
}

bool __fastcall fake_post(void* queue, void* command, unsigned char) {
    ++posts;
    assert(reinterpret_cast<U>(queue) == queue_marker);
    const U address = reinterpret_cast<U>(command);
    const U vtable = get<U>(address);
    const int index = get<int>(address + 0x28);
    assert(index == country_index);
    if (!accept_post) {
        last_posted_action = "rejected";
        ++destructions;
        release(command); // The normal Post boundary owns the command even on refusal.
        return false;
    }
    if (vtable == image + 0x2a12b08) {
        const U target = get<U>(address + 0x30);
        put(progress + 0x18, target);
        put(progress + 0x10, U{}); // The real set command also clears regular focus.
        last_posted_action = "set";
    } else if (vtable == image + 0x2a12bc8) {
        put(progress + 0x18, U{});
        last_posted_action = "drop";
    } else {
        assert(false && "unexpected command vtable");
    }
    ++destructions;
    release(command);
    return true;
}

template<class Function> void hook(U rva, Function function) {
    const U target = reinterpret_cast<U>(function);
    unsigned char bytes[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    std::memcpy(bytes + 2, &target, sizeof(target));
    std::memcpy(reinterpret_cast<void*>(image + rva), bytes, sizeof(bytes));
}

void setup() {
    image = reinterpret_cast<U>(VirtualAlloc(nullptr, 0x3400000, MEM_RESERVE | MEM_COMMIT,
                                             PAGE_EXECUTE_READWRITE));
    assert(image);
    hook(0x1168ae0, fake_parse_country);
    hook(0x709c00, fake_lookup);
    hook(0x25a01dc, fake_allocate);
    hook(0x11d09c0, fake_set_constructor);
    hook(0x11ce6c0, fake_drop_constructor);
    hook(0x11f26e0, fake_set_can_execute);
    hook(0x11efff0, fake_drop_can_execute);
    hook(0xe220f0, fake_destroy);
    hook(0x244930, fake_destroy);
    hook(0xb8e400, fake_queue);
    hook(0x22c4250, fake_post);
    hook(0x594370, fake_evaluate_trigger);
    hook(0x57bee0, fake_scope_constructor);
    hook(0x581970, fake_scope_country);
    hook(0x57c5f0, fake_scope_destroy);
    put(image + 0x27964c8 + 0x18, image + 0x594370);

    game_state = reinterpret_cast<U>(allocate(0x600));
    idler = reinterpret_cast<U>(allocate(0x700));
    country_table = reinterpret_cast<U>(allocate(13 * sizeof(U)));
    country = reinterpret_cast<U>(allocate(0x1400));
    country_palette = reinterpret_cast<U>(allocate(0x20));
    foreign_palette = reinterpret_cast<U>(allocate(0x20));
    progress = reinterpret_cast<U>(allocate(0x40));
    political_manager = reinterpret_cast<U>(allocate(0x120));
    continuous_database = reinterpret_cast<U>(allocate(0x40));
    focus_entries = reinterpret_cast<U>(allocate(4 * sizeof(U)));
    queue_marker = reinterpret_cast<U>(allocate(8));
    regular_focus = reinterpret_cast<U>(allocate(0x40));
    own_focus = reinterpret_cast<U>(make_continuous_focus(country_palette,
        "continuous_air_production", "Synthetic Air Production", 100000, true, true));
    const U second_focus = reinterpret_cast<U>(make_continuous_focus(country_palette,
        "continuous_tech_share", "Synthetic Technology Sharing", 250000, false, true));
    foreign_focus = reinterpret_cast<U>(make_continuous_focus(foreign_palette,
        "foreign_continuous_focus", "Synthetic Foreign Palette", 150000, true, true));
    const U disabled_focus = reinterpret_cast<U>(make_continuous_focus(country_palette,
        "continuous_disabled", "Synthetic Disabled", 50000, true, false));

    put(game_state + 0x310, country_table);
    put(game_state + 0x31c, 13);
    put(game_state + 0x468, 60793790);
    put(game_state + 0x520, country_index);
    put(country_table + static_cast<U>(country_index) * sizeof(U), country);
    put(image + 0x33dd6b0, game_state);
    put(image + 0x33ddb10, idler);
    put(idler, image + 0x29e58d8);
    put(idler + 0x6c1, static_cast<unsigned char>(1));

    put(country, image + 0x2864730);
    put(country + 8, country_index);
    put(country + 0xf90, political_manager);
    put(country + 0x1378, country_palette);
    put(country_palette, image + 0x2863c08);
    put(foreign_palette, image + 0x2863c08);
    put(country + 0x1380, progress);
    put(progress, image + 0x27b7ad8);
    put(progress + 8, country);
    put(progress + 0x10, regular_focus);
    put(progress + 0x18, U{});
    put(regular_focus, image + 0x27b7990);
    put_string(regular_focus + 0x18, "ITA_regular_focus");

    put(political_manager + 0xc8, country);
    put(political_manager + 0xe0, political_power_raw);
    put(image + 0x33dd2a0, continuous_database);
    put(continuous_database, image + 0x2863cd8);
    put(continuous_database + 0x30, focus_entries);
    put(continuous_database + 0x3c, 4);
    put(focus_entries, own_focus);
    put(focus_entries + sizeof(U), second_focus);
    put(focus_entries + 2 * sizeof(U), foreign_focus);
    put(focus_entries + 3 * sizeof(U), disabled_focus);
}

void teardown() {
    while (!allocations.empty()) release(allocations.back());
    if (image) VirtualFree(reinterpret_cast<void*>(image), 0, MEM_RELEASE);
}

void host_counts() {
    const U current_regular = get<U>(progress + 0x10);
    const U current_continuous = get<U>(progress + 0x18);
    std::cout << "{\"parses\":" << command_parse_calls << ",\"lookups\":" << lookup_calls
              << ",\"allocations\":" << allocations_count << ",\"destructions\":" << destructions
              << ",\"set_constructors\":" << set_constructors << ",\"drop_constructors\":" << drop_constructors
              << ",\"set_can_calls\":" << set_can_calls << ",\"drop_can_calls\":" << drop_can_calls
              << ",\"trigger_evaluations\":" << trigger_evaluations
              << ",\"scope_constructions\":" << scope_constructions
              << ",\"scope_destructions\":" << scope_destructions
              << ",\"posts\":" << posts << ",\"last_posted_action\":\"" << last_posted_action
              << "\",\"current_regular_focus_id\":\""
              << (current_regular ? get_string(current_regular + 0x18) : "-")
              << "\",\"current_continuous_focus_id\":\""
              << (current_continuous ? get_string(current_continuous + 0x18) : "-")
              << "\",\"date_raw\":" << get<int>(game_state + 0x468)
              << ",\"political_power_raw\":" << get<std::int64_t>(political_manager + 0xe0) << "}" << std::endl;
}

}  // namespace

int main() {
    setup();
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line == "host_unpause") { put(idler + 0x6c1, static_cast<unsigned char>(0)); continue; }
        if (line == "host_pause") { put(idler + 0x6c1, static_cast<unsigned char>(1)); continue; }
        if (line == "host_pp") {
            put(political_manager + 0xe0, get<std::int64_t>(political_manager + 0xe0) + 1);
            continue;
        }
        if (line == "host_date") { put(game_state + 0x468, get<int>(game_state + 0x468) + 1); continue; }
        if (line == "host_can_reject") { engine_can_execute = false; continue; }
        if (line == "host_can_accept") { engine_can_execute = true; continue; }
        if (line == "host_available_reject") { trigger_results[own_focus + 0xd8] = false; continue; }
        if (line == "host_available_accept") { trigger_results[own_focus + 0xd8] = true; continue; }
        if (line == "host_enable_reject") { trigger_results[own_focus + 0x130] = false; continue; }
        if (line == "host_enable_accept") { trigger_results[own_focus + 0x130] = true; continue; }
        if (line == "host_queue_reject") { accept_post = false; continue; }
        if (line == "host_queue_accept") { accept_post = true; continue; }
        if (line == "host_snapshot_unavailable") { snapshot_available = false; continue; }
        if (line == "host_snapshot_available") { snapshot_available = true; continue; }
        if (line == "host_pp_race") { mutate_pp_between_reads = true; continue; }
        if (line == "host_counts") { host_counts(); continue; }
        command_parse_calls = 0;
        const char* result = callback(image, line.c_str());
        std::cout << (result ? result : "{}") << std::endl;
    }
    teardown();
    std::cerr << "progression actual-sidecar synthetic host passed" << std::endl;
    return 0;
}
