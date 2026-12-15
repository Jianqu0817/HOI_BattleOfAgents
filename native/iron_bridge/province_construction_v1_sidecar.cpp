#define IRON_LOGISTICS_V3_ENTRY ProvinceUnusedLogisticsEntry
#include "logistics_construction_v3_sidecar.cpp"
#undef IRON_LOGISTICS_V3_ENTRY

namespace {
#ifdef IRON_SUPPLY_NODE_CONSTRUCTION_V1
constexpr char province_op[] = "native_supply_node_construction_v1";
constexpr bool supply_only = true;
constexpr char build_template_key[] = "supply_node";
constexpr char building_ids[] = "[19646]";
#else
constexpr char province_op[] = "native_province_construction_v1";
constexpr bool supply_only = false;
constexpr char build_template_key[] = "";
constexpr char building_ids[] = "[22404,22405]";
#endif

bool stock_province_type(int id) {
    return supply_only ? id == 19646 : (id == 22404 || id == 22405);
}

std::string province_error(std::string_view error) {
    return "{\"ok\":false,\"operation\":\"" + std::string(province_op) +
           "\",\"posted\":false,\"effect_verified\":false,\"error\":\"" + std::string(error) + "\"}";
}

std::string province_command(std::string_view wire) {
    std::istringstream in{std::string(wire)};
    std::string verb, tag, extra;
    in >> verb;
    if (verb == "status" && !(in >> extra)) {
        std::ostringstream metadata;
        metadata << "{\"ok\":true,\"operation\":\"" << province_op
                 << "\",\"ready\":true,\"normal_command_queue\":true,\"province_enqueue\":true,"
                    "\"province_remove\":true,\"building_type_ids\":" << building_ids
                 << ",\"enqueue_step\":1,\"completed\":false";
        if (supply_only) metadata << ",\"new_supply_node_only\":true,\"building_script_key\":\"supply_node\"";
        metadata << '}';
        return metadata.str();
    }
    const iron::ConstructionAddApi api{{nullptr, native_read, nullptr}, native_add, native_catalog, native_targets};
    if (verb == "building_catalog" && !(in >> extra))
        return iron::construction_add_command(api, wire);

    if (!(in >> tag) || tag.size() != 3 ||
        !std::all_of(tag.begin(), tag.end(), [](char c) { return c >= 'A' && c <= 'Z'; }))
        return province_error("invalid country tag");

    int date{};
    RailwaySnapshot before;
    if (!(in >> date) || !rail_snapshot(tag, before) || before.queue.date_raw != date)
        return province_error("complete paused played queue or frozen date unavailable");
    if (verb == "list" && !(in >> extra)) {
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"" << province_op << "\",\"country\":\"" << tag
            << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"mixed\":"
            << iron::construction_add_command(api, "line_targets " + tag) << ",\"railway\":"
            << railway_operation("railway_targets " + tag) << '}';
        return out.str();
    }

    const bool add = verb == "province_enqueue_build" || verb == "province_enqueue_post";
    const bool remove = verb == "province_remove_build" || verb == "province_remove_post";
    const bool post = verb.ends_with("_post");
    if (!add && !remove) return province_error("unsupported province construction command");
    int count{}, province{}, building{}, amount{}, line_amount{};
    std::int64_t target_amount{};
    if (!(in >> count >> province >> building >> target_amount >> amount) || count < 0 ||
        static_cast<std::size_t>(count) != before.queue.lines.size() || target_amount < 0 ||
        !stock_province_type(building) || !own_province(province, before.queue.country))
        return province_error("requires matching own controlled province and supported building type");
    std::string handle_text;
    std::uint64_t handle{};
    if (remove) {
        if (!(in >> handle_text >> line_amount) || line_amount <= 0 || amount <= 0 || amount > line_amount)
            return province_error("remove requires a typed line and positive amount no greater than its quantity");
        std::string_view value(handle_text);
        if (value.starts_with("0x")) value.remove_prefix(2);
        const auto parsed = std::from_chars(value.data(), value.data() + value.size(), handle, 16);
        if (parsed.ec != std::errc{} || parsed.ptr != value.data() + value.size() || (handle >> 32) == 0)
            return province_error("invalid typed province construction handle");
    } else if (amount != 1) {
        return province_error("enqueue is one level at a time");
    }
    if (in >> extra) return province_error("unexpected arguments");
    if (supply_only && (add ? target_amount != 0 : (target_amount != 1 || line_amount != 1 || amount != 1)))
        return province_error("new supply node requires an empty target or the exact one-level queued line");

    std::vector<iron::ConstructionLineTarget> targets;
    std::string error;
    if (!native_targets(nullptr, before.queue, targets, error) ||
        iron::construction_target_amount(targets, province, building) != target_amount)
        return province_error("complete target quantity changed");

    bool probe{};
    auto unchanged = [&] {
        RailwaySnapshot after;
        probe = rail_snapshot(tag, after) && after.seal == before.seal && own_province(province, before.queue.country);
        return probe;
    };
    bool constructed{}, can{}, posted{}, accepted{};
    if (add) {
        iron::ConstructionAddResult result;
        const iron::ConstructionAddRequest request{province, building, amount, count, target_amount};
        native_add_guarded(before.queue, request, post, result, unchanged, build_template_key);
        if (!result.error.empty() && !result.constructed_verified) return province_error(result.error);
        constructed = result.constructed_verified && result.reference_verified && result.target_identity_verified;
        can = result.can_execute;
        posted = result.posted;
        accepted = result.queue_accepted;
        error = result.error;
    } else {
        const auto target = std::find_if(targets.begin(), targets.end(), [&](const auto& r) {
            return r.handle == handle && r.location_kind == "province" && r.location_id == province &&
                   r.building_type_id == building && r.slot_id == 0 && r.amount_raw == line_amount;
        });
        const auto line = std::find_if(before.queue.lines.begin(), before.queue.lines.end(), [&](const auto& r) {
            return r.handle == handle && r.kind == iron::GeneralLineKind::building && r.amount_raw == line_amount;
        });
        if (target == targets.end() || line == before.queue.lines.end())
            return province_error("province line identity or quantity changed");
        using Alloc = void* (__fastcall*)(std::size_t);
        using Ctor = void* (__fastcall*)(void*, void*, int);
        using Can = bool (__fastcall*)(void*, void*);
        using Destroy = void (__fastcall*)(void*, unsigned);
        auto* command = reinterpret_cast<Alloc>(image + 0x25a01dc)(0x38);
        if (!command) return province_error("remove allocation failed");
        const auto returned = reinterpret_cast<Ctor>(image + 0x11d00f0)(command, reinterpret_cast<void*>(line->pointer), amount);
        const auto address = reinterpret_cast<A>(command);
        const auto destroy = reinterpret_cast<Destroy>(image + 0xe220f0);
        A vtable{};
        std::uint64_t copied{};
        int copied_amount{};
        constructed = returned == command && read(address, vtable) && vtable == image + 0x2a10c48 &&
                      read(address + 0x28, copied) && copied == handle &&
                      read(address + 0x30, copied_amount) && copied_amount == amount;
        if (!constructed) {
            destroy(command, 1);
            return province_error("normal remove constructor identity mismatch");
        }
        can = reinterpret_cast<Can>(image + 0x11f17c0)(command, nullptr);
        unchanged();
        if (can && probe && post) {
            A idler{};
            using GetQueue = void* (__fastcall*)(void*);
            using Post = bool (__fastcall*)(void*, void*, unsigned char);
            auto* queue = read(image + 0x33ddb10, idler) && idler ?
                reinterpret_cast<GetQueue>(image + 0xb8e400)(reinterpret_cast<void*>(idler)) : nullptr;
            if (!queue) {
                destroy(command, 1);
                return province_error("normal command queue unavailable");
            }
            posted = true;
            accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
        } else {
            destroy(command, 1);
        }
    }

    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":" << (constructed && can && probe && (post ? posted && accepted : !posted))
        << ",\"operation\":\"" << province_op << "\",\"country\":\"" << tag << "\",\"date_raw\":" << date
        << ",\"before_queue_count\":" << count << ",\"province_id\":" << province << ",\"building_type_id\":" << building
        << ",\"expected_target_amount_raw\":" << target_amount << ",\"amount\":" << amount
        << ",\"constructed_verified\":" << constructed << ",\"can_execute\":" << can
        << ",\"probe_snapshot_unchanged\":" << probe << ",\"posted\":" << posted << ",\"queue_accepted\":" << accepted
        << ",\"effect_verified\":false,\"readback_required\":" << posted;
    if (remove) out << ",\"line_handle\":\"0x" << std::hex << handle << std::dec << "\",\"expected_line_amount_raw\":" << line_amount;
    if (!error.empty()) out << ",\"error\":\"" << error << '"';
    out << '}';
    return out.str();
}

const char* __cdecl province_v1_callback(A base, const char* payload) {
    static thread_local std::string result;
    result = base == image ? province_command(payload ? payload : "") : province_error("image mismatch");
    return result.c_str();
}

DWORD WINAPI province_v1_initialize(void*) {
    image = reinterpret_cast<A>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto reg = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!reg) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) ||
        iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    if (!iron::sidecar::pin(image, 0x145b650, "40534883ec30c74108ffffffff488d05cc305901") ||
        !iron::sidecar::pin(image, 0x11632b0, "40534883ec204c8b81e0010000488bda488b89d8010000e8") ||
        !iron::sidecar::pin(image, 0x11cc8c0, "c6410800488d05bd428401") ||
        !iron::sidecar::pin(image, 0x11ecdb0, "48895c241048896c2418") ||
        !iron::sidecar::pin(image, 0x11d00f0, "48895c241048894c2408574883ec30418bf8") ||
        !iron::sidecar::pin(image, 0x11f17c0, "4883ec284883c128e863b0ffff84c00f95c0") ||
        !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d681200007624") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
        !iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901") ||
        !iron::sidecar::pin(image, 0xe22120, "40534883ec20488d0573d397") ||
        !iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430") ||
        (supply_only && !iron::sidecar::pin(image, 0x2541070, "8b4908e958dcffff"))) return 13;
    return reg(province_op, province_v1_callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, province_v1_initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
