#define IRON_LOGISTICS_V3_ENTRY ConversionUnusedLogisticsEntry
#include "logistics_construction_v3_sidecar.cpp"
#undef IRON_LOGISTICS_V3_ENTRY

namespace {
constexpr char conversion_op[] = "native_factory_conversion_v1";
constexpr int cost_scale = 100000;
constexpr unsigned char unmodified_click_mode = 2;

template <class Fn>
Fn conversion_engine(A rva) {
    return reinterpret_cast<Fn>(image + rva);
}

void* pointer(A address) {
    return reinterpret_cast<void*>(address);
}

bool typed_address(A address, A vtable) {
    A observed{};
    return address && read(address, observed) && observed == image + vtable;
}

std::string conversion_failure(const char* error) {
    return "{\"ok\":false,\"operation\":\"" + std::string(conversion_op) +
           "\",\"posted\":false,\"error\":\"" + error + "\"}";
}

struct Industry {
    A definition{};
    int type{}, command_id{}, base_conversion_cost{}, modifier{};
    std::string key;
};

struct Factories {
    Industry civilian, military;
    A world{}, country{}, idler{}, states{};
    int state_count{};
    int civilian_cost{}, military_cost{};
};

bool industry_type(A instance, int modifier, Industry& type) {
    using Key = const void* (__fastcall*)(void*);
    if (!typed_address(instance, 0x2861988) ||
        !read(instance + 8, type.type) ||
        !read(instance + 0x2e0, type.command_id) || type.command_id <= 0 ||
        !read(instance + 0x2ec, type.base_conversion_cost) || type.base_conversion_cost <= 0)
        return false;
    type.definition = instance;
    type.modifier = modifier;
    const auto key = reinterpret_cast<A>(conversion_engine<Key>(0x2541070)(pointer(instance)));
    return key && native_text(key, type.key);
}

bool conversion_price(A country, const Industry& destination, int& cost) {
    using Modifier = void* (__fastcall*)(void*, std::int64_t*, int);
    std::int64_t factor{};
    if (conversion_engine<Modifier>(0x5a5210)(pointer(country + 0x5b8), &factor, destination.modifier) != &factor ||
        factor < -1000000 || factor > 100000000)
        return false;
    const auto stock_cost = static_cast<std::int64_t>(destination.base_conversion_cost) * (cost_scale + factor) / cost_scale;
    if (stock_cost > INT_MAX) return false;
    cost = static_cast<int>(std::max<std::int64_t>(1, stock_cost));
    return true;
}

bool read_factories(int actor, Factories& factories) {
    using Database = void* (__fastcall*)();
    const auto database = reinterpret_cast<A>(conversion_engine<Database>(0x332260)());
    A slot_3c0{}, slot_3c8{}, countries{};
    int count{}, own{};
    Industry left, right;
    if (!typed_address(database, 0x28618b8) ||
        !read(database + 0x3c0, slot_3c0) || !read(database + 0x3c8, slot_3c8) ||
        !industry_type(slot_3c0, 0xa0, left) || !industry_type(slot_3c8, 0x9f, right))
        return false;
    if (left.key == "industrial_complex" && right.key == "arms_factory") {
        factories.civilian = left;
        factories.military = right;
    } else if (left.key == "arms_factory" && right.key == "industrial_complex") {
        factories.civilian = right;
        factories.military = left;
    } else {
        return false;
    }
    return factories.civilian.type == 20013 && factories.military.type == 20002 &&
           factories.civilian.command_id != factories.military.command_id &&
           read(image + 0x33dd6b0, factories.world) && factories.world &&
           read(factories.world + 0x520, own) && own == actor &&
           read(factories.world + 0x310, countries) && countries &&
           read(factories.world + 0x31c, count) && actor > 0 && actor < count &&
           read(countries + static_cast<A>(actor) * 8, factories.country) &&
           typed_address(factories.country, 0x2864730) &&
           read(factories.country + 8, own) && own == actor &&
           read(factories.world + 0x2c8, factories.states) && factories.states &&
           read(factories.world + 0x2d4, factories.state_count) &&
           factories.state_count > 1 && factories.state_count <= 4096 &&
           read(image + 0x33ddb10, factories.idler) && typed_address(factories.idler, 0x29e58d8) &&
           conversion_price(factories.country, factories.civilian, factories.civilian_cost) &&
           conversion_price(factories.country, factories.military, factories.military_cost);
}

struct StateIndustry {
    A state{};
    int civilian{}, military{};
    bool civ_to_mil{}, mil_to_civ{};
    bool operator==(const StateIndustry&) const = default;
};

bool current_factory_level(A state, const Industry& type, int& out) {
    using Building = void* (__fastcall*)(void*, void*);
    const auto building = reinterpret_cast<A>(conversion_engine<Building>(0x1202610)(
        pointer(state + 0x120), pointer(type.definition)));
    if (!building) {
        out = 0;
        return true;
    }
    A stored_template{}, context{};
    short level{};
    if (!typed_address(building, 0x2a065c8) ||
        !read(building + 0x1e0, stored_template) || stored_template != type.definition ||
        !read(building + 0x1d8, context) || context != state + 0x120 ||
        !read(building + 0x40, level) || level < 0)
        return false;
    out = level;
    return true;
}

bool industry_state(const Factories& factories, int actor, int id, StateIndustry& out) {
    using MenuCan = bool (__fastcall*)(void*, const int*);
    if (id <= 0 || id >= factories.state_count) return false;
    A state{};
    int actual{}, owner{}, controller{};
    if (!read(factories.states + static_cast<A>(id) * 8, state) || !typed_address(state, 0x29b4d58) ||
        !read(state + 0x58, actual) || actual != id ||
        !read(state + 0xc8, owner) || owner != actor ||
        !read(state + 0xcc, controller) || controller != actor ||
        !current_factory_level(state, factories.civilian, out.civilian) ||
        !current_factory_level(state, factories.military, out.military))
        return false;
    out.state = state;
    const auto country = reinterpret_cast<const int*>(factories.world + 0x520);
    const auto civ_gate = factories.civilian.modifier == 0xa0 ? 0xa20570 : 0xa20470;
    const auto mil_gate = factories.military.modifier == 0xa0 ? 0xa20570 : 0xa20470;
    out.civ_to_mil = out.civilian > 0 && conversion_engine<MenuCan>(civ_gate)(pointer(state), country);
    out.mil_to_civ = out.military > 0 && conversion_engine<MenuCan>(mil_gate)(pointer(state), country);
    return true;
}

struct ConversionLine {
    std::uint64_t handle{};
    int state{}, destination{}, amount{}, cost{};
    bool operator==(const ConversionLine&) const = default;
};

struct ConversionQueue {
    RailwaySnapshot ordinary;
    std::vector<ConversionLine> conversions;
};

bool conversion_queue(std::string_view tag, ConversionQueue& result) {
    if (!rail_snapshot(tag, result.ordinary)) return false;
    std::vector<iron::ConstructionLineTarget> targets;
    std::string error;
    if (!native_targets(nullptr, result.ordinary.queue, targets, error)) return false;
    result.conversions.clear();
    for (const auto& line : result.ordinary.queue.lines) {
        if (line.kind != iron::GeneralLineKind::building) continue;
        unsigned char conversion{};
        if (!read(line.pointer + 0x94, conversion) || conversion > 1) return false;
        if (!conversion) continue;
        const auto target = std::find_if(targets.begin(), targets.end(), [&](const auto& candidate) {
            return candidate.handle == line.handle;
        });
        std::int64_t cost{};
        if (target == targets.end() || target->location_kind != "state" || target->slot_id ||
            (target->building_type_id != 20002 && target->building_type_id != 20013) ||
            line.amount_raw <= 0 || !read(line.pointer + 0x28, cost) ||
            cost <= 0 || cost % cost_scale || cost / cost_scale > INT_MAX)
            return false;
        result.conversions.push_back({line.handle, target->location_id, target->building_type_id,
                                      line.amount_raw, static_cast<int>(cost / cost_scale)});
    }
    return true;
}

void conversion_line_json(std::ostream& out, const ConversionLine& line) {
    out << "{\"line_handle\":\"0x" << std::hex << line.handle << std::dec
        << "\",\"state_id\":" << line.state << ",\"destination_type_id\":" << line.destination
        << ",\"amount\":" << line.amount << ",\"cost\":" << line.cost << '}';
}

std::string conversion_command(std::string_view request) {
    if (request == "status")
        return R"({"ok":true,"operation":"native_factory_conversion_v1","ready":true,"normal_command_queue":true,"factory_convert":true,"factory_convert_cancel":true,"one_existing_factory":true,"unmodified_click_mode":2})";
    std::istringstream input{std::string(request)};
    std::string verb, country, extra;
    int date{};
    if (!(input >> verb >> country >> date) || country.size() != 3 ||
        !std::all_of(country.begin(), country.end(), [](char chr) { return chr >= 'A' && chr <= 'Z'; }))
        return conversion_failure("expected list/build/normalPost and frozen tag/date");
    ConversionQueue before;
    Factories factories;
    if (!conversion_queue(country, before) || before.ordinary.queue.date_raw != date ||
        !read_factories(before.ordinary.queue.country, factories))
        return conversion_failure("requires the current paused own factory conversion inventory");

    const int actor = before.ordinary.queue.country;
    std::ostringstream out;
    out << std::boolalpha;
    if (verb == "list" && !(input >> extra)) {
        iron::ConstructionAddApi api{{nullptr, native_read, nullptr}, native_add, native_catalog, native_targets};
        out << "{\"ok\":true,\"operation\":\"" << conversion_op << "\",\"country\":\"" << country
            << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"mixed\":"
            << iron::construction_add_command(api, "line_targets " + country) << ",\"railway\":"
            << railway_operation("railway_targets " + country) << ",\"conversions\":[";
        for (std::size_t i = 0; i < before.conversions.size(); ++i) {
            if (i) out << ',';
            conversion_line_json(out, before.conversions[i]);
        }
        out << "],\"civ_to_mil_cost\":" << factories.military_cost
            << ",\"mil_to_civ_cost\":" << factories.civilian_cost << ",\"states\":[";
        bool first = true;
        for (int id = 1; id < factories.state_count; ++id) {
            StateIndustry site;
            if (!industry_state(factories, actor, id, site) || !(site.civilian || site.military)) continue;
            if (!first) out << ',';
            first = false;
            out << "{\"state_id\":" << id << ",\"civilian\":" << site.civilian << ",\"military\":" << site.military
                << ",\"civ_to_mil_menu\":" << site.civ_to_mil << ",\"mil_to_civ_menu\":" << site.mil_to_civ << '}';
        }
        out << "]}";
        return out.str();
    }

    const bool post = verb == "normalPost";
    const bool cancel = verb == "build_cancel" || verb == "post_cancel";
    const bool write = post || verb == "post_cancel";
    if (!post && verb != "build" && !cancel) return conversion_failure("unknown factory conversion action");
    int state{}, count{}, civ{}, mil{}, cost{};
    std::string direction, handle_text;
    if (!(input >> count >> state >> direction >> civ >> mil >> cost) || count < 0 ||
        static_cast<std::size_t>(count) != before.ordinary.queue.lines.size() ||
        (direction != "civ_to_mil" && direction != "mil_to_civ"))
        return conversion_failure("complete queue, state or quoted direction changed");
    const bool to_military = direction == "civ_to_mil";
    const auto& source = to_military ? factories.civilian : factories.military;
    const auto& target = to_military ? factories.military : factories.civilian;
    StateIndustry site;
    if (!industry_state(factories, actor, state, site) || site.civilian != civ || site.military != mil)
        return conversion_failure("own controlled state or existing factory levels changed");
    using Alloc = void* (__fastcall*)(std::size_t);
    using Destroy = void (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    const auto destroy = conversion_engine<Destroy>(0xe220f0);
    std::uint64_t handle{};
    void* command{};
    bool constructor_ok{};

    if (cancel) {
        if (!(input >> handle_text) || input >> extra) return conversion_failure("cancel requires the exact typed queue line");
        std::string_view digits(handle_text);
        if (digits.starts_with("0x")) digits.remove_prefix(2);
        const auto parsed = std::from_chars(digits.data(), digits.data() + digits.size(), handle, 16);
        if (parsed.ec != std::errc{} || parsed.ptr != digits.data() + digits.size() || !(handle >> 32))
            return conversion_failure("invalid typed conversion line handle");
        const auto selected = std::find_if(before.conversions.begin(), before.conversions.end(), [&](const auto& line) {
            return line.handle == handle && line.state == state && line.destination == target.type &&
                   line.amount == 1 && line.cost == cost;
        });
        const auto line = std::find_if(before.ordinary.queue.lines.begin(), before.ordinary.queue.lines.end(), [&](const auto& row) {
            return row.handle == handle;
        });
        if (selected == before.conversions.end() || line == before.ordinary.queue.lines.end())
            return conversion_failure("exact single factory conversion, amount or cost changed");
        command = conversion_engine<Alloc>(0x25a01dc)(0x38);
        if (!command) return conversion_failure("cancel allocation failed");
        const auto location = reinterpret_cast<A>(command);
        using Constructor = void* (__fastcall*)(void*, void*, int);
        const auto built = conversion_engine<Constructor>(0x11d00f0)(command, pointer(line->pointer), 1);
        int copied_amount{};
        std::uint64_t copied_handle{};
        constructor_ok = built == command && typed_address(location, 0x2a10c48) &&
            read(location + 0x28, copied_handle) && copied_handle == handle &&
            read(location + 0x30, copied_amount) && copied_amount == 1;
    } else {
        if (input >> extra || cost != (to_military ? factories.military_cost : factories.civilian_cost) ||
            !(to_military ? site.civ_to_mil : site.mil_to_civ))
            return conversion_failure("stock factory menu or direction-specific price rejected the exact target");
        if (std::any_of(before.conversions.begin(), before.conversions.end(), [&](const auto& line) { return line.state == state; }))
            return conversion_failure("state already has a conversion; stock reversal is not a new queue line");
        command = conversion_engine<Alloc>(0x25a01dc)(0x38);
        if (!command) return conversion_failure("conversion allocation failed");
        const auto location = reinterpret_cast<A>(command);
        using Constructor = void* (__fastcall*)(void*, unsigned char, void*, void*, int);
        const auto built = conversion_engine<Constructor>(0x11cdcb0)(command, unmodified_click_mode,
            pointer(source.definition), pointer(target.definition), state);
        int assigned_source{}, assigned_target{}, assigned_state{};
        unsigned char mode{};
        constructor_ok = built == command && typed_address(location, 0x2a10f48) &&
            read(location + 0x28, assigned_source) && assigned_source == source.command_id &&
            read(location + 0x2c, assigned_target) && assigned_target == target.command_id &&
            read(location + 0x30, assigned_state) && assigned_state == state &&
            read(location + 0x34, mode) && mode == unmodified_click_mode;
    }
    if (!constructor_ok) {
        destroy(command, 1);
        return conversion_failure("normal factory conversion constructor fields differed");
    }

    const bool can = conversion_engine<Can>(cancel ? 0x11f17c0 : 0x11ee790)(command, nullptr);
    ConversionQueue after;
    StateIndustry current;
    int current_cost{};
    const bool unchanged = conversion_queue(country, after) &&
        after.ordinary.seal == before.ordinary.seal && after.conversions == before.conversions &&
        industry_state(factories, actor, state, current) && site == current &&
        (cancel || (conversion_price(factories.country, target, current_cost) && current_cost == cost));
    bool posted = false, accepted = false;
    if (write && can && unchanged) {
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = conversion_engine<Queue>(0xb8e400)(pointer(factories.idler));
        if (!queue) {
            destroy(command, 1);
            return conversion_failure("normal factory conversion queue unavailable");
        }
        posted = true;
        accepted = conversion_engine<Post>(0x22c4250)(queue, command, 0);
    } else {
        destroy(command, 1);
    }
    out << "{\"ok\":" << (can && unchanged && (!write || accepted))
        << ",\"operation\":\"" << conversion_op << "\",\"country\":\"" << country
        << "\",\"date_raw\":" << date << ",\"state_id\":" << state << ",\"direction\":\"" << direction
        << "\",\"before_queue_count\":" << count << ",\"civilian\":" << civ << ",\"military\":" << mil
        << ",\"source_type_id\":" << source.type << ",\"destination_type_id\":" << target.type
        << ",\"cost\":" << cost << ",\"amount\":1"
        << ",\"constructed_verified\":true,\"can_execute\":" << can
        << ",\"probe_snapshot_unchanged\":" << unchanged << ",\"posted\":" << posted
        << ",\"queue_accepted\":" << accepted << ",\"effect_verified\":false";
    if (cancel) out << ",\"line_handle\":\"0x" << std::hex << handle << std::dec << '"';
    else out << ",\"unmodified_click_mode\":2";
    out << '}';
    return out.str();
}

const char* __cdecl conversion_callback(A base, const char* wire) {
    static thread_local std::string result;
    result = base == image ? conversion_command(wire ? wire : "") : conversion_failure("image mismatch");
    return result.c_str();
}

DWORD WINAPI conversion_initialize(void*) {
    image = reinterpret_cast<A>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto reg = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!reg) return 11;
    wchar_t file[32768]{};
    if (!GetModuleFileNameW(nullptr, file, 32768) ||
        iron::sidecar::hash_file(file) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")
        return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x332260, "4883ec38803da6d3350300488b05f6af0a037459") ||
        !pin(image, 0x2541070, "8b4908e958dcffff") ||
        !pin(image, 0x1202610, "807a2000742483792c00741e486392e002000048") ||
        !pin(image, 0x5a5210, "48895c24184889742420574883ec204c") ||
        !pin(image, 0xa20470, "48895c24084889742410574883ec508b12488bd9") ||
        !pin(image, 0xa20570, "48895c24084889742410574883ec508b12488bd9") ||
        !pin(image, 0x11cdcb0, "c6410800488d058d328401c7410cffffffff4533") ||
        !pin(image, 0x11ee790, "48895c241048896c24184889742420574883ec50") ||
        !pin(image, 0x11d00f0, "48895c241048894c2408574883ec30418bf8") ||
        !pin(image, 0x11f17c0, "4883ec284883c128e863b0ffff84c00f95c0") ||
        !pin(image, 0xff2b50, "48895c2408574883ec40488bfa488bd9e83bfaac") ||
        !pin(image, 0x11632b0, "40534883ec204c8b81e0010000488bda488b89d8010000e8") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048"))
        return 13;
    return reg(conversion_op, conversion_callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, conversion_initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
