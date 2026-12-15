// Independent normal exercise. Hold is the normal mission-0 command, not control-click stay put.
constexpr char exercise_operation[] = "native_navy_exercise_v1";
constexpr char exercise_scope[] = "played_own_ordinary_task_force_training";
constexpr unsigned training_mission = 7;
constexpr unsigned parked_mission = 8;
bool exercise_parked_supported{};

struct ExerciseView {
    ShipRepairTask repair;
    bool until_regular{}, own_port{}, can_start{}, can_stop{};
};

bool exercise_view(Address image, const Country& own, const Fleet& fleet, const Force& force, ExerciseView& view) {
    unsigned char until_regular{};
    if (!ship_repair_task(image, own, force, view.repair, false)
        || !read(force.pointer + 0x3a5, until_regular) || until_regular > 1) return false;
    view.until_regular = until_regular != 0;

    Address port{};
    if (port_at(image, own, force.location, port)) {
        std::vector<Address> provinces;
        using Owner = void* (__fastcall*)(const void*);
        if (!array(own.state + 0x2b0, provinces) || force.location >= provinces.size()) return false;
        view.own_port = reinterpret_cast<Owner>(image + 0xc07690)(
            reinterpret_cast<void*>(provinces[force.location] + 0x188)) == reinterpret_cast<void*>(own.pointer);
    }

    if (view.repair.policy.detached || view.repair.policy.repair_state || view.repair.target
        || view.repair.ships.empty() || view.until_regular) return true;
    using MissionGate = bool (__fastcall*)(Address, unsigned, void*);
    const auto can_change = reinterpret_cast<MissionGate>(image + 0x1037db0);
    const bool idle_in_port = force.mission == 0 || (exercise_parked_supported && force.mission == parked_mission);
    view.can_start = idle_in_port && view.own_port && force.path.empty() && fleet.regions.empty()
        && std::all_of(view.repair.ships.begin(), view.repair.ships.end(), [](const RepairShip& ship) {
            return ship.hp == ship.max_hp && !ship.damage_raw;
        }) && can_change(force.pointer + 0x360, training_mission, nullptr);
    view.can_stop = force.mission == training_mission && can_change(force.pointer + 0x360, 0, nullptr);
    return true;
}

void exercise_numbers(std::ostream& out, const std::vector<unsigned>& list) {
    out << '[';
    for (std::size_t i = 0; i < list.size(); ++i) {
        if (i) out << ',';
        out << list[i];
    }
    out << ']';
}

