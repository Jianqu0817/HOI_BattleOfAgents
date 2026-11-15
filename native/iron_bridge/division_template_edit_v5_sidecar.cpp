// Reuse the frozen v3 own-pool reader, identity gates and Q15 XP conversion.
// Its original DLL entry is not this DLL's entry and is never invoked here.
#define DllMain DivisionTemplateV3NotEntry
#include "division_template_v3_sidecar.cpp"
#undef DllMain

namespace iron::division_template_edit {
namespace base = iron::division_template;
using base::A;
using base::read;
using base::engine;
using base::failure;
using base::number;
using base::typed;
using base::json_quote;
using base::handle;
A registered_image{};
struct Cell { short x{}, y{}; int definition_id{}; std::string key; bool operator==(const Cell&) const = default; };
bool cells(A image, const base::Grid& grid, std::vector<Cell>& out) {
    if (!grid.cells.empty() && grid.rows <= 0) return false;
    for (std::size_t i = 0; i < grid.cells.size(); ++i) {
        A p = grid.cells[i]; unsigned char active{};
        if (!p) continue;  // Normal CGrid empty cell, not an unknown definition.
        if (!read(p + 0x10, active) || active > 1) return false;
        if (!active) continue;
        Cell row; row.x = static_cast<short>(i / grid.rows); row.y = static_cast<short>(i % grid.rows);
        if (row.x >= grid.columns || !typed(image, p, 0x2807710) || !read(p + 8, row.definition_id) || row.definition_id < 0 || !base::native_string(p + 0x18, row.key) || row.key.empty()) return false;
        out.push_back(row);
    }
    return true;
}
void write_cells(std::ostream& o, const std::vector<Cell>& values) {
    o << '[';
    for (std::size_t i = 0; i < values.size(); ++i) {
        if (i) o << ',';
        o << "{\"x\":" << values[i].x << ",\"y\":" << values[i].y << ",\"definition_id\":" << values[i].definition_id << ",\"key\":" << json_quote(values[i].key) << '}';
    }
    o << ']';
}
bool normal_delete(A image, const base::Snapshot& s, const base::Template& t) {
    using Gate = bool (__fastcall*)(void*, void*, void*);
    return engine<Gate>(image, 0x726e60)(reinterpret_cast<void*>(s.country), reinterpret_cast<void*>(t.pointer), nullptr);
}
bool pins(A image) {
    return base::pins(image) && iron::sidecar::pin(image, 0x172c5f0, "48895c242055564154415541574883ec304c8be9") &&
        iron::sidecar::pin(image, 0x172f680, "40534883ec30440fb74202488bd9488b490841b1") &&
        iron::sidecar::pin(image, 0x172dd50, "48895c24085556574154415541564157488d6c24") &&
        iron::sidecar::pin(image, 0x1c2bc60, "48895c2410488974241848894c2408574883ec30") &&
        iron::sidecar::pin(image, 0x1c2dd90, "48896c2410488974242057415641574883ec2048") &&
        iron::sidecar::pin(image, 0x138c690, "48895c2408574883ec20488d0597a76901488bf9") &&
        iron::sidecar::pin(image, 0x3e75bf, "0fb642108841104883c2184883c118e89d81d3ff") &&
        iron::sidecar::pin(image, 0x1804750, "488d542440e826aff2ff4883c428c34183f90275") &&
        iron::sidecar::pin(image, 0x172aee4, "488bcb4883c4305be9ff400000803d1847f60100") &&
        iron::sidecar::pin(image, 0x172f0c3, "4d8bb7d0080000498b7f08498bb7d80800004c8d") &&
        iron::sidecar::pin(image, 0x172f14d, "e80ecb4f00488bf8eb0233ff488bd7498bcfe84c") &&
        iron::sidecar::pin(image, 0x1c2de06, "488bcfe8626a6500488d50184c8d8d780200004c") &&
        iron::sidecar::pin(image, 0x1c2de3a, "488d4c2440488d5010e8684f9400488b44245048") &&
        iron::sidecar::pin(image, 0x1c2d075, "488bcbe8f37765004c8dbf78020000488d50184d") &&
        iron::sidecar::pin(image, 0x1c2d0b5, "488d5728488d4e18e81e48fcfe803da0328d0100") &&
        iron::sidecar::pin(image, 0x1c2d17d, "488b95b8000000488d8dc0000000e8107a94004c") &&
        iron::sidecar::pin(image, 0x1043fd0, "48895c241848897c24204154415641574883ec20") &&
        iron::sidecar::pin(image, 0x1044404, "187301e844c05501488d0d0d8d3902e804c15501");
}
std::string operation(A image, std::string_view payload) {
    if (!pins(image)) return failure("template edit4 PE witnesses mismatch");
    if (payload == "status") return "{\"ok\":true,\"operation\":\"native_division_template_edit_v5\",\"experimental\":false,\"live_validated\":true,\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,\"exact_q15_xp\":true,\"positive_cost_quote_live_validated\":true,\"live_validation_basis\":\"edit4_same_ID_support_remove_10XP_and_full_same_date_save\",\"normal_independent_designer_model\":true,\"normal_support_remove\":true,\"normal_update_same_template\":true,\"normal_xp_quote\":true,\"scope\":\"normally_deletable_unused_templates_first_slice\",\"scope_gate_is_not_engine_save_gate\":true}";
    const auto w = base::words(payload);
    const bool listing = w.size() == 3 && w[0] == "list";
    const bool post = !w.empty() && w[0] == "post_remove_support";
    int date{}, count{}, x{}, y{}; std::uint64_t id{}; std::int64_t expected_xp{}, accepted_quote{};
    if (w.size() < 3 || w[1].size() != 3 || !number(w[2], date)) return failure("expected status/list TAG DATE or build_remove_support TAG DATE COUNT HANDLE XP X Y EXPECTED_KEY; Post adds exact quote");
    for (char c : w[1]) if (c < 'A' || c > 'Z') return failure("invalid TAG");
    if (!listing && (w.size() != (post ? 10u : 9u) || (!post && w[0] != "build_remove_support") || !number(w[3], count) || count < 1 || !number(w[4], id, 16) || !(id >> 32) || !number(w[5], expected_xp) || expected_xp < 0 || !number(w[6], x) || !number(w[7], y) || x < 0 || x > 100 || y < 0 || y > 100 || w[8].empty() || w[8].size() > 128 || w[8].find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-") != w[8].npos || (post && (!number(w[9], accepted_quote) || accepted_quote < 0)))) return failure("invalid guarded support removal arguments");
    base::Snapshot before; std::string error;
    if (!base::snapshot(image, w[1], date, before, error)) return failure(error);
    if (listing) {
        std::ostringstream o; o << "{\"ok\":true,\"operation\":\"native_division_template_edit_v5\",\"schema\":\"iron.native-template-edit.v5\",\"country\":" << json_quote(w[1]) << ",\"date_raw\":" << date << ",\"paused\":true,\"army_xp_raw\":" << before.xp << ",\"fixed_point_scale\":100000,\"unit_count\":" << before.units.size() << ",\"templates\":[";
        for (std::size_t i = 0; i < before.templates.size(); ++i) {
            if (i) o << ','; const auto& t = before.templates[i]; std::vector<Cell> regiment, support;
            if (!cells(image, t.grids[0], regiment) || !cells(image, t.grids[1], support)) return failure("active own template definition/slot identity unavailable");
            const auto primary = std::count_if(before.units.begin(), before.units.end(), [&](const auto& u) { return u.primary == t.pointer; });
            const auto secondary = std::count_if(before.units.begin(), before.units.end(), [&](const auto& u) { return u.secondary == t.pointer; });
            const bool editable = engine<base::Can>(image, 0xbf57f0)(reinterpret_cast<void*>(t.pointer + 0x18));
            const bool deletable = normal_delete(image, before, t);
            o << "{\"template_handle\":" << json_quote(handle(t.id)) << ",\"name\":" << json_quote(t.name) << ",\"owner_index\":" << t.owner << ",\"unit_primary_references\":" << primary << ",\"unit_secondary_references\":" << secondary << ",\"normal_editable\":" << (editable ? "true" : "false") << ",\"normal_delete_eligible\":" << (deletable ? "true" : "false") << ",\"local_edit4_scope_eligible\":" << (editable && deletable && !primary && !secondary ? "true" : "false") << ",\"regiments\":";
            write_cells(o, regiment); o << ",\"support\":"; write_cells(o, support); o << '}';
        }
        return o.str() + "]}";
    }
    if (before.templates.size() != static_cast<std::size_t>(count) || before.xp != expected_xp) return failure("template count or exact serialized current XP changed");
    const auto target = std::find_if(before.templates.begin(), before.templates.end(), [&](const auto& t) { return t.id == id; });
    if (target == before.templates.end()) return failure("target is not in own registered template inventory");
    const bool links = std::any_of(before.units.begin(), before.units.end(), [&](const auto& u) { return u.primary == target->pointer || u.secondary == target->pointer; });
    if (links || !normal_delete(image, before, *target)) return failure("local edit4 first-slice scope requires normally deletable unused template; this is not an engine Save qualification");
    if (!engine<base::Can>(image, 0xbf57f0)(reinterpret_cast<void*>(target->pointer + 0x18))) return failure("normal source edit gate rejected");
    std::vector<Cell> original_cells;
    if (!cells(image, target->grids[1], original_cells)) return failure("source support cell identity unavailable");
    const auto cell = std::find_if(original_cells.begin(), original_cells.end(), [&](const auto& c) { return c.x == x && c.y == y && c.key == w[8]; });
    if (cell == original_cells.end()) return failure("exact active support slot/key changed");
    alignas(16) std::array<unsigned char, 0x910> model{};
    using ModelCtor = void* (__fastcall*)(void*, const int*, unsigned char);
    using Select = void (__fastcall*)(void*, void*, void*);
    engine<ModelCtor>(image, 0x172ac10)(model.data(), &before.index, 0);
    engine<Select>(image, 0x1730320)(model.data(), reinterpret_cast<void*>(target->pointer + 0x18), reinterpret_cast<void*>(target->pointer));
    A draft{}, original{}; int mode{}, owner{};
    memcpy(&draft, model.data() + 8, 8); memcpy(&original, model.data() + 0x8d0, 8); memcpy(&mode, model.data(), 4); memcpy(&owner, model.data() + 4, 4);
    const auto model_destroy = engine<base::Void>(image, 0x172ae00);
    if (mode != 2 || owner != before.index || original != target->pointer || !typed(image, draft, 0x29cc300) || std::any_of(before.templates.begin(), before.templates.end(), [&](const auto& t) { return draft == t.pointer + 0x18; })) { model_destroy(model.data()); return failure("normal independent edit mode/source/draft mismatch"); }
    struct Position { short x, y; } position{static_cast<short>(x), static_cast<short>(y)};
    using Slot = int (__fastcall*)(void*, const Position*, int);
    const int slot_state = engine<Slot>(image, 0x172c5f0)(model.data(), &position, 1);
    if (slot_state != 0) { model_destroy(model.data()); return failure("normal active support slot state rejected"); }
    using Remove = void (__fastcall*)(void*, const Position*);
    engine<Remove>(image, 0x172f680)(model.data(), &position);
    std::array<base::Grid, 3> grids; bool shape = true;
    for (int i = 0; i < 3; ++i) shape = shape && base::grid(draft + 0x48 + static_cast<A>(i) * 0x20, grids[i]);
    std::vector<Cell> remaining;
    shape = shape && cells(image, grids[1], remaining) && grids[0] == target->grids[0] && grids[2] == target->grids[2] && remaining.size() + 1 == original_cells.size();
    auto expected = original_cells; expected.erase(expected.begin() + std::distance(original_cells.begin(), cell));
    // Normal grid removal compacts following slots. Compare definition sequence,
    // while returning actual new coordinates for independent save verification.
    if (shape) for (std::size_t i = 0; i < expected.size(); ++i) shape = shape && expected[i].key == remaining[i].key && expected[i].definition_id == remaining[i].definition_id;
    using SaveGate = bool (__fastcall*)(void*, void*);
    const bool gui_save = shape && engine<SaveGate>(image, 0x172dd50)(model.data(), nullptr);
    std::int64_t quote{};
    using Diff = std::int64_t* (__fastcall*)(std::int64_t*, void*, void*, const int*);
    shape = shape && engine<Diff>(image, 0x172cb90)(&quote, reinterpret_cast<void*>(target->pointer + 0x18), reinterpret_cast<void*>(draft), &before.index) == &quote && quote >= 0;
    A command{};
    if (shape) {
        command = reinterpret_cast<A>(engine<base::Allocate>(image, 0x25a01dc)(0x288));
        using Ctor = void* (__fastcall*)(void*, void*, std::int64_t, const int*, void*);
        if (command) engine<Ctor>(image, 0x1c2bc60)(reinterpret_cast<void*>(command), reinterpret_cast<void*>(draft), quote, &before.index, reinterpret_cast<void*>(target->pointer));
    }
    model_destroy(model.data());
    if (!shape || !command) return failure("normal support removal did not produce the exact draft delta");
    const auto destroy = engine<base::Destroy>(image, 0x138c690);
    std::uint64_t command_target{}; int command_owner{}; std::int64_t parameter{}, exact{}; std::string name;
    bool verified = typed(image, command, 0x2a26e38) && read(command + 0x270, command_target) && command_target == id && read(command + 0x278, command_owner) && command_owner == before.index && read(command + 0x280, parameter) && parameter == quote && base::native_string(command + 0x30, name) && name == target->name;
    for (int i = 0; verified && i < 3; ++i) { base::Grid g; verified = base::grid(command + 0x28 + 0x48 + static_cast<A>(i) * 0x20, g) && g == grids[i]; }
    verified = verified && engine<Diff>(image, 0x172cb90)(&exact, reinterpret_cast<void*>(target->pointer + 0x18), reinterpret_cast<void*>(command + 0x28), &before.index) == &exact && exact == quote;
    const bool can = verified && gui_save && engine<base::Can>(image, 0x1c2dd90)(reinterpret_cast<void*>(command));
    base::Snapshot after; const bool unchanged = base::snapshot(image, w[1], date, after, error) && base::same_inventory(before, after);
    if (!verified || !unchanged || (post && accepted_quote != quote)) { destroy(reinterpret_cast<void*>(command), 1); return failure(!verified ? "normal Update constructor identities/composition/quote mismatch" : !unchanged ? "draft/build changed real inventory" : "exact quoted XP price changed"); }
    bool posted = false;
    if (post && can) {
        A idler{}; read(image + 0x33ddb10, idler);
        using Queue = void* (__fastcall*)(void*); using Post = bool (__fastcall*)(void*, void*, unsigned char);
        auto queue = engine<Queue>(image, 0xb8e400)(reinterpret_cast<void*>(idler));
        if (!queue) { destroy(reinterpret_cast<void*>(command), 1); return failure("normal queue unavailable"); }
        posted = engine<Post>(image, 0x22c4250)(queue, reinterpret_cast<void*>(command), 0);
    } else destroy(reinterpret_cast<void*>(command), 1);
    std::ostringstream o; o << "{\"ok\":true,\"operation\":\"native_division_template_edit_v5\",\"experimental\":false,\"posted\":" << (posted ? "true" : "false") << ",\"effect_verified\":false,\"normal_constructor_verified\":true,\"normal_save_gate\":" << (gui_save ? "true" : "false") << ",\"normal_slot_state\":" << slot_state << ",\"probe_snapshot_unchanged\":true,\"can_execute\":" << (can ? "true" : "false") << ",\"template_handle\":" << json_quote(handle(id)) << ",\"name\":" << json_quote(name) << ",\"army_xp_before_raw\":" << before.xp << ",\"army_xp_cost_raw\":" << quote << ",\"fixed_point_scale\":100000,\"removed_support\":{\"x\":" << x << ",\"y\":" << y << ",\"key\":" << json_quote(w[8]) << "},\"draft_support\":";
    write_cells(o, remaining); return o.str() + '}';
}
const char* __cdecl callback(A image, const char* payload) { static thread_local std::string result; result = image == registered_image ? operation(image, payload) : failure("image base mismatch"); return result.c_str(); }
DWORD WINAPI initialize(void*) {
    registered_image = reinterpret_cast<A>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll"); auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    if (!pins(registered_image)) return 13;
    return add("native_division_template_edit_v5", callback);
}
}
#ifndef IRON_DIVISION_TEMPLATE_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) { DisableThreadLibraryCalls(module); auto t = CreateThread(nullptr, 0, iron::division_template_edit::initialize, nullptr, 0, nullptr); if (!t) return FALSE; CloseHandle(t); }
    return TRUE;
}
#endif
