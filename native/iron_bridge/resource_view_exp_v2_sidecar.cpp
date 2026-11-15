#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <charconv>
#include <sstream>
#include <string>
#include <string_view>
#include <unordered_set>
#include <vector>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#ifdef IRON_RESOURCE_VIEW_TEST_HOST
extern bool IronResourceViewRead(std::uintptr_t, void*, std::size_t);
extern void* IronResourceViewFunction(std::uintptr_t);
#endif
namespace iron::resource_view {
using A = std::uintptr_t;
A image{};
template<class T> bool read(A p, T& value) {
#ifdef IRON_RESOURCE_VIEW_TEST_HOST
    return IronResourceViewRead(p, &value, sizeof(value));
#else
    SIZE_T n{};
    return p && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), &value, sizeof(value), &n) && n == sizeof(value);
#endif
}
template<class F> F engine(A b, A rva) {
#ifdef IRON_RESOURCE_VIEW_TEST_HOST
    (void)b; return reinterpret_cast<F>(IronResourceViewFunction(rva));
#else
    return reinterpret_cast<F>(b + rva);
#endif
}
std::string error(const char* message) { return std::string("{\"ok\":false,\"gameplay_command_posted\":false,\"error\":\"") + message + "\"}"; }
struct Tab { A pointer{}, resource{}; int index{}; };
struct Snapshot { A state{}, idler{}, view{}, selected{}; int date{}, selected_index{}; std::vector<Tab> tabs; };
bool inspect(A b, int own, Snapshot& s) {
    A table{}, country{}, holder{}, owner{}, vt{}, data{}; int count{}, total{}, capacity{}, played{}, actual{}; unsigned char paused{};
    if (own <= 0 || !read(b + 0x33dd6b0, s.state) || !read(s.state + 0x520, played) || played != own ||
        !read(s.state + 0x468, s.date) || !read(s.state + 0x310, table) || !read(s.state + 0x31c, total) || own >= total ||
        !read(table + A(own) * 8, country) || !read(country, vt) || vt != b + 0x2864730 || !read(country + 8, actual) || actual != own ||
        !read(b + 0x33ddb10, s.idler) || !read(s.idler, vt) || vt != b + 0x29e58d8 || !read(s.idler + 0x6c1, paused) || paused != 1 ||
        !read(s.idler + 0x6b8, holder) || !read(holder + 0x140, s.view) || !read(s.view, vt) || vt != b + 0x2a5b550 ||
        !read(s.view + 0x5f0, owner) || owner != s.idler || !read(s.view + 0x2278, data) ||
        !read(s.view + 0x2280, capacity) || !read(s.view + 0x2284, count) || count < 1 || count > 128 || capacity < count || capacity > 1024 ||
        !read(s.view + 0x22d8, s.selected)) return false;
    std::unordered_set<int> ids; bool found = false;
    for (int i = 0; i < count; ++i) {
        Tab tab; unsigned char tradable{};
        if (!read(data + A(i) * 8, tab.pointer) || !read(tab.pointer, vt) || vt != b + 0x2ad9070 ||
            !read(tab.pointer + 0xb88, owner) || owner != s.view || !read(tab.pointer + 0x20, tab.resource) ||
            !read(tab.resource, vt) || vt != b + 0x29ce150 || !read(tab.resource + 0xd8, tab.index) || tab.index < 0 ||
            !read(tab.resource + 0x10, tradable) || tradable != 1 || !ids.insert(tab.index).second) return false;
        if (tab.resource == s.selected) { s.selected_index = tab.index; found = true; }
        s.tabs.push_back(tab);
    }
    return found;
}
std::string operation(A b, std::string_view payload) {
    if (payload == "status") return R"({"ok":true,"operation":"native_resource_view_exp_v2","ready":false,"experimental":true,"normal_resource_tab_selection":true,"scope":"normal_trade_UI_only","gameplay_command_posted":false})";
    std::istringstream in{std::string(payload)}; std::string verb, extra; int own{}, date{}, previous{}, target{};
    if (!(in >> verb >> own) || (verb != "resources" && verb != "select")) return error("expected resources OWN or select OWN DATE PREVIOUS TARGET");
    if (verb == "select" && (!(in >> date >> previous >> target) || date <= 0 || previous < 0 || target < 0)) return error("invalid resource selection guard");
    if (in >> extra) return error("unexpected field");
    Snapshot before;
    if (!inspect(b, own, before)) return error("paused current-country normal resource tabs unavailable");
    bool called = false;
    if (verb == "select") {
        if (before.date != date || before.selected_index != previous) return error("trade view or date changed");
        const Tab* selected = nullptr;
        for (const auto& tab : before.tabs) if (tab.index == target) selected = &tab;
        if (!selected) return error("target absent from initialized normal resource tabs");
        // The ordinary resource-tab callback supplies its existing CTradeView.
        // This calls no gameplay constructor, queue, execution or effect setter.
        engine<void(__fastcall*)(void*)>(b, 0x1d4c960)(reinterpret_cast<void*>(selected->pointer));
        called = true;
    }
    Snapshot after;
    if (!inspect(b, own, after) || after.date != before.date || after.view != before.view ||
        after.tabs.size() != before.tabs.size() || (called && after.selected_index != target)) return error("normal resource selection outcome needs reconciliation");
    for (std::size_t i = 0; i < before.tabs.size(); ++i) if (before.tabs[i].resource != after.tabs[i].resource || before.tabs[i].pointer != after.tabs[i].pointer) return error("normal resource catalog changed");
    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"native_resource_view_exp_v2\",\"country_native_index\":" << own << ",\"date_raw\":" << after.date
        << ",\"selected_resource_native_index\":" << after.selected_index << ",\"normal_tab_callback_called\":" << (called ? "true" : "false")
        << ",\"scope\":\"normal_trade_UI_only\",\"gameplay_command_posted\":false,\"resource_indices\":[";
    for (std::size_t i = 0; i < after.tabs.size(); ++i) { if (i) out << ','; out << after.tabs[i].index; }
    out << "]}"; return out.str();
}
#ifndef IRON_RESOURCE_VIEW_TEST_HOST
const char* __cdecl callback(A base, const char* payload) {
    static thread_local std::string result; result = base == image ? operation(base, payload ? payload : "") : error("image mismatch"); return result.c_str();
}
DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<A>(GetModuleHandleW(nullptr)); auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    if (!iron::sidecar::pin(image, 0x1d4c960, "488b5120488b89880b0000e930b094ff") ||
        !iron::sidecar::pin(image, 0x16979a0, "40534883ec30488bd9483b91d8220000745a488b4130488991d8220000") ||
        !iron::sidecar::pin(image, 0x1697910, "48895c2408574883ec20488bf9488d158c206b00")) return 13;
    return add("native_resource_view_exp_v2", callback);
}
#endif
}
#ifndef IRON_RESOURCE_VIEW_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) { DisableThreadLibraryCalls(module); auto thread = CreateThread(nullptr, 0, iron::resource_view::initialize, nullptr, 0, nullptr); if (!thread) return FALSE; CloseHandle(thread); } return TRUE;
}
#endif
