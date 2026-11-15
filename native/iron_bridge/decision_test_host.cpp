#include "decision_sidecar.cpp"
#include "command_decision.cpp"
#include <cassert>
#include <cstdlib>
#include <iostream>

namespace {
using U = std::uintptr_t;
U game_state{}, idler{}, country_table{}, country{}, political_manager{}, status_object{};
U decision_database{}, decision_entries{}, taken_entries{}, timed_entries{};
U queued_command{};
bool accept_post = true;
std::vector<bool> visible;
std::vector<bool> executable;
std::vector<std::int64_t> costs;
int allocations{}, destructions{}, can_execute_calls{}, posts{};
int scope_constructions{}, scope_destructions{}, cost_calls{};
std::int64_t political_power_raw{15000000};

template<class T> void put(U address, T value) {
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
}

template<class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}

void put_string(U address, const std::string& value) {
    assert(!value.empty() && value.size() <= 127);
    std::memset(reinterpret_cast<void*>(address), 0, 32);
    if (value.size() <= 15) {
        std::memcpy(reinterpret_cast<void*>(address), value.data(), value.size());
        put(address + 24, std::uint64_t{15});
    } else {
        auto* data = static_cast<char*>(std::malloc(value.size()));
        assert(data);
        std::memcpy(data, value.data(), value.size());
        put(address, reinterpret_cast<U>(data));
        put(address + 24, static_cast<std::uint64_t>(value.size()));
    }
    put(address + 16, static_cast<std::uint64_t>(value.size()));
}

U allocate(std::size_t size) {
    ++allocations;
    auto* result = std::calloc(1, size);
    assert(result);
    return reinterpret_cast<U>(result);
}

void* fake_allocate(std::size_t size) { return reinterpret_cast<void*>(allocate(size)); }

struct NativeTag { char text[16]; std::uint64_t size, capacity; };
void* fake_parse_tag(void* destination, const NativeTag* input) {
    assert(input && input->size == 3 && std::memcmp(input->text, "GER", 3) == 0);
    const int index = 11;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}

bool fake_visible(void* decision, const int* country_index) {
    assert(country_index && *country_index == 11);
    return visible[static_cast<std::size_t>(get<int>(reinterpret_cast<U>(decision) + 0x168))];
}

void fake_scope_ctor(void* scope, int flags) {
    assert(flags == 0);
    put(reinterpret_cast<U>(scope), image + 0x2852168);
    put(reinterpret_cast<U>(scope) + 8, 0);
    ++scope_constructions;
}

void fake_scope_country(void* scope, const int* country_index, unsigned char copy) {
    assert(country_index && copy == 1);
    put(reinterpret_cast<U>(scope) + 8, *country_index);
}

void fake_scope_destroy(void*) { ++scope_destructions; }

void* fake_cost(void* expression, std::int64_t* out, void* scope, void* optional, unsigned char flag) {
    assert(out && scope && optional == nullptr && flag == 0);
    assert(get<U>(reinterpret_cast<U>(scope)) == image + 0x2852168);
    assert(get<int>(reinterpret_cast<U>(scope) + 8) == 11);
    const U decision = reinterpret_cast<U>(expression) - 0x510;
    const int index = get<int>(decision + 0x168);
    *out = costs[static_cast<std::size_t>(index)];
    ++cost_calls;
    return out;
}

void* fake_ctor(void* command, const int* country_index, void* decision) {
    const U address = reinterpret_cast<U>(command);
    put(address, image + 0x2a12d48);
    put(address + 0x28, *country_index);
    put(address + 0x30, reinterpret_cast<U>(decision));
    return command;
}

bool fake_can_execute(void* command, void*) {
    ++can_execute_calls;
    const U decision = get<U>(reinterpret_cast<U>(command) + 0x30);
    const auto index = static_cast<std::size_t>(get<int>(decision + 0x168));
    return executable[index] && costs[index] <= political_power_raw;
}

void* fake_destroy(void* command, unsigned int) {
    ++destructions;
    std::free(command);
    return nullptr;
}

void* fake_queue(void*) { return reinterpret_cast<void*>(0xfeed); }

bool fake_post(void*, void* command, unsigned char) {
    ++posts;
    if (!accept_post) {
        fake_destroy(command, 1); // Normal Post frees an engine-rejected command.
        return false;
    }
    queued_command = reinterpret_cast<U>(command); // Accepted Post transfers ownership.
    return true;
}

