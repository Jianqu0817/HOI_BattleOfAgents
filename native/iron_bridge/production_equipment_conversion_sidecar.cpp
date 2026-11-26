#define IRON_PRODUCTION_DISCOVERY_V10 1
#define IRON_PRODUCTION_LIFECYCLE_VERSION 19
#include "production_lifecycle_sidecar.cpp"

#include <charconv>
#include <sstream>

namespace {
constexpr char conversion_operation[] = "native_production_equipment_conversion_v1";

struct StockSource {
    std::uint64_t handle{};
    std::int64_t stock_raw{};
    std::string definition;
    bool operator==(const StockSource&) const = default;
};

struct ConversionLine {
    Address pointer{};
    std::uint64_t handle{}, destination{}, manufacturer{};
    std::int64_t work_raw{};
    int priority{}, requested{}, active{};
    bool supported{}, converting{};
    std::string definition;
    std::vector<StockSource> sources;
    bool operator==(const ConversionLine&) const = default;
};

struct ConversionInventory {
    int date{}, actor{};
    bool menu{};
    Address idler{};
    std::vector<ConversionLine> rows;
    bool operator==(const ConversionInventory&) const = default;
};

bool conversion_menu() {
    using HasDlc = bool (__fastcall*)(unsigned int);
    return engine<HasDlc>(0x1b7b80)(4);
}

bool stock_source(const NativeContext& context, Address entry, std::uint64_t destination, StockSource& result) {
    Address variant{};
    std::uint64_t copied_destination{}, unused{};
    bool key_known{};
    if (!entry || !read(entry + 0x10, result.handle) || !read(entry + 0x18, copied_destination) ||
        copied_destination != destination || result.handle == destination ||
        !native_resolve(result.handle, variant) ||
        !read_variant(variant, result.handle, unused, key_known, result.definition) || !key_known)
        return false;
    using Stock = std::int64_t* (__fastcall*)(void*, std::int64_t*, void*);
    const auto stockpile = reinterpret_cast<void*>(context.manager + 0x200);
    return engine<Stock>(0x1094990)(stockpile, &result.stock_raw, reinterpret_cast<void*>(variant)) ==
        &result.stock_raw && result.stock_raw > 0;
}

bool conversion_inventory(std::string_view tag, ConversionInventory& result) {
    int actor{};
    NativeContext context;
    iron::production_lifecycle::Snapshot stock;
    if (!tag_index(tag, actor) || !read_context_by_index(actor, context) || !context.paused ||
        actor != context.played || !native_read(nullptr, tag, stock) || stock.date_raw != context.date_raw)
        return false;
    result = {context.date_raw, actor, conversion_menu(), context.idler, {}};
    result.rows.reserve(stock.lines.size());
    for (const auto& row : stock.lines) {
        ConversionLine line;
        line.pointer = row.pointer;
        line.handle = row.handle;
        line.destination = row.equipment_variant_handle;
        line.definition = row.equipment_type_key;
        line.priority = row.priority;
        line.requested = row.requested_factories;
        line.active = row.active_factories;
        if (static_cast<std::uint32_t>(row.handle) == 56) {
            unsigned char converting{};
            if (!read(row.pointer + 0xec, converting) || converting > 1 ||
                !read(row.pointer + 0x38, line.work_raw) || line.work_raw < 0 ||
                !read(row.pointer + 0x90, line.manufacturer))
                return false;
            line.converting = converting != 0;
            using CanType = bool (__fastcall*)(void*);
            const auto object = reinterpret_cast<void*>(row.pointer);
            line.supported = engine<CanType>(0x19c4480)(object);
            if (line.supported && result.menu && !line.manufacturer) {
                int count{}, cap{};
                Address data{};
                if (!read(row.pointer + 0x70, data) || !read(row.pointer + 0x78, cap) ||
                    !read(row.pointer + 0x7c, count) || count < 0 || cap < count || cap > 65536 || (count && !data))
                    return false;
                using First = void* (__fastcall*)(void*);
                const auto first = reinterpret_cast<Address>(engine<First>(0x19c3e30)(object));
                std::unordered_set<std::uint64_t> identities;
                for (int i = 0; i < count; ++i) {
                    Address entry{};
                    StockSource source;
                    if (!read(data + static_cast<Address>(i) * 8, entry) || (!i && first != entry) ||
                        !stock_source(context, entry, line.destination, source) ||
                        !identities.insert(source.handle).second)
                        return false;
                    line.sources.push_back(std::move(source));
                }
                if (!count && first) return false;
            }
        }
        result.rows.push_back(std::move(line));
    }
    return true;
}

std::string conversion_error(const char* error) {
    return "{\"ok\":false,\"operation\":\"" + std::string(conversion_operation) +
           "\",\"posted\":false,\"error\":\"" + error + "\"}";
}

const char* flag(bool value) { return value ? "true" : "false"; }

bool wire_handle(std::string_view digits, std::uint64_t& value, unsigned type) {
    if (!digits.starts_with("0x")) return false;
    digits.remove_prefix(2);
    const auto end = digits.data() + digits.size();
    const auto parsed = std::from_chars(digits.data(), end, value, 16);
    return parsed.ec == std::errc{} && parsed.ptr == end && (value >> 32) && static_cast<unsigned>(value) == type;
}

void handle_json(std::ostream& out, std::uint64_t handle) {
    if (handle) out << "\"0x" << std::hex << handle << std::dec << '"';
    else out << "null";
}

void sources_json(std::ostream& out, const std::vector<StockSource>& sources) {
    out << '[';
    for (std::size_t i = 0; i < sources.size(); ++i) {
        const auto& source = sources[i];
        if (i) out << ',';
        out << "{\"variant_handle\":";
        handle_json(out, source.handle);
        out << ",\"definition\":\"" << source.definition << "\",\"stock_raw\":" << source.stock_raw << '}';
    }
    out << ']';
}

std::string conversion_command(std::string_view request) {
    if (request == "status")
        return "{\"ok\":true,\"ready\":true,\"operation\":\"" + std::string(conversion_operation) +
            "\",\"normal_command_queue\":true,\"equipment_conversion_toggle\":true,\"military_no_mio_only\":true,"
            "\"ordered_original_stock_sources\":true,\"stockpile_menu_unlocked\":" +
            flag(conversion_menu()) + ",\"stock_scale\":100000}";
    std::istringstream input{std::string(request)};
    std::string verb, tag, extra;
    int date{};
    if (!(input >> verb >> tag >> date)) return conversion_error("expected a dated own production action");
    ConversionInventory snapshot;
    if (!conversion_inventory(tag, snapshot) || snapshot.date != date)
        return conversion_error("owned paused production inventory unavailable");
    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"" << conversion_operation << "\",\"country\":\"" << tag
        << "\",\"date_raw\":" << date;
    if (verb == "list" && !(input >> extra)) {
        out << ",\"paused\":true,\"played\":true,\"stockpile_menu_unlocked\":" << flag(snapshot.menu)
            << ",\"queue_count\":" << snapshot.rows.size() << ",\"lines\":[";
        for (std::size_t i = 0; i < snapshot.rows.size(); ++i) {
            const auto& row = snapshot.rows[i];
            if (i) out << ',';
            out << "{\"line_handle\":";
            handle_json(out, row.handle);
            out << ",\"variant_handle\":";
            handle_json(out, row.destination);
            out << ",\"manufacturer_handle\":";
            handle_json(out, row.manufacturer);
            out << ",\"definition\":\"" << row.definition << "\",\"priority\":" << row.priority
                << ",\"requested_factories\":" << row.requested << ",\"active_factories\":" << row.active
                << ",\"work_raw\":" << row.work_raw << ",\"type_supports_conversion\":" << flag(row.supported)
                << ",\"converting\":" << flag(row.converting) << ",\"sources\":";
            sources_json(out, row.sources);
            out << '}';
        }
        out << "]}";
        return out.str();
    }

    std::string handle_wire, destination_wire, source_wire;
    int count{}, priority{}, requested{}, active{}, before{}, desired{};
    std::int64_t amount{};
    std::uint64_t handle{}, destination{}, source{};
    const bool post = verb == "normalPost";
    if ((!post && verb != "build") || !snapshot.menu ||
        !(input >> count >> handle_wire >> destination_wire >> priority >> requested >> active >> before >> desired >>
          source_wire >> amount) || (input >> extra) ||
        !wire_handle(handle_wire, handle, 56) || !wire_handle(destination_wire, destination, 70) ||
        (source_wire != "-" && !wire_handle(source_wire, source, 70)) ||
        count < 1 || static_cast<std::size_t>(count) != snapshot.rows.size() ||
        priority < 0 || priority >= count || (before != 0 && before != 1) || desired != 1 - before)
        return conversion_error("select an existing no-MIO military line and its original DLC menu toggle");

    const auto& selected = snapshot.rows[static_cast<std::size_t>(priority)];
    const bool has_source = !selected.sources.empty();
    if (selected.handle != handle || selected.destination != destination || selected.requested != requested ||
        selected.active != active || selected.manufacturer || !selected.supported || selected.converting != (before != 0) ||
        (desired && (!has_source || source != selected.sources.front().handle ||
                     amount != selected.sources.front().stock_raw || amount <= 0)) ||
        (!desired && (source || amount != 0)))
        return conversion_error("frozen line, original ordered stock, or previous conversion toggle changed");

    using Alloc = void* (__fastcall*)(std::size_t);
    using Constructor = void* (__fastcall*)(void*, void*, unsigned char);
    using Destroy = void (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    void* command = engine<Alloc>(0x25a01dc)(0x38);
    if (!command) return conversion_error("stock conversion allocation failed");
    const auto built = engine<Constructor>(0x11d16c0)(
        command, reinterpret_cast<void*>(selected.pointer), static_cast<unsigned char>(desired));
    const auto destroy = engine<Destroy>(0xe220f0);
    Address vtable{};
    std::uint64_t copied{};
    unsigned char copied_toggle{};
    const auto address = reinterpret_cast<Address>(command);
    if (built != command || !read(address, vtable) || vtable != image + 0x2a10288 ||
        !read(address + 0x28, copied) || copied != handle ||
        !read(address + 0x30, copied_toggle) || copied_toggle != desired) {
        destroy(command, 1);
        return conversion_error("stock conversion constructor did not bind the exact line and toggle");
    }
    const bool can = engine<Can>(0x11f2cd0)(command, nullptr);
    ConversionInventory after_probe;
    const bool unchanged = conversion_inventory(tag, after_probe) && snapshot == after_probe;
    bool posted{}, accepted{};
    if (post && can && unchanged) {
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = engine<Queue>(0xb8e400)(reinterpret_cast<void*>(snapshot.idler));
        if (!queue) {
            destroy(command, 1);
            return conversion_error("normal command queue unavailable");
        }
        posted = true;
        accepted = engine<Post>(0x22c4250)(queue, command, 0);
    } else {
        destroy(command, 1);
    }
    out.str("");
    out << "{\"ok\":" << flag(can && unchanged && (!post || accepted))
        << ",\"operation\":\"" << conversion_operation << "\",\"country\":\"" << tag
        << "\",\"date_raw\":" << date << ",\"line_handle\":";
    handle_json(out, handle);
    out << ",\"variant_handle\":";
    handle_json(out, destination);
    out << ",\"first_source_handle\":";
    handle_json(out, source);
    out << ",\"first_source_stock_raw\":" << amount << ",\"enabled\":" << flag(desired != 0)
        << ",\"constructed_verified\":true,\"can_execute\":" << flag(can)
        << ",\"probe_snapshot_unchanged\":" << flag(unchanged) << ",\"posted\":" << flag(posted)
        << ",\"queue_accepted\":" << flag(accepted) << ",\"effect_verified\":false}";
    return out.str();
}

const char* __cdecl conversion_callback(Address base, const char* wire) {
    static thread_local std::string result;
    result = base == image ? conversion_command(wire ? wire : "") : conversion_error("image mismatch");
    return result.c_str();
}

DWORD WINAPI initialize_conversion(void*) {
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
    if (!pin(image, 0x11d16c0, "48895c241048894c2408574883ec30410fb6f848") ||
        !pin(image, 0x11f2cd0, "40534883ec20488d5928488bcbe8be9affff84c0") ||
        !pin(image, 0x11e6d50, "48895c2410574883ec30488bf94883c128833900") ||
        !pin(image, 0x19c4480, "488b91880000004885d274354883baf803000000") ||
        !pin(image, 0x19c3e30, "83797c00750333c0c3488b4170488b00c3cccccc") ||
        !pin(image, 0x1b7b80, "8b05125b220323c13bc10f94c0c3cccc890d025b") ||
        !pin(image, 0x1decca6, "b904000000e8d0ae3cfe84c00f849a000000488b") ||
        !pin(image, 0x1094990, "48895c241048896c24184889742420574883ec30") ||
        !pin(image, 0x19c43e2, "bae0370000488bcbe8611eb8004c8b86e0000000") ||
        !pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccc") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90") ||
        !pin(image, 0x2284870, "4883ec288b013d681200007624488b056cb32701") ||
        !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085"))
        return 13;
    return register_operation(conversion_operation, conversion_callback);
}
}

extern "C" BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize_conversion, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
