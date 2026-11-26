#define IRON_PRODUCTION_DISCOVERY_V10 1
#define IRON_PRODUCTION_LIFECYCLE_VERSION 19
#include "production_lifecycle_sidecar.cpp"

#include <charconv>
#include <limits>
#include <sstream>

namespace {
using iron::production_lifecycle::Line;
using iron::production_lifecycle::Model;
using iron::production_lifecycle::Snapshot;

constexpr char operation[] = "native_production_naval_same_definition_v1";
constexpr char scope[] = "own_active_naval_exact_retention_branch_no_mio";

struct Variant {
    Address address{}, definition{};
    std::uint64_t handle{};
    int first_key{}, second_key{}, crew{}, dockyard_cap{};
    unsigned char variant_flag{};
    std::int64_t unit_cost{};
};

bool variant(Address address, std::uint64_t handle, Variant& out) {
    std::uint64_t ignored_manufacturer{};
    bool key_known{};
    std::string key, category;
    out.handle = handle;
    out.address = address;
    if (!read_variant(address, handle, ignored_manufacturer, key_known, key)
        || !read_factory_category(address, category) || category != "naval"
        || !read(address + 0x3f0, out.definition) || !read(address + 0x41c, out.variant_flag)
        || !read(address + 0x1c, out.first_key) || !read(address + 0x20, out.second_key)
        || !read(address + 0x368, out.unit_cost) || out.unit_cost <= 0
        || !read(address + 0x420, out.crew) || out.crew < 0) return false;
    using MaxDockyards = int (__fastcall*)(Address);
    out.dockyard_cap = engine<MaxDockyards>(0xc2fbc0)(address);
    return out.dockyard_cap > 0;
}

bool ordinary_variant(const Line& line, Variant& out) {
    Address address{};
    return native_resolve(line.equipment_variant_handle, address)
        && variant(address, line.equipment_variant_handle, out);
}

struct Eligibility {
    bool variant_flag{}, first_key{}, second_key{}, target_work{}, crew{}, dockyards{}, price_confirmed{};
    bool allowed() const {
        return variant_flag && first_key && second_key && target_work && crew && dockyards && price_confirmed;
    }
};

Eligibility eligibility(const Line& line, const Variant& from, const Variant& to) {
    int modifier_count{};
    // The stock reprice path uses the variant base cost times its line MIO adjustment.
    // Require explicit no-MIO, empty modifier cache, and reproduce the existing price before quoting a target.
    const bool price_confirmed = read(line.pointer + 0xac, modifier_count) && modifier_count == 0
        && line.naval_unit_cost_raw == from.unit_cost;
    return {
        from.variant_flag == to.variant_flag,
        from.first_key == to.first_key,
        from.second_key == to.second_key,
        line.naval_produced_raw > 0 && line.naval_produced_raw < from.unit_cost && line.naval_produced_raw < to.unit_cost,
        from.crew == line.naval_reserved_manpower && to.crew == line.naval_reserved_manpower,
        line.requested_factories > 0 && line.active_factories > 0 && line.active_factories <= line.requested_factories
            && line.requested_factories <= to.dockyard_cap,
        price_confirmed,
    };
}

std::string reject(const char* reason) {
    return std::string("{\"ok\":false,\"operation\":\"") + operation + "\",\"error\":\"" + reason + "\"}";
}

void handle(std::ostream& out, std::uint64_t id) {
    out << "\"0x" << std::hex << id << std::dec << '"';
}

void emit_quote(std::ostream& out, const Variant& target, const Eligibility& quote) {
    out << "{\"target_variant_handle\":";
    handle(out, target.handle);
    out << ",\"target_unit_cost_raw\":" << target.unit_cost
        << ",\"target_crew\":" << target.crew << ",\"target_dockyard_cap\":" << target.dockyard_cap
        << ",\"same_definition\":true,\"same_variant_flag\":" << quote.variant_flag
        << ",\"same_first_key\":" << quote.first_key << ",\"same_second_key\":" << quote.second_key
        << ",\"positive_work_below_both_prices\":" << quote.target_work << ",\"crew_exact\":" << quote.crew
        << ",\"retains_requested_docks\":" << quote.dockyards << ",\"price_verified\":" << quote.price_confirmed
        << ",\"eligible\":" << quote.allowed() << '}';
}

std::string inspect(std::string_view tag) {
    Snapshot snapshot;
    if (!native_read(nullptr, tag, snapshot) || !snapshot.available_models_known || !snapshot.paused
        || snapshot.country != snapshot.played) return reject("paused own naval queue or stock model menu unavailable");
    std::vector<Variant> menu;
    for (const Model& entry : snapshot.available_models) {
        if (entry.factory_category != "naval") continue;
        Variant next;
        if (!variant(entry.pointer, entry.handle, next)) return reject("stock naval target price or model identity unavailable");
        menu.push_back(next);
    }

    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation << "\",\"scope\":\"" << scope
        << "\",\"country\":\"" << tag << "\",\"date_raw\":" << snapshot.date_raw
        << ",\"paused\":true,\"played\":true,\"stock_naval_models\":" << menu.size() << ",\"lines\":[";
    bool first_line = true;
    for (const Line& line : snapshot.lines) {
        if (static_cast<std::uint32_t>(line.handle) != 57 || !line.naval_work_known
            || !line.line_manufacturer_known || line.line_manufacturer_handle || !line.active_factories) continue;
        Variant from;
        if (!ordinary_variant(line, from)) return reject("active naval source model or original price unavailable");
        if (!first_line) out << ',';
        first_line = false;
        out << "{\"line_handle\":";
        handle(out, line.handle);
        out << ",\"variant_handle\":";
        handle(out, from.handle);
        out << ",\"priority\":" << line.priority << ",\"requested_dockyards\":" << line.requested_factories
            << ",\"active_dockyards\":" << line.active_factories << ",\"reserved_crew\":" << line.naval_reserved_manpower
            << ",\"produced_raw\":" << line.naval_produced_raw << ",\"unit_cost_raw\":" << line.naval_unit_cost_raw
            << ",\"source_base_cost_raw\":" << from.unit_cost << ",\"source_crew\":" << from.crew
            << ",\"amount\":" << line.naval_amount << ",\"equipment_type\":\"" << line.equipment_type_key
            << "\",\"candidates\":[";
        bool first_target = true;
        for (const Variant& to : menu) {
            if (from.handle == to.handle || from.definition != to.definition) continue;
            if (!first_target) out << ',';
            first_target = false;
            emit_quote(out, to, eligibility(line, from, to));
        }
        out << "]}";
    }
    NativeContext fresh;
    if (!read_context_by_index(snapshot.country, fresh) || !fresh.paused || fresh.played != snapshot.country
        || fresh.date_raw != snapshot.date_raw) return reject("production read lost exact paused country");
    out << "]}";
    return out.str();
}

const char* __cdecl retention_callback(Address base, const char* payload) {
    static thread_local std::string out;
    const std::string_view wire = payload ? payload : "";
    if (base != image) out = reject("image mismatch");
    else if (wire == "status") {
        out = "{\"ok\":true,\"operation\":\"native_production_naval_same_definition_v1\",\"menu_ready\":true}";
    } else if (wire.starts_with("list ") && wire.size() == 8
        && std::all_of(wire.begin()+5, wire.end(), [](char ch) {return ch >= 'A' && ch <= 'Z';})) {
        out = inspect(wire.substr(5));
    } else out = reject("requires stock candidate inspection list TAG");
    return out.c_str();
}

DWORD WINAPI initialize_retention(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge
        ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation"))
        : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)
        || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x11e6cb7, "48c7473800000000")
        || !pin(image, 0x11e6c53, "488bb788000000488b8ef0030000483988f003000075")
        || !pin(image, 0x19c2de0, "488b8188000000488b8868030000488bc248890ac3cccc")
        || !pin(image, 0xc2fe90, "8b8120040000c3cccccccccccccccccc48895c24184889")
        || !pin(image, 0xff39b0, "488b8988000000e904c2c3ffcccccccc40534883ec2048")
        || !pin(image, 0xc33e20, "40534883ec20488bd9488b89f0030000e83b180c")) return 13;
    return add(operation, retention_callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize_retention, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
