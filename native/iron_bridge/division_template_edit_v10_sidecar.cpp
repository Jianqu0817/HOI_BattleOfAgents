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
// Explicit, inspectable epoch guard: exact own compositions plus all unit links.
// This is serialized content, not a digest or process-persistent cache.
bool identity(A image, A pointer, std::uint64_t& id) {
    if (!pointer) { id = 0; return true; }
    return typed(image, pointer, 0x29cc350) && read(pointer + 8, id) && id && engine<base::Resolve>(image, 0x2284870)(&id) == reinterpret_cast<void*>(pointer);
}
bool inventory_guard(A image, const base::Snapshot& s, std::string& guard, std::string& associations) {
    std::ostringstream out, units; out << "t"; units << '[';
    for (const auto& t : s.templates) {
        out << ':' << handle(t.id) << '/' << t.owner;
        for (unsigned char c : t.name) out << '.' << static_cast<unsigned>(c);
        for (const auto& g : t.grids) {
            std::vector<Cell> values; if (!cells(image, g, values)) return false;
            out << '/' << g.columns << ',' << g.rows;
            for (const auto& c : values) out << '.' << c.x << ',' << c.y << ',' << c.definition_id;
        }
    }
    out << "u"; std::vector<std::uint64_t> ids;
    for (std::size_t i = 0; i < s.units.size(); ++i) {
        const auto& u = s.units[i]; std::uint64_t primary{}, secondary{};
        if (std::find(ids.begin(), ids.end(), u.id) != ids.end() || !identity(image, u.primary, primary) || !identity(image, u.secondary, secondary)) return false;
        ids.push_back(u.id); out << ':' << handle(u.id) << '/' << handle(primary) << '/' << handle(secondary);
        if (i) units << ',';
        units << "{\"unit_handle\":" << json_quote(handle(u.id)) << ",\"primary_template_handle\":" << json_quote(handle(primary)) << ",\"secondary_template_handle\":" << json_quote(handle(secondary)) << '}';
    }
    guard = out.str(); associations = units.str() + "]"; return true;
}
bool normal_delete(A image, const base::Snapshot& s, const base::Template& t) {
    using Gate = bool (__fastcall*)(void*, void*, void*);
    return engine<Gate>(image, 0x726e60)(reinterpret_cast<void*>(s.country), reinterpret_cast<void*>(t.pointer), nullptr);
}
bool pins(A image) {
    return base::pins(image) &&
        iron::sidecar::pin(image, 0x1c2d0b5, "488d5728488d4e18e81e48fcfe803da0328d0100") &&
        iron::sidecar::pin(image, 0x1c2d203, "41b101450fb6c1410fb6d1498bcde8fa77b2fe80") &&
        iron::sidecar::pin(image, 0x1c2d262, "488bd6498bcde8c3f0b1fe488d5618498b4d70e8") &&
        iron::sidecar::pin(image, 0x1c2d286, "498bcde8d2a0aefe488bd6488bc8e8b75745ff49") &&
        iron::sidecar::pin(image, 0x74c3b0, "488b3cda4839afb80300007519488bcfe80bbf59") &&
        iron::sidecar::pin(image, 0x1082ac0, "4533c94c8bc6488d542420488b0be85dfbffff48") &&

        iron::sidecar::pin(image, 0x10a28b0, "81b9a40500009c2f00000f94c0c3cccc48895c24") &&
        iron::sidecar::pin(image, 0x1cbe7ec, "418b86a40500003b85f00500000f852101000044") &&
        iron::sidecar::pin(image, 0x1cbec40, "8b9fa4050000488bcfe8623c3eff84c00f85d900") &&
        iron::sidecar::pin(image, 0xbf535c, "80babf05000000418bd9488bf2488be90f847103") &&
        iron::sidecar::pin(image, 0xbf5385, "83fb010f85a701000080bec1050000000f844803") &&
        iron::sidecar::pin(image, 0xbf56df, "b001eb0232c04c8d5c2440498b5b30498b6b4049") &&
        iron::sidecar::pin(image, 0x1cbe79a, "4889542428488d8424b00000004889442420448b") &&
        iron::sidecar::pin(image, 0x1cbe7ac, "448b8fc40500004c8bc6498bd6488bcbe87f6bf3") &&
        iron::sidecar::pin(image, 0x1cbe7c1, "84c00f845701000080bbb401000000740a410fb6") &&
        iron::sidecar::pin(image, 0x172c5f0, "48895c242055564154415541574883ec304c8be9") &&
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
        iron::sidecar::pin(image, 0x1044404, "187301e844c05501488d0d0d8d3902e804c15501") &&
        iron::sidecar::pin(image, 0xbf5340, "48895c240848896c241848897424205741544155") &&
        iron::sidecar::pin(image, 0x10a28c0, "48895c241048896c241848897424205741544155") &&
        iron::sidecar::pin(image, 0x1cbe72e, "488b88700f00004c8b61204863412c4d8d34c44c") &&
        iron::sidecar::pin(image, 0x1cbe7bc, "e87f6bf3fe84c00f845701000080bbb401000000") &&
        iron::sidecar::pin(image, 0x1cbe7c9, "80bbb401000000740a410fb686c3050000eb0841") &&
        iron::sidecar::pin(image, 0x1cbebf0, "488b47204a8b3cf880b9b40100000074090fb687") &&
        iron::sidecar::pin(image, 0x1cbec19, "80bfbf050000000f8419010000488bd3488bcfe8") &&
        iron::sidecar::pin(image, 0x1cbec39, "4863b7a80500008b9fa4050000488bcfe8623c3e") &&
        iron::sidecar::pin(image, 0x1cbec56, "48b93c000080400000004885f10f84c600000033") &&
        iron::sidecar::pin(image, 0x172fb70, "405641574883ec3841807810004d8bc84c8bf90f") &&
        iron::sidecar::pin(image, 0x172fa00, "48895c2408574883ec20488bd9410fb6f9488b49") &&
        iron::sidecar::pin(image, 0x172f640, "40534883ec208b12488bd9488b4908e87c864cff") &&
        iron::sidecar::pin(image, 0xbf7cd0, "48895c2408488974241889542410574883ec3044") &&
        iron::sidecar::pin(image, 0xbf1d50, "4883ec38803db6d8a90200488b057e5e7f027459");
}
struct Definition { A pointer{}; int id{}, group{}; std::string key; };
bool offers(A image, const base::Snapshot& snapshot, A draft, int kind, int x, int y, A existing,
            std::vector<Definition>& out, std::string& error) {
    A status{}, values{}; int count{}, capacity{}; unsigned char alternate{};
    if (!read(snapshot.country + 0xf70, status) || !status || !read(status + 0x20, values) ||
        !read(status + 0x28, capacity) || !read(status + 0x2c, count) || count < 0 || count > 100000 || capacity < count || (count && !values) ||
        !read(draft + 0x1b4, alternate) || alternate > 1) { error = "normal country selector inventory unavailable"; return false; }
    // Ordinary group's second pane is restricted to the selected column group.
    // First slice deliberately excludes changing a whole column's group.
    int column_group = -1;
    if (!kind) {
        base::Grid grid; std::vector<Cell> active;
        if (!base::grid(draft + 0x48, grid) || !cells(image, grid, active)) { error = "regiment draft unknown"; return false; }
        for (const auto& c : active) if (c.x == x) {
            A p = grid.cells[static_cast<std::size_t>(c.x * grid.rows + c.y)]; int group{};
            if (!read(p + 0x5a4, group) || (column_group != -1 && column_group != group)) { error = "normal source column group unknown"; return false; }
            column_group = group;
        }
        if (column_group == -1) { error = "local edit10 regiment Add/Replace scope requires an existing column group"; return false; }
    }
    // bf5340 handles slot compatibility/unlock/duplicates, not pane membership.
    // The ordinary GUI additionally compares definition.group with its pane group.
    // Use the engine's support-group classifier, not a list of support keys.
    using IsSupport = unsigned char (__fastcall*)(void*);
    using Offered = bool (__fastcall*)(void*, void*, const int*, int, const int*, void*);
    std::vector<int> ids;
    for (int i = 0; i < count; ++i) {
        A p{}; unsigned char active{}, type_allowed{}; Definition d;
        if (!read(values + static_cast<A>(i) * 8, p)) { error = "country selector array unreadable"; return false; }
        if (!p) continue; // GUI explicitly skips null rows.
        if (!typed(image, p, 0x2807710) || !read(p + 0x10, active) || active > 1) { error = "country selector definition unknown"; return false; }
        if (!active) continue;
        if (!read(p + 8, d.id) || d.id < 0 || !base::native_string(p + 0x18, d.key) || d.key.empty() || !read(p + 0x5a4, d.group) || !read(p + (alternate ? 0x5c3 : 0x5c4), type_allowed) || type_allowed > 1) { error = "country selector identity/type unavailable"; return false; }
        if (std::find(ids.begin(), ids.end(), d.id) != ids.end()) { error = "ambiguous country selector definition ID"; return false; }
        ids.push_back(d.id);
        const std::uint32_t packed = static_cast<std::uint16_t>(x) | (static_cast<std::uint32_t>(static_cast<std::uint16_t>(y)) << 16);
        int position{}; memcpy(&position, &packed, 4);
        if (!type_allowed || !engine<Offered>(image, 0xbf5340)(reinterpret_cast<void*>(draft), reinterpret_cast<void*>(p), &snapshot.index, kind, &position, reinterpret_cast<void*>(existing))) continue;
        const bool support_group = engine<IsSupport>(image, 0x10a28b0)(reinterpret_cast<void*>(p)) != 0;
        if (kind && !support_group) continue;
        if (!kind) {
            std::uint64_t categories{};
            if (!read(p + 0x5a8, categories)) { error = "normal group category unknown"; return false; }
            if (d.group != column_group || support_group || !(categories & 0x408000003cULL)) continue;
        }
        d.pointer = p; out.push_back(std::move(d));
    }
    return true;
}
std::string operation(A image, std::string_view payload) {
    if (!pins(image)) return failure("template edit10 PE witnesses mismatch");
    if (payload == "status") return "{\"ok\":true,\"operation\":\"native_division_template_edit_v10\",\"experimental\":false,\"live_validated\":true,\"live_validation_basis\":\"Edit8_unused_support_Add_and_Edit9_used_regiment_remove_restore_exact_template_links_XP_resource_ledger_separate\",\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,\"exact_q15_xp\":true,\"normal_country_slot_catalog\":true,\"normal_support_add_replace\":true,\"normal_regiment_remove\":true,\"normal_regiment_same_group_add_replace\":true,\"scope\":\"normally_editable_own_templates_existing_regiment_column_group\",\"scope_gate_is_not_engine_save_gate\":true}";
    auto w = base::words(payload);
    const bool listing = w.size() == 3 && w[0] == "list";
    const bool catalog = !w.empty() && w[0] == "catalog";
    const bool post = !w.empty() && w[0] == "post";
    std::string expected_guard;
    if (!listing && w.size() > 3) { expected_guard = std::string(w.back()); w.pop_back(); }
    int date{}, count{}, x{}, y{}, kind{}, definition_id{}; std::uint64_t id{}; std::int64_t expected_xp{}, accepted_quote{};
    if (w.size() < 3 || w[1].size() != 3 || !number(w[2], date)) return failure("expected status/list TAG DATE; catalog TAG DATE COUNT HANDLE XP KIND X Y SOURCE_KEY; build/post append ACTION DEF_ID DEF_KEY [QUOTE]");
    for (char c : w[1]) if (c < 'A' || c > 'Z') return failure("invalid TAG");
    const auto key = [](std::string_view v) { return !v.empty() && v.size() <= 128 && v.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-") == v.npos; };
    if (!listing && (w.size() != (catalog ? 10u : post ? 14u : 13u) || (!catalog && !post && w[0] != "build") || !number(w[3], count) || count < 1 || !number(w[4], id, 16) || !(id >> 32) || !number(w[5], expected_xp) || expected_xp < 0 || !number(w[6], kind) || kind < 0 || kind > 1 || !number(w[7], x) || !number(w[8], y) || x < 0 || x > 100 || y < 0 || y > 100 || !key(w[9]) || (!catalog && ((w[10] != "add" && w[10] != "replace" && w[10] != "remove") || !number(w[11], definition_id) || definition_id < 0 || !key(w[12]) || (post && (!number(w[13], accepted_quote) || accepted_quote < 0)))))) return failure("invalid guarded edit10 arguments");
    base::Snapshot before; std::string error;
    if (!base::snapshot(image, w[1], date, before, error)) return failure(error);
    std::string current_guard, associations;
    if (!inventory_guard(image, before, current_guard, associations)) return failure("complete own unit association inventory unavailable");
    if (!listing && current_guard != expected_guard) return failure("exact own composition/unit-link snapshot guard changed");
    if (listing) {
        std::ostringstream o; o << "{\"ok\":true,\"operation\":\"native_division_template_edit_v10\",\"schema\":\"iron.native-template-edit.v10\",\"country\":" << json_quote(w[1]) << ",\"date_raw\":" << date << ",\"paused\":true,\"army_xp_raw\":" << before.xp << ",\"fixed_point_scale\":100000,\"unit_count\":" << before.units.size() << ",\"templates\":[";
        for (std::size_t i = 0; i < before.templates.size(); ++i) {
            if (i) o << ','; const auto& t = before.templates[i]; std::vector<Cell> regiment, support, regimental_support;
            if (!cells(image, t.grids[0], regiment) || !cells(image, t.grids[1], support) || !cells(image, t.grids[2], regimental_support)) return failure("active own template definition/slot identity unavailable");
            const auto primary = std::count_if(before.units.begin(), before.units.end(), [&](const auto& u) { return u.primary == t.pointer; });
            const auto secondary = std::count_if(before.units.begin(), before.units.end(), [&](const auto& u) { return u.secondary == t.pointer; });
            const bool editable = engine<base::Can>(image, 0xbf57f0)(reinterpret_cast<void*>(t.pointer + 0x18));
            const bool deletable = normal_delete(image, before, t);
            o << "{\"template_handle\":" << json_quote(handle(t.id)) << ",\"name\":" << json_quote(t.name) << ",\"owner_index\":" << t.owner << ",\"unit_primary_references\":" << primary << ",\"unit_secondary_references\":" << secondary << ",\"normal_editable\":" << (editable ? "true" : "false") << ",\"normal_delete_eligible\":" << (deletable ? "true" : "false") << ",\"local_edit10_scope_eligible\":" << (editable ? "true" : "false") << ",\"regiments\":";
            write_cells(o, regiment); o << ",\"support\":"; write_cells(o, support); o << ",\"regimental_support\":"; write_cells(o, regimental_support); o << '}';
        }
        return o.str() + "],\"snapshot_guard\":" + json_quote(current_guard) + ",\"units\":" + associations + "}";
    }
    if (before.templates.size() != static_cast<std::size_t>(count) || before.xp != expected_xp) return failure("template count or exact serialized current XP changed");
    const auto target = std::find_if(before.templates.begin(), before.templates.end(), [&](const auto& t) { return t.id == id; });
    if (target == before.templates.end()) return failure("target is not in own registered template inventory");
    if (!engine<base::Can>(image, 0xbf57f0)(reinterpret_cast<void*>(target->pointer + 0x18))) return failure("normal source edit gate rejected");
    std::vector<Cell> original_cells;
    if (!cells(image, target->grids[kind], original_cells)) return failure("source cell identity unavailable");
    const auto cell = std::find_if(original_cells.begin(), original_cells.end(), [&](const auto& c) { return c.x == x && c.y == y; });
    const bool occupied = cell != original_cells.end();
    if ((occupied ? cell->key : "-") != w[9]) return failure("exact active slot/key changed (dash means known empty)");
    if (!catalog && ((w[10] == "add") == occupied || ((w[10] == "remove" || w[10] == "replace") && !occupied))) return failure("action contradicts known slot occupancy");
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
    const int slot_state = engine<Slot>(image, 0x172c5f0)(model.data(), &position, kind);
    if (slot_state != (occupied ? 0 : 1)) { model_destroy(model.data()); return failure("normal slot state rejected"); }
    A existing = occupied ? target->grids[kind].cells[static_cast<std::size_t>(x * target->grids[kind].rows + y)] : reinterpret_cast<A>(engine<void* (__fastcall*)()>(image, 0xbf1d50)());
    std::vector<Definition> offered; std::string offer_error;
    const bool offered_known = (!catalog && w[10] == "remove") || offers(image, before, draft, kind, x, y, existing, offered, offer_error);
    if (!offered_known) { model_destroy(model.data()); return failure(offer_error); }
    if (catalog) {
        model_destroy(model.data());
        base::Snapshot after; if (!base::snapshot(image, w[1], date, after, error) || !base::same_inventory(before, after)) return failure("catalog probe changed real inventory");
        std::ostringstream o; o << "{\"ok\":true,\"operation\":\"native_division_template_edit_v10\",\"country\":" << json_quote(w[1]) << ",\"date_raw\":" << date << ",\"template_handle\":" << json_quote(handle(id)) << ",\"army_xp_raw\":" << before.xp << ",\"kind\":" << kind << ",\"x\":" << x << ",\"y\":" << y << ",\"source_key\":" << json_quote(w[9]) << ",\"normal_slot_state\":" << slot_state << ",\"probe_snapshot_unchanged\":true,\"snapshot_guard\":" << json_quote(current_guard) << ",\"offered\":[";
        for (std::size_t i = 0; i < offered.size(); ++i) { if (i) o << ','; o << "{\"definition_id\":" << offered[i].id << ",\"key\":" << json_quote(offered[i].key) << ",\"group_id\":" << offered[i].group << '}'; }
        return o.str() + "]}";
    }
    A selected{};
    if (w[10] != "remove") {
        const auto choice = std::find_if(offered.begin(), offered.end(), [&](const auto& d) { return d.id == definition_id && d.key == w[12]; });
        if (choice == offered.end()) { model_destroy(model.data()); return failure("definition ID/key is not offered by this country's normal selector for this draft slot"); }
        selected = choice->pointer;
    } else if (definition_id != 0 || w[12] != "-") { model_destroy(model.data()); return failure("remove requires explicit empty target 0 -"); }
    using Remove = void (__fastcall*)(void*, const Position*);
    using Set = void (__fastcall*)(void*, const Position*, void*);
    using SetReg = void (__fastcall*)(void*, const Position*, void*, unsigned char);
    if (!selected) engine<Remove>(image, kind ? 0x172f680 : 0x172f640)(model.data(), &position);
    else if (kind) engine<Set>(image, 0x172fb70)(model.data(), &position, reinterpret_cast<void*>(selected));
    else engine<SetReg>(image, 0x172fa00)(model.data(), &position, reinterpret_cast<void*>(selected), 1);
    std::array<base::Grid, 3> grids; bool shape = true;
    std::array<std::vector<Cell>, 3> composition;
    for (int i = 0; i < 3; ++i) shape = shape && base::grid(draft + 0x48 + static_cast<A>(i) * 0x20, grids[i]) && cells(image, grids[i], composition[i]);
    // Validate semantic multiset delta, not a guessed coordinate shift. Normal
    // battalion removal may compact a column and remove its regimental support.
    auto signature = [](const std::vector<Cell>& c) { std::vector<std::pair<int, std::string>> r; for (const auto& a : c) r.emplace_back(a.definition_id, a.key); std::sort(r.begin(), r.end()); return r; };
    auto expected_cells = original_cells;
    if (occupied) expected_cells.erase(expected_cells.begin() + std::distance(original_cells.begin(), cell));
    if (selected) expected_cells.push_back(Cell{position.x, position.y, definition_id, std::string(w[12])});
    shape = shape && signature(expected_cells) == signature(composition[kind]) && grids[1-kind] == target->grids[1-kind];
    // Third-grid changes are engine-derived for regiment removal; other edits
    // must leave that grid untouched. All actual cells are returned for the ledger.
    if (kind || selected) shape = shape && grids[2] == target->grids[2];
    else {
        std::vector<Cell> old_third;
        shape = shape && cells(image, target->grids[2], old_third);
        const auto in_column = std::count_if(original_cells.begin(), original_cells.end(), [&](const auto& c) { return c.x == x; });
        if (in_column == 1) old_third.erase(std::remove_if(old_third.begin(), old_third.end(), [&](const auto& c) { return c.x == x; }), old_third.end());
        shape = shape && signature(old_third) == signature(composition[2]);
    }
    using SaveGate = bool (__fastcall*)(void*, void*);
    const bool gui_save = shape && engine<SaveGate>(image, 0x172dd50)(model.data(), nullptr);
    std::int64_t quote{}, reverse_quote{};
    using Diff = std::int64_t* (__fastcall*)(std::int64_t*, void*, void*, const int*);
    shape = shape && engine<Diff>(image, 0x172cb90)(&quote, reinterpret_cast<void*>(target->pointer + 0x18), reinterpret_cast<void*>(draft), &before.index) == &quote && quote >= 0;
    // Reserve a normal-priced way back before editing an in-use template.
    // This prices the exact reverse composition; it is not a future Can promise.
    shape = shape && engine<Diff>(image, 0x172cb90)(&reverse_quote, reinterpret_cast<void*>(draft), reinterpret_cast<void*>(target->pointer + 0x18), &before.index) == &reverse_quote && reverse_quote >= 0;
    A command{};
    if (shape) {
        command = reinterpret_cast<A>(engine<base::Allocate>(image, 0x25a01dc)(0x288));
        using Ctor = void* (__fastcall*)(void*, void*, std::int64_t, const int*, void*);
        if (command) engine<Ctor>(image, 0x1c2bc60)(reinterpret_cast<void*>(command), reinterpret_cast<void*>(draft), quote, &before.index, reinterpret_cast<void*>(target->pointer));
    }
    model_destroy(model.data());
    if (!shape || !command) return failure("normal setter did not produce the exact semantic delta");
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
    std::ostringstream o; o << "{\"ok\":true,\"operation\":\"native_division_template_edit_v10\",\"experimental\":false,\"posted\":" << (posted ? "true" : "false") << ",\"effect_verified\":false,\"snapshot_guard\":" << json_quote(current_guard) << ",\"normal_constructor_verified\":true,\"normal_save_gate\":" << (gui_save ? "true" : "false") << ",\"normal_slot_state\":" << slot_state << ",\"probe_snapshot_unchanged\":true,\"can_execute\":" << (can ? "true" : "false") << ",\"template_handle\":" << json_quote(handle(id)) << ",\"name\":" << json_quote(name) << ",\"army_xp_before_raw\":" << before.xp << ",\"army_xp_cost_raw\":" << quote << ",\"army_xp_reverse_cost_raw\":" << reverse_quote << ",\"reverse_quote_is_price_only\":true,\"fixed_point_scale\":100000,\"edit\":{\"kind\":" << kind << ",\"x\":" << x << ",\"y\":" << y << ",\"source_key\":" << json_quote(w[9]) << ",\"action\":" << json_quote(w[10]) << ",\"definition_id\":" << definition_id << ",\"key\":" << json_quote(w[12]) << "},\"draft_regiments\":";
    write_cells(o, composition[0]); o << ",\"draft_support\":"; write_cells(o, composition[1]); o << ",\"draft_regimental_support\":"; write_cells(o, composition[2]); return o.str() + '}';
}
const char* __cdecl callback(A image, const char* payload) { static thread_local std::string result; result = image == registered_image ? operation(image, payload) : failure("image base mismatch"); return result.c_str(); }
DWORD WINAPI initialize(void*) {
    registered_image = reinterpret_cast<A>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll"); auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    if (!pins(registered_image)) return 13;
    return add("native_division_template_edit_v10", callback);
}
}
#ifndef IRON_DIVISION_TEMPLATE_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) { DisableThreadLibraryCalls(module); auto t = CreateThread(nullptr, 0, iron::division_template_edit::initialize, nullptr, 0, nullptr); if (!t) return FALSE; CloseHandle(t); }
    return TRUE;
}
#endif
