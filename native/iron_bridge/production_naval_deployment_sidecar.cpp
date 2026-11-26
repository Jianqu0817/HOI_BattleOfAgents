#define DllMain UnusedNavalAmountEntry
#include "production_naval_amount_sidecar.cpp"
#undef DllMain

namespace {
constexpr char deployment_operation[] = "native_production_naval_deployment_v1";

struct DeploymentRow {
    int province{};
    std::uint64_t fleet{}, theater{};
    bool operator==(const DeploymentRow&) const = default;
};

struct Port {
    int id{};
    Address address{};
    bool operator==(const Port&) const = default;
};

struct DeploymentState {
    AmountInventory production;
    std::vector<DeploymentRow> targets;
    std::vector<Port> ports;
};

bool has_vtable(Address pointer, Address type) {
    Address actual{};
    return pointer && read(pointer, actual) && actual == image + type;
}

Address controlled_port(const NativeContext& context, int id, Address expected) {
    Address data{}, province{}, state{};
    int count{}, actual{}, controller{}, owner{};
    if (id <= 0 || !read(context.game_state + 0x2b0, data) || !data ||
        !read(context.game_state + 0x2bc, count) || count < 1 || count > 100000 || id >= count ||
        !read(data + static_cast<Address>(id) * 8, province) || !has_vtable(province, 0x29ee358) ||
        !read(province + 0xa4, actual) || actual != id ||
        !read(province + 0x188, controller) || controller != context.country_index ||
        !read(province + 0xc0, state) || !has_vtable(state, 0x29b4d58) ||
        !read(state + 0xc8, owner) || owner != context.country_index ||
        !read(state + 0xcc, controller) || controller != context.country_index)
        return 0;
    using GetPort = void* (__fastcall*)(void*);
    using Gate = bool (__fastcall*)(void*, const void*);
    const auto port = reinterpret_cast<Address>(engine<GetPort>(0xeedae0)(reinterpret_cast<void*>(province)));
    if (port != expected || !has_vtable(port, 0x29ef8b0) ||
        !read(port + 0x10, actual) || actual != id ||
        !engine<Gate>(0xf1c4d0)(reinterpret_cast<void*>(port), reinterpret_cast<void*>(context.country + 8)))
        return 0;
    return port;
}

bool deployment_state(std::string_view tag, DeploymentState& result) {
    NativeContext context;
    if (!amount_inventory(tag, result.production) ||
        !read_context_by_index(result.production.actor, context) || !context.paused ||
        context.played != result.production.actor || context.date_raw != result.production.date)
        return false;

    result.targets.clear();
    for (const auto& line : result.production.rows) {
        DeploymentRow deployment;
        if (line.ordinary_naval) {
            Address target{};
            int owner{};
            if (!read(line.pointer + 0x110, target) || !has_vtable(target, 0x29dc4a8) ||
                !read(target + 8, owner) || owner != result.production.actor ||
                !read(target + 0xc, deployment.fleet) || !read(target + 0x14, deployment.theater) ||
                !read(target + 0x1c, deployment.province) || deployment.province < 0)
                return false;
        }
        result.targets.push_back(deployment);
    }

    using Navy = void* (__fastcall*)(void*);
    using Lookup = void* (__fastcall*)(void*, int);
    const auto navy = reinterpret_cast<Address>(engine<Navy>(0x741540)(reinterpret_cast<void*>(context.country)));
    Address ports{};
    int size{}, capacity{};
    if (!has_vtable(navy, 0x29ef950) || !read(navy + 0x18, ports) ||
        !read(navy + 0x20, capacity) || !read(navy + 0x24, size) ||
        size < 0 || capacity < size || capacity > 4096 || (size && !ports))
        return false;
    result.ports.clear();
    for (int i = 0; i < size; ++i) {
        Address pointer{};
        int id{};
        if (!read(ports + static_cast<Address>(i) * 8, pointer) || !has_vtable(pointer, 0x29ef8b0) ||
            !read(pointer + 0x10, id) || id <= 0)
            return false;
        if (!controlled_port(context, id, pointer)) continue;
        if (engine<Lookup>(0xf12be0)(reinterpret_cast<void*>(navy), id) != reinterpret_cast<void*>(pointer))
            return false;
        result.ports.push_back({id, pointer});
    }
    std::sort(result.ports.begin(), result.ports.end(), [](const Port& a, const Port& b) { return a.id < b.id; });
    return std::adjacent_find(result.ports.begin(), result.ports.end(),
        [](const Port& a, const Port& b) { return a.id == b.id; }) == result.ports.end();
}

bool unchanged_deployment(const DeploymentState& a, const DeploymentState& b) {
    return a.production == b.production && a.targets == b.targets && a.ports == b.ports;
}

std::string deployment_error(const char* detail) {
    return "{\"ok\":false,\"operation\":\"" + std::string(deployment_operation) +
           "\",\"posted\":false,\"error\":\"" + detail + "\"}";
}

std::string deployment_command(std::string_view request) {
    if (request == "status")
        return R"({"ok":true,"ready":true,"operation":"native_production_naval_deployment_v1","normal_command_queue":true,"naval_deployment_port":true,"ordinary_no_mio_naval_only":true,"own_ports_only":true,"automatic_reset":false})";

    std::istringstream input{std::string(request)};
    std::string verb, tag, extra;
    int date{};
    if (!(input >> verb >> tag >> date)) return deployment_error("expected a dated owned naval production target");
    DeploymentState state;
    if (!deployment_state(tag, state) || state.production.date != date)
        return deployment_error("owned paused naval production or port inventory unavailable");
    std::ostringstream out;
    out << std::boolalpha;
    if (verb == "list" && !(input >> extra)) {
        out << "{\"ok\":true,\"operation\":\"" << deployment_operation << "\",\"country\":\"" << tag
            << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"queue_count\":" << state.production.rows.size()
            << ",\"ports\":[";
        for (std::size_t i = 0; i < state.ports.size(); ++i) {
            if (i) out << ',';
            out << state.ports[i].id;
        }
        out << "],\"lines\":[";
        for (std::size_t i = 0; i < state.production.rows.size(); ++i) {
            const auto& row = state.production.rows[i];
            const auto& target = state.targets[i];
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
                << ",\"reserved_crew\":" << row.crew << ",\"amount\":" << row.amount
                << ",\"base_province\":" << target.province << ",\"formation_target\":";
            out << (target.fleet || target.theater) << "}}";
        }
        out << "]}";
        return out.str();
    }

    std::string line_wire, model_wire;
    std::uint64_t handle{}, model{};
    int count{}, priority{}, old{}, target{}, crew{};
    std::int64_t work{};
    const bool post = verb == "normalPost";
    if ((!post && verb != "build") ||
        !(input >> count >> line_wire >> model_wire >> priority >> work >> crew >> old >> target) ||
        (input >> extra) || !typed_handle(line_wire, handle, 57) || !typed_handle(model_wire, model, 70) ||
        count < 1 || static_cast<std::size_t>(count) != state.production.rows.size() ||
        priority < 0 || priority >= count || old < 0 || target <= 0 || target == old)
        return deployment_error("choose another real owned port; automatic reset is unavailable");
    const auto& line = state.production.rows[static_cast<std::size_t>(priority)];
    const auto& deployment = state.targets[static_cast<std::size_t>(priority)];
    const auto find_port = [&](int id) {
        return std::find_if(state.ports.begin(), state.ports.end(), [id](const Port& p) { return p.id == id; });
    };
    const auto port = find_port(target);
    if (line.line != handle || line.model != model || !line.ordinary_naval || !line.active ||
        !line.manufacturer_known || line.mio || crew <= 0 || line.crew != crew || line.work != work ||
        deployment.fleet || deployment.theater || deployment.province != old ||
        (old && find_port(old) == state.ports.end()) || port == state.ports.end())
        return deployment_error("frozen own active ship line or original controlled port changed");

    using Alloc = void* (__fastcall*)(std::size_t);
    using Ctor = void* (__fastcall*)(void*, void*, void*);
    using Destroy = void (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    void* command = engine<Alloc>(0x25a01dc)(0x48);
    if (!command) return deployment_error("original deployment command allocation failed");
    const auto constructed = engine<Ctor>(0x11d0e00)(
        command, reinterpret_cast<void*>(line.pointer), reinterpret_cast<void*>(port->address));
    const auto destroy = engine<Destroy>(0xe220c0);
    const auto address = reinterpret_cast<Address>(command);
    int copied_port{};
    std::uint64_t copied_line{}, fleet{}, theater{};
    if (constructed != command || !has_vtable(address, 0x2a10648) ||
        !read(address + 0x28, copied_line) || copied_line != handle ||
        !read(address + 0x30, fleet) || fleet || !read(address + 0x38, theater) || theater ||
        !read(address + 0x40, copied_port) || copied_port != target) {
        destroy(command, 1);
        return deployment_error("original constructor did not bind the exact line and real port");
    }
    const bool can = engine<Can>(0x11f29d0)(command, nullptr);
    DeploymentState snapshot;
    const bool unchanged = deployment_state(tag, snapshot) && unchanged_deployment(state, snapshot);
    bool posted{}, accepted{};
    if (post && can && unchanged) {
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = engine<Queue>(0xb8e400)(reinterpret_cast<void*>(state.production.idler));
        if (!queue) {
            destroy(command, 1);
            return deployment_error("normal command queue unavailable");
        }
        posted = true;
        accepted = engine<Post>(0x22c4250)(queue, command, 0);
    } else {
        destroy(command, 1);
    }
    out << "{\"ok\":" << (can && unchanged && (!post || accepted))
        << ",\"operation\":\"" << deployment_operation << "\",\"country\":\"" << tag
        << "\",\"date_raw\":" << date << ",\"line_handle\":";
    write_amount_handle(out, handle);
    out << ",\"variant_handle\":";
    write_amount_handle(out, model);
    out << ",\"before_province_id\":" << old << ",\"province_id\":" << target
        << ",\"work_raw\":" << work << ",\"reserved_crew\":" << crew
        << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"probe_snapshot_unchanged\":" << unchanged
        << ",\"posted\":" << posted << ",\"queue_accepted\":" << accepted << ",\"effect_verified\":false}";
    return out.str();
}

const char* __cdecl deployment_callback(Address base, const char* wire) {
    static thread_local std::string result;
    result = base == image ? deployment_command(wire ? wire : "") : deployment_error("image mismatch");
    return result.c_str();
}

DWORD WINAPI initialize_deployment(void*) {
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
    if (!pin(image, 0x741540, "48895c2408574883ec30803dc0e0f40200488bf9") ||
        !pin(image, 0xf12be0, "4c8b49608bc2c1e810448bc233c248c744240800") ||
        !pin(image, 0xeedae0, "4883ec38803d261b7a020048897c2430488bf90f") ||
        !pin(image, 0xf1c4d0, "48895c2418564883ec30803d3031770200488bda") ||
        !pin(image, 0x11d0e00, "48895c241848894c2408574883ec30498bf8488b") ||
        !pin(image, 0x11f29d0, "48895c2408574883ec20488bf94883c128e86a9f") ||
        !pin(image, 0x11e6410, "48895c240848896c241048897424185741564157") ||
        !pin(image, 0xd751e0, "8b421089411c488b05b36067024889410c488b05") ||
        !pin(image, 0xe220c0, "40534883ec20488d05d3d39701488bd9488901f6") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccc") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90") ||
        !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085"))
        return 13;
    return register_operation(deployment_operation, deployment_callback);
}
}

extern "C" BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize_deployment, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
