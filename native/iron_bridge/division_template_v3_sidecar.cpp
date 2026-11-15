#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#ifdef IRON_DIVISION_TEMPLATE_TEST_HOST
extern void* DivisionTemplateTestFunction(std::uintptr_t);
#endif
namespace iron::division_template {
using A = std::uintptr_t;
A registered_image{};
template<class T> T engine(A image, A rva) {
#ifdef IRON_DIVISION_TEMPLATE_TEST_HOST
    (void)image; return reinterpret_cast<T>(DivisionTemplateTestFunction(rva));
#else
    return reinterpret_cast<T>(image + rva);
#endif
}
template<class T> bool read(A p, T& value) {
    SIZE_T n{}; return p && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), &value, sizeof(value), &n) && n == sizeof(value);
}
std::string failure(std::string_view message) {
    return "{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\"" + std::string(message) + "\"}";
}
std::string json_quote(std::string_view s) {
    std::string r = "\""; const char* hex = "0123456789abcdef";
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') { r += '\\'; r += static_cast<char>(c); }
        else if (c < 32) { r += "\\u00"; r += hex[c >> 4]; r += hex[c & 15]; }
        else r += static_cast<char>(c);
    }
    return r + '"';
}
std::string handle(std::uint64_t h) { std::ostringstream o; o << "0x" << std::hex << h; return o.str(); }
std::vector<std::string_view> words(std::string_view s) {
    std::vector<std::string_view> out;
    while (!s.empty()) { auto p = s.find_first_not_of(" \r\n\t"); if (p == s.npos) break; s.remove_prefix(p); p = s.find_first_of(" \r\n\t"); out.push_back(s.substr(0, p)); if (p == s.npos) break; s.remove_prefix(p); }
    return out;
}
template<class T> bool number(std::string_view s, T& v, int base = 10) {
    if (base == 16) { if (!s.starts_with("0x")) return false; s.remove_prefix(2); }
    const auto n = std::from_chars(s.data(), s.data() + s.size(), v, base);
    return !s.empty() && n.ec == std::errc{} && n.ptr == s.data() + s.size();
}
bool typed(A image, A p, A expected) { A vt{}; return read(p, vt) && vt == image + expected; }
bool array(A p, std::vector<A>& out, int limit, bool nulls = false) {
    A data{}; int count{}, capacity{};
    if (!read(p, data) || !read(p + 8, capacity) || !read(p + 12, count) || count < 0 || count > limit || capacity < count || capacity > 1000000 || (count && !data)) return false;
    out.resize(count);
    for (int i = 0; i < count; ++i) if (!read(data + static_cast<A>(i) * 8, out[i]) || (!nulls && !out[i])) return false;
    return true;
}
bool native_string(A p, std::string& out) {
    std::uint64_t size{}, cap{}; A data = p;
    if (!read(p + 16, size) || !read(p + 24, cap) || size > cap || cap > 1048576 || (cap > 15 && !read(p, data))) return false;
    out.resize(static_cast<std::size_t>(size)); SIZE_T n{};
    return !size || (data && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data), out.data(), static_cast<SIZE_T>(size), &n) && n == size);
}
struct Grid { short columns{}, rows{}; std::vector<A> cells; bool operator==(const Grid&) const = default; };
bool grid(A p, Grid& out) {
    A data{}; int count{}, cap{};
    if (!read(p, out.columns) || !read(p + 2, out.rows) || out.columns < 0 || out.columns > 100 || out.rows < 0 || out.rows > 100 || !read(p + 8, data) || !read(p + 16, cap) || !read(p + 20, count) || count < 0 || count > 10000 || cap < count || (count && !data)) return false;
    out.cells.resize(count);
    for (int i = 0; i < count; ++i) if (!read(data + static_cast<A>(i) * 8, out.cells[i])) return false;
    return true;
}
struct Template {
    A pointer{}; std::uint64_t id{}; int owner{}; std::string name;
    std::array<unsigned char, 0x260> bytes{}; std::array<Grid, 3> grids;
    bool operator==(const Template&) const = default;
};
struct Unit { std::uint64_t id{}; A primary{}, secondary{}; bool operator==(const Unit&) const = default; };
struct Snapshot { A country{}; int index{}, date{}; std::int64_t xp{}; std::vector<Template> templates; std::vector<Unit> units; };
using Resolve = void* (__fastcall*)(const std::uint64_t*);
using Lookup = void* (__fastcall*)(const void*);
using Void = void (__fastcall*)(void*);
using Destroy = void* (__fastcall*)(void*, unsigned);
using Can = bool (__fastcall*)(void*);
using Allocate = void* (__fastcall*)(std::size_t);
using Quote = std::int64_t* (__fastcall*)(void*, std::int64_t*);
bool snapshot(A image, std::string_view tag, int date, Snapshot& out, std::string& error) {
    struct NativeString { char text[16]{}; std::uint64_t size{}, capacity{15}; } name;
    memcpy(name.text, tag.data(), 3); name.size = 3; alignas(8) std::array<unsigned char, 16> ref{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    if (engine<Parse>(image, 0x1168ae0)(ref.data(), &name) != ref.data()) { error = "country parse failed"; return false; }
    int index{}; memcpy(&index, ref.data(), 4);
    A state{}, table{}, country{}, clock{}; int count{}, played{}, owner{}, now{}; unsigned char paused{};
    if (index <= 0 || !read(image + 0x33dd6b0, state) || !read(state + 0x468, now) || now != date || !read(state + 0x520, played) || played != index || !read(state + 0x310, table) || !read(state + 0x31c, count) || count < 1 || count > 10000 || index >= count || !read(table + static_cast<A>(index) * 8, country) || !typed(image, country, 0x2864730) || !read(country + 8, owner) || owner != index || engine<Lookup>(image, 0xc07690)(ref.data()) != reinterpret_cast<void*>(country)) { error = "country/date/played identity mismatch"; return false; }
    if (!read(image + 0x33ddb10, clock) || !typed(image, clock, 0x29e58d8) || !read(clock + 0x6c1, paused) || paused != 1) { error = "requires paused game"; return false; }
    out = {}; out.country = country; out.index = index; out.date = date;
    std::vector<A> templates, units;
    if (!array(country + 0x1b8, templates, 10000) || !array(country + 0x290, units, 200000)) { error = "own template or unit array malformed"; return false; }
    for (A p : templates) {
        Template row; row.pointer = p; SIZE_T n{};
        if (!typed(image, p, 0x29cc350) || !typed(image, p + 0x18, 0x29cc300) || !read(p + 8, row.id) || !(row.id >> 32) || engine<Resolve>(image, 0x2284870)(&row.id) != reinterpret_cast<void*>(p) || !read(p + 0x18 + 0x1d4, row.owner) || row.owner != index || !native_string(p + 0x20, row.name) || !ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), row.bytes.data(), row.bytes.size(), &n) || n != row.bytes.size()) { error = "own template identity or data mismatch"; return false; }
        for (int i = 0; i < 3; ++i) if (!grid(p + 0x18 + 0x48 + static_cast<A>(i) * 0x20, row.grids[i])) { error = "template grid malformed"; return false; }
        if (std::any_of(out.templates.begin(), out.templates.end(), [&](const auto& t) { return t.id == row.id || t.pointer == p; })) { error = "duplicate template identity"; return false; }
        out.templates.push_back(row);
    }
    for (A p : units) {
        Unit row;
        if (!typed(image, p, 0x29d6d98) || !read(p + 0x18, row.id) || !(row.id >> 32) || engine<Resolve>(image, 0x2284870)(&row.id) != reinterpret_cast<void*>(p + 0x10) || engine<Lookup>(image, 0xc07690)(reinterpret_cast<void*>(p + 0x1d8)) != reinterpret_cast<void*>(country) || !read(p + 0x3b8, row.primary) || !read(p + 0x3c0, row.secondary)) { error = "own unit template links or identity mismatch"; return false; }
        out.units.push_back(row);
    }
    A xp{}; using Xp = void* (__fastcall*)(void*); using Fixed = std::int64_t* (__fastcall*)(std::int64_t*, const void*);
    xp = reinterpret_cast<A>(engine<Xp>(image, 0x7171e0)(reinterpret_cast<void*>(country)));
    if (!xp || engine<Fixed>(image, 0x2572db0)(&out.xp, reinterpret_cast<void*>(xp + 0x10)) != &out.xp) { error = "native army XP getter failed"; return false; }
    return true;
}
bool same_inventory(const Snapshot& a, const Snapshot& b) { return a.country == b.country && a.index == b.index && a.date == b.date && a.xp == b.xp && a.templates == b.templates && a.units == b.units; }
std::string list_json(A image, const Snapshot& s, std::string_view tag) {
    std::ostringstream o; o << "{\"ok\":true,\"schema\":\"iron.native-division-template.v3\",\"operation\":\"native_division_template_v3\",\"paused\":true,\"experimental\":false,\"country\":" << json_quote(tag) << ",\"date_raw\":" << s.date << ",\"army_xp_raw\":" << s.xp << ",\"fixed_point_scale\":100000,\"unit_count\":" << s.units.size() << ",\"templates\":[";
    for (std::size_t i = 0; i < s.templates.size(); ++i) {
        if (i) o << ','; const auto& t = s.templates[i];
        o << "{\"template_handle\":" << json_quote(handle(t.id)) << ",\"name\":" << json_quote(t.name) << ",\"owner_index\":" << t.owner << ",\"unit_primary_references\":" << std::count_if(s.units.begin(), s.units.end(), [&](const auto& u) { return u.primary == t.pointer; }) << ",\"unit_secondary_references\":" << std::count_if(s.units.begin(), s.units.end(), [&](const auto& u) { return u.secondary == t.pointer; }) << ",\"delete_eligible\":";
        using DeleteGate = bool (__fastcall*)(void*, void*, void*);
        o << (engine<DeleteGate>(image, 0x726e60)(reinterpret_cast<void*>(s.country), reinterpret_cast<void*>(t.pointer), nullptr) ? "true" : "false") << '}';
    }
    return o.str() + "]}";
}
bool pins(A image);  // Literal PE witnesses are below, shared by status and writes.
std::string operation(A image, std::string_view payload) {
    if (!pins(image)) return failure("division template PE witnesses mismatch");
    if (payload == "status") return "{\"ok\":true,\"operation\":\"native_division_template_v3\",\"experimental\":false,\"normal_designer_draft\":true,\"default_duplicate_name\":true,\"normal_command_queue\":true,\"live_validated\":true,\"ready\":true,\"abi_ready\":true,\"duplicate\":true,\"delete_unused\":true,\"normal_engine_quote\":true,\"exact_q15_xp\":true,\"positive_cost_quote_live_validated\":false,\"live_validation_basis\":\"E2_duplicate_and_recovery_delete_same_date_save_conservation\"}";
    auto w = words(payload); int date{}, count{}; std::uint64_t id{}; std::int64_t accepted_quote{};
    const bool listing = w.size() == 3 && w[0] == "list";
    const bool duplicate = !w.empty() && (w[0] == "build_duplicate" || w[0] == "post_duplicate");
    const bool post = !w.empty() && (w[0] == "post_duplicate" || w[0] == "post_delete");
    if ((!listing && (w.size() != (duplicate && post ? 6u : 5u) || (!duplicate && w[0] != "build_delete" && w[0] != "post_delete"))) || w.size() < 3 || w[1].size() != 3 || !number(w[2], date)) return failure("expected list TAG DATE or build_duplicate/build_delete/post_delete TAG DATE COUNT HANDLE; post_duplicate adds exact XP quote");
    for (char c : w[1]) if (c < 'A' || c > 'Z') return failure("invalid TAG");
    if (!listing && (!number(w[3], count) || count < 1 || !number(w[4], id, 16) || !(id >> 32) || (duplicate && post && (!number(w[5], accepted_quote) || accepted_quote < 0)))) return failure("invalid inventory, handle or quote");
    Snapshot before; std::string error;
    if (!snapshot(image, w[1], date, before, error)) return failure(error);
    if (listing) return list_json(image, before, w[1]);
    if (before.templates.size() != static_cast<std::size_t>(count)) return failure("template inventory count changed");
    const auto target = std::find_if(before.templates.begin(), before.templates.end(), [&](const auto& t) { return t.id == id; });
    if (target == before.templates.end()) return failure("template is not in own registered inventory");
    A command{}; std::int64_t quote{}; std::string draft_name;
    if (duplicate) {
        // This is an independent native designer MODEL, not a live GUI view. Its normal
        // ctor/dtor own the working copy and statistics; all mutations are to that draft.
        if (!engine<Can>(image, 0xbf57f0)(reinterpret_cast<void*>(target->pointer + 0x18))) return failure("normal designer duplicate eligibility rejected");
        alignas(16) std::array<unsigned char, 0x910> model{};
        using ModelCtor = void* (__fastcall*)(void*, const int*, unsigned char);
        using Select = void (__fastcall*)(void*, void*, void*);
        engine<ModelCtor>(image, 0x172ac10)(model.data(), &before.index, 0);
        engine<Select>(image, 0x1730320)(model.data(), reinterpret_cast<void*>(target->pointer + 0x18), reinterpret_cast<void*>(target->pointer));
        engine<Void>(image, 0x172d120)(model.data());
        A draft{}; memcpy(&draft, model.data() + 8, 8);
        using DiffQuote = std::int64_t* (__fastcall*)(std::int64_t*, void*, void*, const int*);
        const bool draft_ok = typed(image, draft, 0x29cc300) && native_string(draft + 8, draft_name) && !draft_name.empty() && engine<DiffQuote>(image, 0x172cb90)(&quote, reinterpret_cast<void*>(target->pointer + 0x18), reinterpret_cast<void*>(draft), &before.index) == &quote;
        if (draft_ok) {
            command = reinterpret_cast<A>(engine<Allocate>(image, 0x25a01dc)(0x290));
            using Ctor = void* (__fastcall*)(void*, void*, std::int64_t, const int*, void*);
            if (command) engine<Ctor>(image, 0x1c2b7d0)(reinterpret_cast<void*>(command), reinterpret_cast<void*>(draft), quote, &before.index, reinterpret_cast<void*>(target->pointer));
        }
        engine<Void>(image, 0x172ae00)(model.data());
        if (!draft_ok || !command) return failure("normal independent designer draft failed");
    } else {
        using Gate = bool (__fastcall*)(void*, void*, void*);
        if (!engine<Gate>(image, 0x726e60)(reinterpret_cast<void*>(before.country), reinterpret_cast<void*>(target->pointer), nullptr)) return failure("normal delete eligibility rejected; includes units, training and other engine references");
        command = reinterpret_cast<A>(engine<Allocate>(image, 0x25a01dc)(0x30));
        using Ctor = void* (__fastcall*)(void*, void*);
        if (!command) return failure("allocation failed");
        engine<Ctor>(image, 0x1c2b8f0)(reinterpret_cast<void*>(command), reinterpret_cast<void*>(target->pointer));
    }
    const auto destroy = engine<Destroy>(image, duplicate ? 0x138c640 : 0x244930);
    A vt{}; std::uint64_t source_id{}; int command_country{}; std::int64_t ctor_quote{}; std::string command_name;
    bool verified = read(command, vt) && vt == image + (duplicate ? 0x2a26ef8 : 0x2a26fb8) && read(command + (duplicate ? 0x274 : 0x28), source_id) && source_id == id;
    if (duplicate) verified = verified && read(command + 0x270, command_country) && command_country == before.index && read(command + 0x280, ctor_quote) && ctor_quote == quote && native_string(command + 0x30, command_name) && command_name == draft_name;
    std::int64_t exact_quote{};
    if (verified && duplicate) verified = engine<Quote>(image, 0x1c2bd70)(reinterpret_cast<void*>(command), &exact_quote) == &exact_quote && exact_quote == quote && quote >= 0;
    const bool can = verified && engine<Can>(image, duplicate ? 0x1c2dbf0 : 0x1c2dce0)(reinterpret_cast<void*>(command));
    Snapshot probe; const bool unchanged = snapshot(image, w[1], date, probe, error) && same_inventory(before, probe);
    if (!verified || !unchanged || (duplicate && post && accepted_quote != quote)) { destroy(reinterpret_cast<void*>(command), 1); return failure(!verified ? "normal constructor identities or quote mismatch" : !unchanged ? "constructor probe changed real inventory" : "exact XP quote changed"); }
    bool posted = false;
    if (post && can) {
        A idler{}; read(image + 0x33ddb10, idler);
        using Queue = void* (__fastcall*)(void*); using Post = bool (__fastcall*)(void*, void*, unsigned char);
        void* queue = engine<Queue>(image, 0xb8e400)(reinterpret_cast<void*>(idler));
        if (!queue) { destroy(reinterpret_cast<void*>(command), 1); return failure("normal command queue unavailable"); }
        posted = engine<Post>(image, 0x22c4250)(queue, reinterpret_cast<void*>(command), 0);
    } else destroy(reinterpret_cast<void*>(command), 1);
    // Post owns the command, even on rejection. Never reuse or destroy it here.
    std::ostringstream o;
    o << "{\"ok\":true,\"operation\":\"native_division_template_v3\",\"experimental\":false,\"posted\":" << (posted ? "true" : "false") << ",\"effect_verified\":false,\"requires_independent_list_and_save\":true,\"normal_constructor_verified\":true,\"probe_snapshot_unchanged\":true,\"can_execute\":" << (can ? "true" : "false") << ",\"template_handle\":" << json_quote(handle(id)) << ",\"army_xp_before_raw\":" << before.xp << ",\"army_xp_cost_raw\":" << quote << ",\"fixed_point_scale\":100000,\"default_duplicate_name\":" << (duplicate ? json_quote(draft_name) : "null") << '}';
    return o.str();
}
// XP object +0x10 is current army XP; +0x18 is its daily gain.
// Filled from the installed PE, not live memory. Includes GUI duplicate and both
// complete command paths, country/handle identity and normal XP conversion.
bool pins(A image) {
    return iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90") &&
        iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec30803d707fa80200488bd9") &&
        iron::sidecar::pin(image, 0x2284870, "4883ec288b013d681200007624488b056cb32701") &&
        iron::sidecar::pin(image, 0x7171e0, "488b8188150000c3cccccccccccccccc488b4130") &&
        iron::sidecar::pin(image, 0x2572db0, "40534883ec304c8b02488bd9498bc048c1f80f48") &&
        iron::sidecar::pin(image, 0x726e60, "4c8944241848894c240855535657415441554156") &&
        iron::sidecar::pin(image, 0xbf57f0, "40534883ec20488bd94881c1d40100008339007e") &&
        iron::sidecar::pin(image, 0x172ac10, "48895c242048894c24085556574883ec20410fb6") &&
        iron::sidecar::pin(image, 0x1730320, "48895c24084889742410574883ec40498bd8488b") &&
        iron::sidecar::pin(image, 0x172d120, "48895c2418488974242055574156488d6c24b948") &&
        iron::sidecar::pin(image, 0x172cb90, "48895c2410488974241848897c242041564883ec") &&
        iron::sidecar::pin(image, 0x172ae00, "48895c2408574883ec20488bd933ff4889b9d808") &&
        iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085") &&
        iron::sidecar::pin(image, 0x1c2b7d0, "48895c2410488974241848894c2408574883ec30") &&
        iron::sidecar::pin(image, 0x1c2b8f0, "48894c2408534883ec30488bd9c6410800c7410c") &&
        iron::sidecar::pin(image, 0x138c640, "48895c2408574883ec20488d05a7a86901488bf9") &&
        iron::sidecar::pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9488901f6") &&
        iron::sidecar::pin(image, 0x1c2bd70, "48895c24084889742410574881ec70020000488b") &&
        iron::sidecar::pin(image, 0x1c2dbf0, "48895c24104889742420574883ec2033c0488bf9") &&
        iron::sidecar::pin(image, 0x1c2dce0, "40534883ec20488d5928488bcbe82ed1b1fe84c0") &&
        iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccc") &&
        iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90") &&
        iron::sidecar::pin(image, 0x172f2a3, "488d8c2488000000e840d5ffff4c8b004c03c348") &&
        iron::sidecar::pin(image, 0x1db3e57, "488bd7488bc8e88e7ae7ff488bf0eb03488bf3b9") &&
        iron::sidecar::pin(image, 0x1c2c230, "498bcfe8a8afaefe488bd8488b95c8000000488d") &&
        iron::sidecar::pin(image, 0x1c2c8fd, "488d481848895c2450e8d5dcfbfe8b08894c2448");
}
const char* __cdecl callback(A image, const char* payload) { static thread_local std::string result; result = image == registered_image ? operation(image, payload) : failure("image base mismatch"); return result.c_str(); }
DWORD WINAPI initialize(void*) {
    registered_image = reinterpret_cast<A>(GetModuleHandleW(nullptr));
    auto b = GetModuleHandleW(L"iron_bridge.dll"); auto add = b ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(b, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    if (!pins(registered_image)) return 13;
    return add("native_division_template_v3", callback);
}
}
#ifndef IRON_DIVISION_TEMPLATE_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) { DisableThreadLibraryCalls(module); auto t = CreateThread(nullptr, 0, iron::division_template::initialize, nullptr, 0, nullptr); if (!t) return FALSE; CloseHandle(t); }
    return TRUE;
}
#endif

