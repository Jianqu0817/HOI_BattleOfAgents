#define IRON_PRODUCTION_DISCOVERY_V10 1
#define IRON_PRODUCTION_LIFECYCLE_VERSION 19
#include "production_lifecycle_sidecar.cpp"

#include <charconv>
#include <climits>
#include <sstream>

namespace {
constexpr char amount_operation[] = "native_production_naval_amount_v1";

struct AmountRow {
    Address pointer{};
    std::uint64_t line{}, model{}, mio{};
    std::int64_t work{}, cost{}, speed{};
    int priority{}, requested{}, active{}, crew{}, amount{};
    bool ordinary_naval{}, manufacturer_known{};
    bool operator==(const AmountRow&) const = default;
};

struct AmountInventory {
    int actor{}, date{};
    Address idler{};
    std::vector<AmountRow> rows;
    bool operator==(const AmountInventory&) const = default;
};

bool amount_inventory(std::string_view tag, AmountInventory& result) {
    int actor{};
    NativeContext context;
    iron::production_lifecycle::Snapshot stock;
    if (!tag_index(tag, actor) || !read_context_by_index(actor, context) || !context.paused ||
        actor != context.played || !native_read(nullptr, tag, stock) || stock.date_raw != context.date_raw)
        return false;
    result = {actor, context.date_raw, context.idler, {}};
    result.rows.reserve(stock.lines.size());
    for (const auto& row : stock.lines) {
        AmountRow line;
        line.pointer = row.pointer;
        line.line = row.handle;
        line.model = row.equipment_variant_handle;
        line.priority = row.priority;
        line.requested = row.requested_factories;
        line.active = row.active_factories;
        if (static_cast<std::uint32_t>(row.handle) == 57) {
            Address variant{};
            std::string category;
            if (!row.naval_work_known || !native_resolve(line.model, variant) ||
                !read_factory_category(variant, category)) return false;
            line.ordinary_naval = category == "naval";
            line.manufacturer_known = row.line_manufacturer_known;
            line.mio = row.line_manufacturer_handle;
            line.work = row.naval_produced_raw;
            line.cost = row.naval_unit_cost_raw;
            line.speed = row.naval_speed_raw;
            line.crew = row.naval_reserved_manpower;
            line.amount = row.naval_amount;
        }
        result.rows.push_back(line);
    }
    return true;
}

std::string amount_error(const char* detail) {
    return "{\"ok\":false,\"operation\":\"" + std::string(amount_operation) +
           "\",\"posted\":false,\"error\":\"" + detail + "\"}";
}

bool typed_handle(std::string_view wire, std::uint64_t& value, unsigned type) {
    if (!wire.starts_with("0x")) return false;
    wire.remove_prefix(2);
    const auto end = wire.data() + wire.size();
    const auto parsed = std::from_chars(wire.data(), end, value, 16);
    return parsed.ec == std::errc{} && parsed.ptr == end && (value >> 32) && static_cast<unsigned>(value) == type;
}

void write_amount_handle(std::ostream& out, std::uint64_t handle) {
    if (handle) out << "\"0x" << std::hex << handle << std::dec << '"';
    else out << "null";
}

bool single_amount_click(int before, int after) {
    return (before == -1 && after == 1) ||
        (before == 1 && after == -1) ||
        (before > 0 && before < INT_MAX && after == before + 1) ||
        (before > 1 && after == before - 1);
}

std::string amount_command(std::string_view request) {
    if (request == "status")
        return R"({"ok":true,"ready":true,"operation":"native_production_naval_amount_v1","normal_command_queue":true,"naval_amount_set":true,"ordinary_no_mio_naval_only":true,"one_stock_click":true,"unlimited_sentinel":-1,"cancel_line":false})";

    std::istringstream input{std::string(request)};
    std::string verb, tag, extra;
    int date{};
    if (!(input >> verb >> tag >> date)) return amount_error("expected a dated own ordinary naval production action");
    AmountInventory inventory;
    if (!amount_inventory(tag, inventory) || inventory.date != date)
        return amount_error("owned paused production inventory unavailable");

    std::ostringstream out;
    out << std::boolalpha;
    if (verb == "list" && !(input >> extra)) {
        out << "{\"ok\":true,\"operation\":\"" << amount_operation << "\",\"country\":\"" << tag
            << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"queue_count\":" << inventory.rows.size()
            << ",\"lines\":[";
        for (std::size_t i = 0; i < inventory.rows.size(); ++i) {
            const auto& row = inventory.rows[i];
            if (i) out << ',';
            out << "{\"line_handle\":";
            write_amount_handle(out, row.line);
            out << ",\"variant_handle\":";
            write_amount_handle(out, row.model);
            out << ",\"priority\":" << row.priority << ",\"requested_factories\":" << row.requested
                << ",\"active_factories\":" << row.active << ",\"naval\":";
            if (!row.ordinary_naval) {
                out << "null}";
                continue;
            }
            out << "{\"manufacturer_known\":" << row.manufacturer_known << ",\"manufacturer_handle\":";
            write_amount_handle(out, row.mio);
            out << ",\"work_raw\":" << row.work << ",\"unit_cost_raw\":" << row.cost << ",\"speed_raw\":" << row.speed
                << ",\"reserved_crew\":" << row.crew << ",\"amount\":" << row.amount << "}}";
        }
        out << "]}";
        return out.str();
    }

    std::string line_wire, model_wire;
    std::uint64_t handle{}, model{};
    int count{}, priority{}, requested{}, active{}, old{}, after{}, crew{};
    std::int64_t work{}, cost{};
    const bool post = verb == "normalPost";
    if ((!post && verb != "build") ||
        !(input >> count >> line_wire >> model_wire >> priority >> requested >> active >> work >> cost >> crew >> old >> after) ||
        (input >> extra) || !typed_handle(line_wire, handle, 57) || !typed_handle(model_wire, model, 70) ||
        count < 1 || static_cast<std::size_t>(count) != inventory.rows.size() || priority < 0 || priority >= count ||
        !single_amount_click(old, after))
        return amount_error("ordinary naval limit requires one stock plus/minus step, never cancelling an order");

    const auto& selected = inventory.rows[static_cast<std::size_t>(priority)];
    if (selected.line != handle || selected.model != model || !selected.ordinary_naval ||
        !selected.manufacturer_known || selected.mio || selected.requested != requested || selected.active != active ||
        selected.work != work || selected.cost != cost || selected.crew != crew || selected.amount != old)
        return amount_error("frozen own ordinary naval queue, investment or remaining count changed");

    using Alloc = void* (__fastcall*)(std::size_t);
    using Constructor = void* (__fastcall*)(void*, void*, int);
    using Destroy = void (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    void* command = engine<Alloc>(0x25a01dc)(0x38);
    if (!command) return amount_error("original naval limit allocation failed");
    const auto built = engine<Constructor>(0x11d1470)(command, reinterpret_cast<void*>(selected.pointer), after);
    const auto destroy = engine<Destroy>(0xe220f0);
    const auto pointer = reinterpret_cast<Address>(command);
    Address vtable{};
    std::uint64_t copied_line{};
    int copied_amount{};
    if (built != command || !read(pointer, vtable) || vtable != image + 0x2a11488 ||
        !read(pointer + 0x28, copied_line) || copied_line != handle ||
        !read(pointer + 0x30, copied_amount) || copied_amount != after) {
        destroy(command, 1);
        return amount_error("original amount constructor did not bind the exact line and remaining count");
    }

    const bool can = engine<Can>(0x11f2c00)(command, nullptr);
    AmountInventory second;
    const bool unchanged = amount_inventory(tag, second) && inventory == second;
    bool posted{}, accepted{};
    if (post && can && unchanged) {
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = engine<Queue>(0xb8e400)(reinterpret_cast<void*>(inventory.idler));
        if (!queue) {
            destroy(command, 1);
            return amount_error("normal command queue unavailable");
        }
        posted = true;
        accepted = engine<Post>(0x22c4250)(queue, command, 0);
    } else {
        destroy(command, 1);
    }
    out << "{\"ok\":" << (can && unchanged && (!post || accepted))
        << ",\"operation\":\"" << amount_operation << "\",\"country\":\"" << tag
        << "\",\"date_raw\":" << date << ",\"line_handle\":";
    write_amount_handle(out, handle);
    out << ",\"variant_handle\":";
    write_amount_handle(out, model);
    out << ",\"amount_before\":" << old << ",\"amount_after\":" << after
        << ",\"work_raw\":" << work << ",\"reserved_crew\":" << crew
        << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"probe_snapshot_unchanged\":" << unchanged
        << ",\"posted\":" << posted << ",\"queue_accepted\":" << accepted << ",\"effect_verified\":false}";
    return out.str();
}

const char* __cdecl amount_callback(Address base, const char* wire) {
    static thread_local std::string result;
    result = base == image ? amount_command(wire ? wire : "") : amount_error("image mismatch");
    return result.c_str();
}

DWORD WINAPI initialize_amount(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto register_operation = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!register_operation) return 11;
    wchar_t executable[32768]{};
    if (!GetModuleFileNameW(nullptr, executable, 32768) ||
        iron::sidecar::hash_file(executable) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")
        return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x11d1470, "48895c241048894c2408574883ec30418bf8488b") ||
        !pin(image, 0x11f2c00, "4883ec28837930ff7c134883c128e8cd9dffff84") ||
        !pin(image, 0x11e6b10, "48895c24104889742418574883ec20488d592833") ||
        !pin(image, 0x11ec9e0, "40534883ec30488bd9e872c215018b0b84c0742b") ||
        !pin(image, 0x1550350, "488b0189514848ffa0a0000000cccccc48895c24") ||
        !pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccc") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90") ||
        !pin(image, 0x2284870, "4883ec288b013d681200007624488b056cb32701") ||
        !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085"))
        return 13;
    return register_operation(amount_operation, amount_callback);
}
}

extern "C" BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize_amount, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
