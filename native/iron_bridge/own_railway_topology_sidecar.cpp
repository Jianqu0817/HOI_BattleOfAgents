#define DllMain UnusedOwnRailwaySupplyFlowEntry
#include "supply_flow_v1_sidecar.cpp"
#undef DllMain

#include <algorithm>

namespace {
using Address = std::uintptr_t;
using iron::supply_flow::engine;
using iron::supply_flow::frozen;
using iron::supply_flow::number;
using iron::supply_flow::read;
using iron::supply_flow::words;

constexpr char operation[] = "native_own_railway_topology_v1";
constexpr char schema[] = "iron.native-own-railway-topology.v1";
constexpr char scope[] = "both_endpoints_currently_controlled_by_viewer";
Address image{};

bool typed(Address pointer, Address expected) {
    Address type{};
    return pointer && read(pointer, type) && type == image + expected;
}

std::string error(const char* detail) {
    return "{\"ok\":false,\"operation\":\"" + std::string(operation) + "\",\"error\":\"" + detail + "\"}";
}

bool province_geometry(Address province, const std::vector<bool>& own, unsigned from,
                       int& count, std::vector<std::pair<int, unsigned>>& slots) {
    Address geometry{}, neighbors{};
    int capacity{};
    if (!read(province + 0xb8, geometry) || !geometry || !read(geometry + 0x70, neighbors) ||
        !read(geometry + 0x78, capacity) || !read(geometry + 0x7c, count) ||
        count < 0 || count > 64 || capacity < count || capacity > 256 || (count && !neighbors))
        return false;
    std::vector<unsigned> used;
    for (int i = 0; i < count; ++i) {
        unsigned to{};
        if (!read(neighbors + static_cast<Address>(i) * 0x30 + 8, to) || !to || to >= own.size() ||
            to == from || std::find(used.begin(), used.end(), to) != used.end())
            return false;
        used.push_back(to);
        if (own[to]) slots.emplace_back(i, to);
    }
    return true;
}

bool built_railways(Address railway_table, unsigned from, const std::vector<bool>& own,
                    const std::vector<std::pair<int, unsigned>>& slots,
                    std::vector<std::pair<unsigned, int>>& edges) {
    Address info{}, data{};
    int capacity{}, count{};
    if (!read(railway_table + static_cast<Address>(from) * 8, info)) return false;
    // Vanilla 0x157b2e7 skips a null province info as zero existing track.
    if (!info) return true;
    if (!typed(info, 0x29ef400) || !read(info + 0x38, data) ||
        !read(info + 0x40, capacity) || !read(info + 0x44, count) ||
        count < 0 || count > 256 || capacity < count || capacity > 1024 || (count && !data))
        return false;

    unsigned prior{};
    for (int i = 0; i < count; ++i) {
        const auto row = data + static_cast<Address>(i) * 8;
        unsigned to{};
        int level{};
        if (!read(row, to) || to <= prior || to >= own.size() || to == from) return false;
        prior = to;
        if (!own[to]) continue;
        if (!read(row + 4, level) || level < 0 || level > 100) return false;
        if (!level) continue;
        if (std::none_of(slots.begin(), slots.end(), [to](const auto& item) { return item.second == to; }))
            return false;
        edges.emplace_back(to, level);
    }
    return true;
}

template <class A, class B>
void emit_pairs(std::ostream& out, const std::vector<std::pair<A, B>>& items) {
    out << '[';
    for (std::size_t i = 0; i < items.size(); ++i) {
        if (i) out << ',';
        out << '[' << items[i].first << ',' << items[i].second << ']';
    }
    out << ']';
}

std::string graph(std::string_view wire) {
    const auto args = words(wire);
    unsigned date{};
    if (args.size() != 3 || args[0] != "graph" || args[1].size() != 3 ||
        !std::all_of(args[1].begin(), args[1].end(), [](char c) { return c >= 'A' && c <= 'Z'; }) ||
        !number(args[2], date) || !date)
        return error("expected graph TAG positive_date_raw");

    struct NativeString { char text[16]{}; std::uint64_t size{3}, capacity{15}; } tag;
    std::memcpy(tag.text, args[1].data(), 3);
    alignas(8) std::array<unsigned char, 16> ref{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    using Lookup = void* (__fastcall*)(const void*);
    if (engine<Parse>(image, 0x1168ae0)(ref.data(), &tag) != ref.data())
        return error("native country lookup failed");
    int actor{}, bound_country{};
    std::memcpy(&actor, ref.data(), 4);
    const auto country = reinterpret_cast<Address>(engine<Lookup>(image, 0xc07690)(ref.data()));
    Address world{}, table{}, railway_manager{}, railway_table{};
    int count{};
    if (actor <= 0 || !typed(country, 0x2864730) || !read(country + 8, bound_country) || bound_country != actor ||
        !read(image + 0x33dd6b0, world) || !world || !frozen(image, world, date, actor) ||
        !read(world + 0x2b0, table) || !table || !read(world + 0x2bc, count) || count < 1 || count > 100000 ||
        !read(world + 0x3e0, railway_manager) || !typed(railway_manager, 0x29ef450) ||
        !read(railway_manager + 8, railway_table) || !railway_table)
        return error("requires paused own country, map and actual railway manager");

    std::vector<Address> provinces(static_cast<std::size_t>(count));
    std::vector<bool> own(static_cast<std::size_t>(count));
    int own_count{};
    for (int i = 1; i < count; ++i) {
        Address province{};
        if (!read(table + static_cast<Address>(i) * 8, province)) return error("province table unavailable");
        if (!province) continue;
        int actual{}, controller{};
        if (!typed(province, 0x29ee358) || !read(province + 0xa4, actual) || actual != i ||
            !read(province + 0x188, controller))
            return error("province table identity unavailable");
        if (controller != actor) continue;
        own[static_cast<std::size_t>(i)] = true;
        provinces[static_cast<std::size_t>(i)] = province;
        ++own_count;
    }

    std::ostringstream out;
    out << "{\"ok\":true,\"schema\":\"" << schema << "\",\"scope\":\"" << scope
        << "\",\"source\":\"stock_railway_manager_and_normal_geometry_slots\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"province_count\":" << own_count
        << ",\"provinces\":[";
    bool first = true;
    for (unsigned i = 1; i < provinces.size(); ++i) {
        if (!own[i]) continue;
        int geometry_count{};
        std::vector<std::pair<int, unsigned>> slots;
        std::vector<std::pair<unsigned, int>> edges;
        if (!province_geometry(provinces[i], own, i, geometry_count, slots) ||
            !built_railways(railway_table, i, own, slots, edges))
            return error("normal geometry slot or controlled railway edge malformed");
        if (!first) out << ',';
        first = false;
        out << "{\"province_id\":" << i << ",\"geometry_count\":" << geometry_count << ",\"owned_neighbor_slots\":";
        emit_pairs(out, slots);
        out << ",\"built_edges\":";
        emit_pairs(out, edges);
        out << '}';
    }
    if (!frozen(image, world, date, actor)) return error("paused railway graph date/controller changed");
    out << "]}";
    return out.str();
}

const char* __cdecl callback(Address base, const char* wire) {
    static thread_local std::string result;
    result = base == image ? graph(wire ? wire : "") : error("image mismatch");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto register_operation = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!register_operation) return 11;
    wchar_t exe[32768]{};
    if (!GetModuleFileNameW(nullptr, exe, 32768) ||
        iron::sidecar::hash_file(exe) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")
        return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd") ||
        !pin(image, 0xc07690, "48895c2410574883ec30803d707fa802") ||
        !pin(image, 0x157b2d7, "4c8b72080f1f4400004d631a") ||
        !pin(image, 0xf07fce, "498b46084863587c") ||
        !pin(image, 0xf08070, "498b4608488b4870448b4c3108"))
        return 13;
    return register_operation(operation, callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