template<class Function> void hook(U rva, Function function) {
    const U target = reinterpret_cast<U>(function);
    unsigned char bytes[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    std::memcpy(bytes + 2, &target, sizeof(target));
    std::memcpy(reinterpret_cast<void*>(image + rva), bytes, sizeof(bytes));
}

U new_decision(int index, const char* id, bool is_mission = false) {
    const U value = allocate(0xb20);
    put(value, image + 0x2868570);
    put(value + 0x168, index);
    put(value + 0xb00, static_cast<unsigned char>(is_mission));
    put_string(value + 0x120, id);
    return value;
}

void setup() {
    image = reinterpret_cast<U>(VirtualAlloc(nullptr, 0x3400000, MEM_RESERVE | MEM_COMMIT,
                                             PAGE_EXECUTE_READWRITE));
    assert(image);
    hook(0x1168ae0, fake_parse_tag);
    hook(0x11d07b0, fake_ctor);
    hook(0x11f1dc0, fake_can_execute);
    hook(0xe220f0, fake_destroy);
    hook(0x779560, fake_visible);
    hook(0x57bee0, fake_scope_ctor);
    hook(0x581970, fake_scope_country);
    hook(0x57c5f0, fake_scope_destroy);
    hook(0x58c100, fake_cost);
    hook(0x25a01dc, fake_allocate);
    hook(0xb8e400, fake_queue);
    hook(0x22c4250, fake_post);

    game_state = allocate(0x700);
    idler = allocate(0x700);
    country_table = allocate(12 * sizeof(U));
    country = allocate(0x1100);
    political_manager = allocate(0x300);
    status_object = allocate(0x100);
    decision_database = allocate(0x40);
    decision_entries = allocate(10 * sizeof(U));
    taken_entries = allocate(sizeof(U) * 2);
    timed_entries = allocate(sizeof(U));
    const U taken_decision = new_decision(5, "taken_decision");
    const U timed_decision = new_decision(6, "timed_decision");
    const U timed_item = allocate(0x20);
    const std::vector<U> decisions{
        new_decision(1, "war_bonds"),
        new_decision(2, "hidden_decision"),
        new_decision(3, "mission_decision", true),
        new_decision(4, "unavailable_decision"),
        taken_decision,
        timed_decision,
        new_decision(7, "targeted_decision"),
        new_decision(8, "improved_worker_conditions"),
        new_decision(9, "DEBUG_MUN_fire_MUN_czech.3")};
    visible.assign(10, true);
    visible[2] = false;
    executable.assign(10, false);
    costs.assign(10, 0);
    executable[1] = true;
    executable[3] = true;
    executable[4] = false;
    executable[5] = false;
    executable[6] = true;
    executable[7] = true;
    executable[8] = true;
    executable[9] = true;
    costs[1] = 5000000;
    costs[8] = 10000000;
    political_power_raw = 15000000;

    put(image + 0x33dd6b0, game_state);
    put(image + 0x33ddb10, idler);
    put(game_state + 0x310, country_table);
    put(game_state + 0x31c, 12);
    put(country_table + 11 * sizeof(U), country);
    put(game_state + 0x468, 60793429);
    put(game_state + 0x520, 11);
    put(idler, image + 0x29e58d8);
    put(idler + 0x6c1, static_cast<unsigned char>(1));
    put(country, image + 0x2864730);
    put(country + 8, 11);
    put(country + 0xf90, political_manager);
    put(country + 0xfa0, status_object);
    put(political_manager + 0xc8, country);
    put(political_manager + 0xe0, political_power_raw);
    put(status_object, image + 0x2868760);
    put(status_object + 8, country);
    put(status_object + 0x40, taken_entries);
    put(status_object + 0x48, 2);
    put(status_object + 0x4c, 1);
    put(taken_entries, taken_decision);
    put(status_object + 0x58, timed_entries);
    put(status_object + 0x60, 1);
    put(status_object + 0x64, 1);
    put(timed_entries, timed_item);
    put(timed_item + 8, timed_decision);

    put(image + 0x33dd2c0, decision_database);
    put(decision_database, image + 0x28687e0);
    put(decision_database + 0x28, decision_entries);
    put(decision_database + 0x30, 10);
    put(decision_database + 0x34, 10);
    for (std::size_t i = 0; i < decisions.size(); ++i) put(decision_entries + (i + 1) * sizeof(U), decisions[i]);
}

void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAILED: " << message << '\n';
        std::abort();
    }
}
}

