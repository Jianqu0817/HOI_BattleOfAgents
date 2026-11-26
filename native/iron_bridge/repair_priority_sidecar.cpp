#define IRON_LOGISTICS_V3_ENTRY RepairUnusedLogisticsEntry
#include "logistics_construction_v3_sidecar.cpp"
#undef IRON_LOGISTICS_V3_ENTRY

namespace {
constexpr char repair_operation[] = "native_repair_priority_v1";
constexpr int railway_gun = 0x4d14;

template <class Fn>
Fn repair_engine(A rva) {
    return reinterpret_cast<Fn>(image + rva);
}

void* repair_ptr(A address) {
    return reinterpret_cast<void*>(address);
}

bool repair_type(A address, A expected) {
    A type{};
    return address && read(address, type) && type == image + expected;
}

std::string repair_error(const char* error) {
    return "{\"ok\":false,\"operation\":\"" + std::string(repair_operation) +
           "\",\"posted\":false,\"error\":\"" + error + "\"}";
}

struct RepairRow {
    std::uint64_t handle{};
    int location{}, type{}, damaged{}, built{};
    std::string scope, key;
    bool operator==(const RepairRow&) const = default;
};

struct RepairOrder {
    RailwaySnapshot queue;
    std::vector<int> types;
    std::vector<RepairRow> repairs;
    A world{}, idler{};
};

bool type_key(int type, std::string& key) {
    using Interned = const void* (__fastcall*)(int);
    const auto name = reinterpret_cast<A>(repair_engine<Interned>(0x253ecd0)(type));
    return name && native_text(name, key) && !key.empty() &&
        std::all_of(key.begin(), key.end(), [](char c) {
            return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                   (c >= '0' && c <= '9') || c == '_';
        });
}

bool own_state(A world, int id, int actor) {
    int count{}, actual{}, owner{}, controller{};
    A table{}, state{};
    return id > 0 && read(world + 0x2d4, count) && id < count &&
        read(world + 0x2c8, table) && table &&
        read(table + static_cast<A>(id) * 8, state) && repair_type(state, 0x29b4d58) &&
        read(state + 0x58, actual) && actual == id &&
        read(state + 0xc8, owner) && owner == actor &&
        read(state + 0xcc, controller) && controller == actor;
}

bool read_order(std::string_view tag, RepairOrder& result) {
    if (!rail_snapshot(tag, result.queue)) return false;
    const int actor = result.queue.queue.country;
    A countries{}, country{}, production{}, owner{}, data{};
    int count{}, size{}, cap{};
    if (!read(image + 0x33dd6b0, result.world) || !result.world ||
        !read(result.world + 0x310, countries) || !countries ||
        !read(result.world + 0x31c, count) || actor <= 0 || actor >= count ||
        !read(countries + static_cast<A>(actor) * 8, country) || !repair_type(country, 0x2864730) ||
        !read(country + 0xf68, production) || !production ||
        !read(production + 0x2a8, owner) || owner != country ||
        !read(production + 0x290, data) || !read(production + 0x298, cap) ||
        !read(production + 0x29c, size) || size < 0 || cap < size || cap > 256 || (size && !data) ||
        !read(image + 0x33ddb10, result.idler) || !repair_type(result.idler, 0x29e58d8))
        return false;
    result.types.clear();
    for (int index = 0; index < size; ++index) {
        int item{};
        std::string label;
        if (!read(data + static_cast<A>(index) * 4, item) || item <= 0 || !type_key(item, label) ||
            std::find(result.types.begin(), result.types.end(), item) != result.types.end())
            return false;
        result.types.push_back(item);
    }

    std::vector<iron::ConstructionLineTarget> targets;
    std::string error;
    if (!native_targets(nullptr, result.queue.queue, targets, error)) return false;
    result.repairs.clear();
    for (const auto& line : result.queue.queue.lines) {
        if (line.kind != iron::GeneralLineKind::building || line.amount_raw != 0) continue;
        int damaged{};
        if (!read(line.pointer + 0x80, damaged) || damaged < 0) return false;
        if (!damaged) continue;
        auto target = std::find_if(targets.begin(), targets.end(), [&](const auto& row) {
            return row.handle == line.handle;
        });
        if (target == targets.end()) return false;
        const bool own = target->location_kind == "state"
            ? own_state(result.world, target->location_id, actor)
            : target->location_kind == "province" && own_province(target->location_id, actor);
        if (!own) continue;
        A building{};
        short built{};
        std::string key;
        if (!read(line.pointer + 0x78, building) || !repair_type(building, 0x2a065c8) ||
            !read(building + 0x40, built) || built < damaged || !type_key(target->building_type_id, key))
            return false;
        result.repairs.push_back({line.handle, target->location_id, target->building_type_id,
                                  damaged, built, target->location_kind, std::move(key)});
    }
    return true;
}

bool same_order_witness(const RepairOrder& before, const RepairOrder& after) {
    return before.world == after.world && before.idler == after.idler &&
        before.queue.seal == after.queue.seal && before.types == after.types && before.repairs == after.repairs;
}

void type_list(std::ostream& out, const std::vector<int>& members) {
    out << '[';
    for (std::size_t i = 0; i < members.size(); ++i) {
        if (i) out << ',';
        out << members[i];
    }
    out << ']';
}

bool type_details(std::ostream& out, const std::vector<int>& members) {
    out << '[';
    for (std::size_t i = 0; i < members.size(); ++i) {
        std::string key;
        if (!type_key(members[i], key)) return false;
        if (i) out << ',';
        out << "{\"building_type_id\":" << members[i] << ",\"building\":\"" << key << "\"}";
    }
    out << ']';
    return true;
}

std::string repair_command(std::string_view request) {
    if (request == "status")
        return R"({"ok":true,"operation":"native_repair_priority_v1","ready":true,"normal_command_queue":true,"repair_priority_add":true,"repair_priority_remove":true,"repair_cancel":false,"type_scope":true})";
    std::istringstream input{std::string(request)};
    std::string verb, tag, extra;
    int date{};
    if (!(input >> verb >> tag >> date) || tag.size() != 3 ||
        !std::all_of(tag.begin(), tag.end(), [](char c) { return c >= 'A' && c <= 'Z'; }))
        return repair_error("expected list/build/normalPost and frozen actor/date");
    RepairOrder state;
    if (!read_order(tag, state) || date != state.queue.queue.date_raw)
        return repair_error("owned paused construction repair inventory unavailable");

    std::ostringstream out;
    out << std::boolalpha;
    if (verb == "list" && !(input >> extra)) {
        iron::ConstructionAddApi api{{nullptr, native_read, nullptr}, native_add, native_catalog, native_targets};
        out << "{\"ok\":true,\"operation\":\"" << repair_operation << "\",\"country\":\"" << tag
            << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"mixed\":"
            << iron::construction_add_command(api, "line_targets " + tag) << ",\"railway\":"
            << railway_operation("railway_targets " + tag) << ",\"repair_order\":";
        if (!type_details(out, state.types)) return repair_error("original repair priority type unavailable");
        out << ",\"repairs\":[";
        for (std::size_t i = 0; i < state.repairs.size(); ++i) {
            if (i) out << ',';
            const auto& row = state.repairs[i];
            out << "{\"line_handle\":\"0x" << std::hex << row.handle << std::dec
                << "\",\"location_id\":" << row.location << ",\"location_kind\":\"" << row.scope
                << "\",\"building_type_id\":" << row.type << ",\"building\":\"" << row.key
                << "\",\"to_repair\":" << row.damaged << ",\"built_levels\":" << row.built << '}';
        }
        out << "]}";
        return out.str();
    }

    const bool post = verb == "normalPost";
    std::string action, handle_wire;
    int queue_count{}, building{}, size{};
    if ((!post && verb != "build") || !(input >> action >> queue_count >> building >> handle_wire >> size) ||
        (action != "add" && action != "remove") || building <= 0 || building == railway_gun ||
        queue_count < 0 || static_cast<std::size_t>(queue_count) != state.queue.queue.lines.size() ||
        size < 0 || static_cast<std::size_t>(size) != state.types.size())
        return repair_error("frozen queue, building type or ordered priority length differs");
    for (int i = 0; i < size; ++i) {
        int prior{};
        if (!(input >> prior) || prior != state.types[static_cast<std::size_t>(i)])
            return repair_error("complete frozen repair order changed");
    }
    if (input >> extra) return repair_error("unexpected repair priority arguments");

    const auto listed = std::find(state.types.begin(), state.types.end(), building);
    auto desired = state.types;
    std::uint64_t handle{};
    if (action == "add") {
        std::string_view digits(handle_wire);
        if (digits.starts_with("0x")) digits.remove_prefix(2);
        const auto parsed = std::from_chars(digits.data(), digits.data() + digits.size(), handle, 16);
        if (parsed.ec != std::errc{} || parsed.ptr != digits.data() + digits.size() || !(handle >> 32) ||
            listed != state.types.end() || !std::any_of(state.repairs.begin(), state.repairs.end(), [&](const auto& row) {
                return row.handle == handle && row.type == building;
            }))
            return repair_error("add needs an own damaged building repair line and an unlisted type");
        desired.push_back(building);
    } else {
        if (handle_wire != "-" || listed == state.types.end())
            return repair_error("remove needs one existing ordered building type");
        desired.erase(desired.begin() + (listed - state.types.begin()));
    }

    struct NativeArray { int* data; int capacity, size; void* allocator; } values{};
    using Alloc = void* (__fastcall*)(std::size_t);
    using Init = void* (__fastcall*)(void*);
    using Insert = void* (__fastcall*)(void*, int, const int*, int);
    using Constructor = void* (__fastcall*)(void*, int, void*);
    using Destroy = void (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    const auto command = repair_engine<Alloc>(0x25a01dc)(0x48);
    if (!command) return repair_error("repair priority allocation failed");
    repair_engine<Init>(0x11f6f0)(&values);
    if (!desired.empty())
        repair_engine<Insert>(0x1f7640)(&values, 0, desired.data(), static_cast<int>(desired.size()));
    const int country = state.queue.queue.country;
    const auto constructed = repair_engine<Constructor>(0x11d18e0)(command, country, &values);
    const auto destroy = repair_engine<Destroy>(0xe52910);
    const auto address = reinterpret_cast<A>(command);
    int copy_country{}, copy_size{};
    A copied{};
    bool exact = constructed == command && repair_type(address, 0x2a11248) &&
        read(address + 0x28, copy_country) && copy_country == country &&
        read(address + 0x3c, copy_size) && copy_size == static_cast<int>(desired.size()) &&
        read(address + 0x30, copied) && (desired.empty() || copied);
    for (std::size_t i = 0; exact && i < desired.size(); ++i) {
        int item{};
        exact = read(copied + i * 4, item) && item == desired[i];
    }
    if (!exact) {
        destroy(command, 1);
        return repair_error("normal repair-priority constructor did not copy the ordered types");
    }

    const bool can = repair_engine<Can>(0x22d8f10)(command, nullptr);
    RepairOrder again;
    const bool unchanged = read_order(tag, again) && same_order_witness(state, again);
    bool posted{}, accepted{};
    if (post && can && unchanged) {
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = repair_engine<Queue>(0xb8e400)(repair_ptr(state.idler));
        if (!queue) {
            destroy(command, 1);
            return repair_error("normal command queue unavailable");
        }
        posted = true;
        accepted = repair_engine<Post>(0x22c4250)(queue, command, 0);
    } else {
        destroy(command, 1);
    }
    out << "{\"ok\":" << (can && unchanged && (!post || accepted))
        << ",\"operation\":\"" << repair_operation << "\",\"country\":\"" << tag << "\",\"date_raw\":" << date
        << ",\"action\":\"" << action << "\",\"building_type_id\":" << building << ",\"before_queue_count\":" << queue_count
        << ",\"built_order\":";
    type_list(out, desired);
    out << ",\"before_order\":";
    type_list(out, state.types);
    out << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"probe_snapshot_unchanged\":" << unchanged
        << ",\"posted\":" << posted << ",\"queue_accepted\":" << accepted << ",\"effect_verified\":false";
    if (handle) out << ",\"line_handle\":\"0x" << std::hex << handle << std::dec << '"';
    out << '}';
    return out.str();
}

const char* __cdecl repair_callback(A base, const char* wire) {
    static thread_local std::string result;
    result = base == image ? repair_command(wire ? wire : "") : repair_error("image mismatch");
    return result.c_str();
}

DWORD WINAPI repair_initialize(void*) {
    image = reinterpret_cast<A>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto register_operation = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!register_operation) return 11;
    wchar_t file[32768]{};
    if (!GetModuleFileNameW(nullptr, file, 32768) ||
        iron::sidecar::hash_file(file) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")
        return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x11d18e0, "48895c24104c8944241848894c24085556574883") ||
        !pin(image, 0x11f2e60, "48895c241048896c2418565741564883ec308379") ||
        !pin(image, 0x11e7140, "48895c24104889742418574883ec20488d712848") ||
        !pin(image, 0xee18e0, "40564883ec20488db190020000483bf2743e4889") ||
        !pin(image, 0xff2b50, "48895c2408574883ec40488bfa488bd9e83bfaac") ||
        !pin(image, 0xe52910, "48895c2408574883ec208bfa488bd9488b513048") ||
        !pin(image, 0x253ecd0, "40534883ec304863d9803d9008150100") ||
        !pin(image, 0x22d8f10, "48895c2410574883ec20488bda488b") ||
        !pin(image, 0x11f6f0, "40534883ec208b159c") ||
        !pin(image, 0x1f7640, "48895c241856574154415541574883ec") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048"))
        return 13;
    return register_operation(repair_operation, repair_callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, repair_initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
