#define DllMain UnusedSingleAreaDefenseEntry
#include "army_area_defense_sidecar.cpp"
#undef DllMain

namespace {
constexpr char two_operation[] = "native_army_area_defense_two_v1";
constexpr char two_scope[] = "played_own_independent_army_two_owned_states";

std::string two_error(const char* reason) {
    return "{\"ok\":false,\"operation\":\"" + std::string(two_operation) +
        "\",\"posted\":false,\"error\":\"" + reason + "\"}";
}

bool stationary_members(const Context& ctx, const iron::NativeHierarchyGroup& group) {
    using Controllable = bool (__fastcall*)(void*);
    const auto& units = ctx.hierarchy.membership.units;
    for (const auto member : group.member_handles) {
        const auto unit = std::find_if(units.begin(), units.end(), [&](const auto& row) { return row.handle == member; });
        int path{}, battle{};
        unsigned kind{};
        if (unit == units.end() || unit->army_handle != group.handle ||
            !read(unit->pointer + 8, kind) || (kind != 0 && kind != 13) ||
            !read(unit->pointer + 0x20c, path) || path || !read(unit->pointer + 0x1b4, battle) || battle ||
            !engine<Controllable>(0xc56f50)(reinterpret_cast<void*>(unit->pointer)))
            return false;
    }
    return !group.member_handles.empty();
}

void two_header(std::ostream& out, std::string_view country, int date) {
    out << "{\"ok\":true,\"operation\":\"" << two_operation << "\",\"scope\":\"" << two_scope
        << "\",\"country\":\"" << country << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true";
}

bool exact_extend(Address command, int order_id, int new_state, unsigned settings, Handle group) {
    Address type{};
    Handle actor{};
    int order{};
    unsigned short mode{};
    unsigned actual_settings{};
    std::vector<int> states;
    return read(command, type) && type == image + 0x2a861e0 &&
        read(command + 0x28, actor) && actor == group &&
        read(command + 0x30, order) && order == order_id &&
        vector_at(command + 0x38, states, 1) && states == std::vector<int>{new_state} &&
        read(command + 0x50, mode) && mode == 0x100 &&
        read(command + 0x54, actual_settings) && actual_settings == settings;
}

std::string two_command(std::string_view wire) {
    if (wire == "status")
        return R"({"ok":true,"ready":true,"operation":"native_army_area_defense_two_v1","normal_command_queue":true,"army_area_defense_extend":true,"army_area_defense_cancel_two":true,"existing_single_order_extension":true,"maximum_states":2})";

    std::istringstream input{std::string(wire)};
    std::string verb, country, action, group_text, members_text, extra;
    int date{}, order_id{}, first_state{}, second_state{};
    unsigned settings{};
    Handle id{};
    std::vector<Handle> members;
    if (!(input >> verb >> country >> date)) return two_error("expected a dated owned army action");
    Context ctx;
    std::vector<int> owned;
    if (!context(country, ctx) || date != ctx.hierarchy.membership.date_raw || !owned_states(ctx, owned))
        return two_error("current paused own military and state inventory unavailable");

    std::ostringstream out;
    out << std::boolalpha;
    two_header(out, country, date);
    if (verb == "list" && !(input >> extra)) {
        out << ",\"owned_state_ids\":[";
        for (std::size_t index = 0; index < owned.size(); ++index) {
            if (index) out << ',';
            out << owned[index];
        }
        out << "],\"groups\":[";
        bool first = true;
        for (const auto& group : ctx.hierarchy.groups) {
            if (!ordinary_army(group)) continue;
            Snapshot observed;
            if (!snapshot(ctx, group, 0, observed)) return two_error("full current ordinary army inventory unavailable");
            if (!first) out << ',';
            first = false;
            out << '{';
            emit_snapshot(out, group, observed, false);
            out << '}';
        }
        if (!stable_clock(ctx)) return two_error("frozen army date or controller changed");
        out << "]}";
        return out.str();
    }

    const bool post = verb == "normalPost";
    if ((!post && verb != "build") || !(input >> action >> group_text >> order_id >> first_state >> second_state >>
        settings >> members_text) || (input >> extra) || (action != "extend" && action != "cancel_two") ||
        !handle(group_text, id, 53) || order_id <= 0 || first_state == second_state ||
        !std::binary_search(owned.begin(), owned.end(), first_state) ||
        !std::binary_search(owned.begin(), owned.end(), second_state) ||
        (settings & ~settings_bits) || !parse_members(members_text, members) || members.empty())
        return two_error("select the exact existing plan, two distinct owned states and frozen members");

    const bool cancel = action == "cancel_two";
    std::vector<int> expected{first_state};
    if (cancel) {
        if (first_state >= second_state) return two_error("two-state cancellation requires the canonical state pair");
        expected.push_back(second_state);
    }
    const auto group = std::find_if(ctx.hierarchy.groups.begin(), ctx.hierarchy.groups.end(),
        [id](const auto& row) { return row.handle == id; });
    Snapshot prior;
    if (group == ctx.hierarchy.groups.end() || !ordinary_army(*group) ||
        !snapshot(ctx, *group, 0, prior) || prior.plan.id != order_id || prior.plan.states != expected ||
        prior.plan.settings != settings || prior.plan.executing || prior.members != members ||
        prior.plan.assigned_members != members || prior.exercise || prior.transport || prior.other_orders ||
        !stationary_members(ctx, *group))
        return two_error("plan, full membership, states, or idle physical assignment changed");

    using Allocate = void* (__fastcall*)(std::size_t);
    using Edit = void* (__fastcall*)(void*, void*, int, int, unsigned);
    using Delete = void* (__fastcall*)(void*, void*, int);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    const auto command = engine<Allocate>(0x25a01dc)(cancel ? 0x38 : 0x58);
    if (!command) return two_error("stock area-defense allocation failed");
    const auto army = reinterpret_cast<void*>(group->pointer);
    const auto built = cancel ? engine<Delete>(0x18c89d0)(command, army, order_id)
                              : engine<Edit>(0x18c7120)(command, army, order_id, second_state, settings);
    const auto destroy = engine<Destroy>(cancel ? 0xe220f0 : 0x18cc640);
    const auto address = reinterpret_cast<Address>(command);
    const bool exact = built == command &&
        (cancel ? matches_cancel_command(address, order_id, id)
                : exact_extend(address, order_id, second_state, settings, id));
    if (!exact) {
        destroy(command, 1);
        return two_error("original command failed to bind the exact existing order");
    }
    const bool can = engine<Can>(cancel ? 0x18def50 : 0x18de3e0)(command, nullptr);
    Snapshot fresh;
    std::vector<int> still_owned;
    const bool unchanged = snapshot(ctx, *group, 0, fresh) && fresh == prior && stable_clock(ctx) &&
        owned_states(ctx, still_owned) && still_owned == owned && stationary_members(ctx, *group);
    bool posted{}, accepted{};
    if (post && can && unchanged) {
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = engine<Queue>(0xb8e400)(reinterpret_cast<void*>(ctx.idler));
        if (!queue) {
            destroy(command, 1);
            return two_error("normal player order queue unavailable");
        }
        posted = true;
        accepted = engine<Post>(0x22c4250)(queue, command, 0);
    } else {
        destroy(command, 1);
    }
    out.str("");
    out << "{\"ok\":" << (can && unchanged && (!post || accepted))
        << ",\"operation\":\"" << two_operation << "\",\"scope\":\"" << two_scope
        << "\",\"country\":\"" << country << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true"
        << ",\"action\":\"" << action << "\",\"order_id\":" << order_id << ",\"state_ids\":["
        << first_state << ',' << second_state << "],\"settings\":" << settings
        << ",\"constructed_verified\":true,\"can_execute\":" << can
        << ",\"probe_snapshot_unchanged\":" << unchanged << ",\"posted\":" << posted
        << ",\"queue_accepted\":" << accepted << ",\"effect_verified\":false,";
    emit_snapshot(out, *group, prior, false);
    out << '}';
    return out.str();
}

const char* __cdecl two_callback(Address base, const char* wire) {
    static thread_local std::string answer;
    answer = base == image ? two_command(wire ? wire : "") : two_error("game image mismatch");
    return answer.c_str();
}

DWORD WINAPI initialize_two(void*) {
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
    if (!pin(image, 0x18c7120, "48895c241044894c242048894c24085556574883ec3041") ||
        !pin(image, 0x18cc640, "48895c2408574883ec208bfa488bd9488b51384885d274") ||
        !pin(image, 0x18de3e0, "48895c2408574883ec20488bf94883c128e85ace2dff84") ||
        !pin(image, 0x18d3400, "48895c241048896c2418565741564883ec60488bf14883") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90"))
        return 13;
    return register_operation(two_operation, two_callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize_two, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