std::string exercise_request(Address image, std::string_view wire) {
    const auto args = words(wire);
    if (args.size() == 1 && args[0] == "status") {
        return "{\"ok\":true,\"operation\":\"native_navy_exercise_v1\",\"ready\":true,"
            "\"normal_command_queue\":true,\"exercise_start\":true,\"exercise_stop\":true,"
            "\"training_mission\":7,\"hold_mission\":0,\"shift_supported\":false}";
    }
    if (args.size() < 2) return error("expected list TAG or guarded ordinary exercise");
    const bool list = args[0] == "list";
    const bool stop = args[0] == "buildStop" || args[0] == "postStop";
    const bool post = args[0] == "postStart" || args[0] == "postStop";
    if ((list && args.size() != 2) || (!list && (args.size() != 6
        || (!stop && args[0] != "buildStart" && args[0] != "postStart"))))
        return error("invalid ordinary naval exercise selection");

    Country own;
    Address clock{};
    unsigned date{};
    if (!country(image, args[1], own) || !read(image + 0x33ddb10, clock)
        || !read(own.state + 0x468, date) || !engagement_clock(image, own, clock, date))
        return error("requires the currently played paused country");
    std::vector<Fleet> inventory;
    if (!fleets(image, own, inventory)) return error("own naval fleet inventory unavailable");

    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << exercise_operation
        << "\",\"scope\":\"" << exercise_scope << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"tasks\":[";
        bool first = true;
        for (const auto& fleet : inventory) {
            for (const auto& force : fleet.forces) {
                ExerciseView view;
                if (!exercise_view(image, own, fleet, force, view)) return error("own task or ship health not validated");
                if (!first) out << ',';
                first = false;
                out << "{\"task_force_handle\":" << engagement_handle(force.handle)
                    << ",\"fleet_handle\":" << engagement_handle(fleet.handle)
                    << ",\"location\":" << force.location << ",\"fleet_home\":" << fleet.home
                    << ",\"mission\":" << force.mission << ",\"until_regular\":" << view.until_regular
                    << ",\"own_port\":" << view.own_port << ",\"detached\":" << view.repair.policy.detached
                    << ",\"repair_state\":" << view.repair.policy.repair_state << ",\"repair_target\":" << view.repair.target
                    << ",\"can_start\":" << view.can_start << ",\"can_stop\":" << view.can_stop << ",\"path\":";
                exercise_numbers(out, force.path);
                out << ",\"fleet_regions\":";
                exercise_numbers(out, fleet.regions);
                out << ",\"ships\":[";
                bool first_ship = true;
                for (const auto& ship : view.repair.ships) {
                    if (!first_ship) out << ',';
                    first_ship = false;
                    out << "{\"handle\":" << engagement_handle(ship.id) << ",\"hp_raw\":" << ship.hp
                        << ",\"max_hp_raw\":" << ship.max_hp << ",\"damage_raw\":" << ship.damage_raw << '}';
                }
                out << "]}";
            }
        }
        if (!engagement_clock(image, own, clock, date)) return error("controller or clock changed during exercise list");
        out << "]}";
        return out.str();
    }

    unsigned expected_date{}, location{};
    std::uint64_t fleet_handle{}, task_handle{};
    if (!number(args[2], expected_date) || expected_date != date || !handle(args[3], fleet_handle)
        || !handle(args[4], task_handle) || !number(args[5], location) || !location)
        return error("stale date or invalid exact naval exercise target");
    const Fleet* fleet = nullptr;
    const Force* force = nullptr;
    for (const auto& candidate : inventory) {
        if (candidate.handle != fleet_handle) continue;
        for (const auto& row : candidate.forces) {
            if (row.handle != task_handle) continue;
            if (force) return error("ambiguous task force");
            fleet = &candidate;
            force = &row;
        }
    }
    ExerciseView view;
    if (!force || force->location != location || !exercise_view(image, own, *fleet, *force, view)
        || (stop ? !view.can_stop : !view.can_start))
        return error("requires exact own stock exercise start or ordinary current exercise to stop");

    using Allocate = void* (__fastcall*)(std::size_t);
    using Construct = void* (__fastcall*)(void*, const Address*, int, int, unsigned char);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Queue = void* (__fastcall*)(void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    const auto queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(clock));
    if (!queue) return error("ordinary player command queue unavailable");
    void* const command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0x48);
    if (!command) return error("stock exercise command allocation failed");
    const unsigned mission = stop ? 0 : training_mission;
    const auto made = reinterpret_cast<Construct>(image + 0x13dc950)(
        command, &force->pointer, 1, static_cast<int>(mission), 1);
    const auto address = reinterpret_cast<Address>(made);
    const auto destroy = reinterpret_cast<Destroy>(image + 0xf012e0);
    Address data{};
    std::uint64_t exact_task{};
    unsigned capacity{}, count{}, built_mission{};
    unsigned char until{}, ordinary{};
    if (made != command || !typed(image, address, 0x2a2a808) || !read(address + 0x28, data) || !data
        || !read(address + 0x30, capacity) || !read(address + 0x34, count) || count != 1 || capacity < count
        || !read(data, exact_task) || exact_task != task_handle
        || !read(address + 0x40, built_mission) || built_mission != mission
        || !read(address + 0x44, until) || until || !read(address + 0x45, ordinary) || ordinary != 1
        || !engagement_clock(image, own, clock, date)) {
        destroy(command, 1);
        return error("constructed mission or current frozen controller changed");
    }
    const bool can = reinterpret_cast<Can>(image + 0x13ee8c0)(command, nullptr);
    const bool submitted = post && can;
    const bool accepted = submitted && reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    if (!submitted) destroy(command, 1);

    out << ",\"action\":\"" << (stop ? "stop" : "start") << "\",\"fleet_handle\":" << engagement_handle(fleet_handle)
        << ",\"task_force_handle\":" << engagement_handle(task_handle) << ",\"location_before\":" << location
        << ",\"mission_before\":" << force->mission << ",\"mission\":" << mission
        << ",\"until_regular\":false,\"ordinary_flag\":true,\"constructed_verified\":true,\"stock_mission_gate\":true"
        << ",\"can_execute\":" << can << ",\"posted\":" << submitted << ",\"queue_accepted\":" << accepted
        << ",\"exercise_effect\":null}";
    return out.str();
}

bool exercise_pins(Address image) {
    using iron::sidecar::pin;
    return ship_repair_pins(image)
        && pin(image, 0x103adbe, "488d05cb0a9a01498943e0")
        && pin(image, 0x1037db0, "48895c24084889742418574883ec508d42fb498bd88bfa")
        && pin(image, 0x13dc950, "48895c241048896c2418488974242048894c2408574154")
        && pin(image, 0x13ee8c0, "48895c240848896c2410488974241848897c2420415648")
        && pin(image, 0x13e6c40, "488bc457415441564883ec50448b61404533f6488bf944")
        && pin(image, 0x103eda0, "48895c240848896c241048897424184c894c2420574154");
}