int main() {
    require(native_status().find("\"abi_ready\":true") != std::string::npos, "loaded decision module status");
    require(native_status().find("\"ready\":false") != std::string::npos, "live acceptance stays false");
    setup();
    iron::decision::Api api{nullptr, native_read, native_command};

    const int before_list_destroy = destructions;
    const auto list = iron::decision::command(api, "list GER");
    require(list.find("war_bonds") != std::string::npos &&
            list.find("improved_worker_conditions") != std::string::npos &&
            list.find("hidden_decision") == std::string::npos &&
            list.find("mission_decision") == std::string::npos &&
            list.find("targeted_decision") == std::string::npos &&
            list.find("taken_decision") == std::string::npos &&
            list.find("timed_decision") == std::string::npos,
            "database scan filters visibility, mission, taken and timed state");
    require(list.find("\"cost_raw\":5000000") != std::string::npos &&
            list.find("\"cost_raw\":10000000") != std::string::npos &&
            list.find("\"cost_fixed_point_scale\":100000") != std::string::npos &&
            cost_calls == 2 && scope_constructions == 2 && scope_destructions == 2,
            "quotes use the same native decision-cost expression and country scope");
    require(posts == 0 && destructions == before_list_destroy + 2,
            "list uses and destroys a construct-only native command");

    const auto hidden = iron::decision::command(api, "inspect GER hidden_decision");
    require(hidden.find("\"visible\":false") != std::string::npos && posts == 0,
            "inspect preserves hidden-country scope");
    const auto unverified = iron::decision::command(api, "inspect GER targeted_decision");
    require(unverified.find("\"target_type\":\"unverified\"") != std::string::npos &&
            unverified.find("\"static_non_targeted_candidate\":false") != std::string::npos,
            "target classification remains explicitly unverified");
    const auto dotted = iron::decision::command(api, "inspect GER DEBUG_MUN_fire_MUN_czech.3");
    require(dotted.find("DEBUG_MUN_fire_MUN_czech.3") != std::string::npos &&
            dotted.find("\"target_type\":\"unverified\"") != std::string::npos,
            "native decision identifiers may contain dots");
    const auto target_post = iron::decision::command(api, "post GER 60793429 15000000 targeted_decision");
    require(target_post.find("statically reviewed non-targeted slice") != std::string::npos && posts == 0,
            "unverified target kinds cannot post through the ordinary-decision slice");
    const auto mission = iron::decision::command(api, "build GER 60793429 15000000 mission_decision");
    require(mission.find("mission decisions") != std::string::npos && posts == 0,
            "mission route is rejected before construction");

    const auto inspect = iron::decision::command(api, "inspect GER war_bonds");
    require(inspect.find("\"native_id\":1") != std::string::npos &&
            inspect.find("\"constructed_verified\":true") != std::string::npos &&
            inspect.find("\"can_execute\":true") != std::string::npos && posts == 0,
            "inspect binds native string ID, native index and command fields");

    const auto build = iron::decision::command(api, "build GER 60793429 15000000 war_bonds");
    require(build.find("\"posted\":false") != std::string::npos &&
            build.find("\"cost_raw\":5000000") != std::string::npos &&
            build.find("\"cost_known\":true") != std::string::npos && posts == 0,
            "build verifies the engine decision cost and does not Post");
    const int before_reject_destroy = destructions;
    executable[1] = false;
    const auto unavailable = iron::decision::command(api, "post GER 60793429 15000000 war_bonds");
    require(unavailable.find("\"can_execute\":false") != std::string::npos && posts == 0 &&
            destructions == before_reject_destroy + 1, "CanExecute rejection destroys without Post");
    executable[1] = true;

    const auto posted = iron::decision::command(api, "post GER 60793429 15000000 war_bonds");
    require(posted.find("\"queue_accepted\":true") != std::string::npos && queued_command != 0,
            "accepted normal queue owns the decision command");
    const int before_duplicate = destructions;
    const auto duplicate = iron::decision::command(api, "post GER 60793429 15000000 war_bonds");
    require(duplicate.find("duplicate decision post blocked") != std::string::npos && posts == 1 &&
            destructions == before_duplicate + 1, "same-day duplicate is blocked and its temporary command destroyed");

    accept_post = false;
    executable[4] = true;
    const int before_refusal = destructions;
    const auto refused = iron::decision::command(api, "post GER 60793429 15000000 improved_worker_conditions");
    require(refused.find("\"queue_accepted\":false") != std::string::npos && posts == 2 &&
            destructions == before_refusal + 1, "normal Post rejection releases the command exactly once");

    // A separate native read observes status resolution and releases the duplicate gate.
    put(status_object + 0x4c, 2);
    put(taken_entries + 8, get<U>(decision_entries + 1 * sizeof(U)));
    iron::decision::Snapshot after{};
    require(native_read(nullptr, "GER", after), "independent status readback succeeds");
    require(iron::decision::command(api, "post GER 60793429 15000000 war_bonds").find("already taken or timed") != std::string::npos,
            "taken decision stays blocked after independent readback");

    fake_destroy(reinterpret_cast<void*>(queued_command), 1);
    queued_command = 0;
    std::cout << "decision synthetic host passed\n";
    return 0;
}
