#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace {
constexpr std::uintptr_t switch_mode = 0xab8110;
struct Mode { std::string_view name; int native_id; };
constexpr Mode modes[] = {
    {"default", 0}, {"air", 1}, {"naval", 2}, {"supply", 5}, {"resistance", 6},
    {"compliance", 7}, {"resources", 8}, {"factions", 10}, {"terrain", 15},
    {"infrastructure", 16},
};
std::uintptr_t image{};

template<class T> bool read(std::uintptr_t address, T& out) {
    SIZE_T got{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(address),
                             &out, sizeof(out), &got) && got == sizeof(out);
}
std::uintptr_t pointer(std::uintptr_t address) {
    std::uintptr_t value{};
    return read(address, value) ? value : 0;
}
bool is(std::uintptr_t object, std::uintptr_t type) { return object && pointer(object) == image + type; }
std::string error(const char* message) { return "{\"ok\":false,\"error\":\"" + std::string(message) + "\"}"; }
struct Frame {
    std::uintptr_t interface{};
    int date{}, player{};
    bool paused{}, hud_hidden{};
};
Frame frame() {
    const auto app = pointer(image + 0x3500298);
    const auto idler = pointer(image + 0x33ddb10);
    const auto world = pointer(image + 0x33dd6b0);
    if (!is(app, 0x2796308) || !is(idler, 0x29e58d8) || pointer(app + 0x38) != idler ||
        !is(world, 0x279f168)) return {};
    Frame out;
    out.interface = pointer(idler + 0x6b8);
    unsigned char paused{}, hidden{};
    if (!out.interface || pointer(out.interface + 0x180) != idler ||
        !read(idler + 0x6c1, paused) || paused > 1 ||
        !read(image + 0x33ddb19, hidden) || hidden > 1 ||
        !read(world + 0x468, out.date) || out.date <= 0 ||
        !read(world + 0x520, out.player) || out.player <= 0) return {};
    out.paused = paused == 1;
    out.hud_hidden = hidden == 1;
    return out;
}
struct Map {
    std::uintptr_t dispatcher{};
    int current{-1};
};
Map map(const Frame& current) {
    if (!current.interface || !is(pointer(current.interface + 0x228), 0x2a51e68)) return {};
    const auto dispatcher = pointer(image + 0x33e7818);
    const auto mode_state = pointer(image + 0x33ead00);
    int id{};
    if (!is(dispatcher, 0x29bbc08) || !mode_state ||
        pointer(dispatcher + 8) != mode_state || !read(mode_state, id) || id < 0) return {};
    return {dispatcher, id};
}
const Mode* named(std::string_view key) {
    for (const auto& entry : modes)
        if (entry.name == key) return &entry;
    return nullptr;
}
std::string state(const Frame& current, const Map& active) {
    if (!active.dispatcher) return error("actual gameplay map mode is unavailable");
    std::string mode = "null";
    for (const auto& entry : modes)
        if (entry.native_id == active.current) mode = "\"" + std::string(entry.name) + "\"";
    return "{\"ok\":true,\"state\":{\"date_raw\":" + std::to_string(current.date) +
        ",\"country_index\":" + std::to_string(current.player) +
        ",\"paused\":" + (current.paused ? "true" : "false") +
        ",\"hud_hidden\":" + (current.hud_hidden ? "true" : "false") +
        ",\"map_mode\":" + mode + ",\"native_id\":" + std::to_string(active.current) + "}}";
}
bool number(std::string_view word, int& out) {
    const auto parsed = std::from_chars(word.data(), word.data() + word.size(), out);
    return parsed.ec == std::errc{} && parsed.ptr == word.data() + word.size() && out > 0;
}
#ifdef IRON_MAP_PROVINCE_PANEL
struct ProvincePanel {
    int interface_mode{-1};
    int province{};
    int state{};
    int controller{};
};

bool province_panel(const Frame& current, const Map& active, ProvincePanel& result) {
    if (!active.dispatcher || !current.paused || current.hud_hidden || active.current != 0 ||
        !read(current.interface + 0x3f0, result.interface_mode))
        return false;
    if (result.interface_mode == 0x17)
        return true;  // Ordinary overview: the cached panel fields are not displayed.
    if (result.interface_mode != 0)
        return false; // A different game panel owns the presentation.
    const auto panel = pointer(current.interface + 0xc8);
    if (!is(panel, 0x2a71ca0))
        return false;
    const auto province = pointer(panel + 0x600);
    const auto state = pointer(panel + 0x608);
    return is(province, 0x29ee358) && is(state, 0x29b4d58) &&
           pointer(province + 0xc0) == state &&
           read(province + 0xa4, result.province) && result.province > 0 &&
           read(province + 0x188, result.controller) &&
           read(state + 0x58, result.state) && result.state > 0;
}

std::uintptr_t own_land_province(std::uintptr_t world, int province_id, int controller_index) {
    int province_count{};
    const auto provinces = pointer(world + 0x2b0);
    if (!provinces || !read(world + 0x2bc, province_count) || province_count <= 0 ||
        province_count > 100000 || province_id <= 0 || province_id >= province_count)
        return 0;
    const auto province = pointer(provinces + static_cast<std::uintptr_t>(province_id) * 8);
    int actual_id{}, controller{};
    unsigned char geography{};
    const auto geometry = pointer(province + 0xb8);
    if (!is(province, 0x29ee358) || !read(province + 0xa4, actual_id) || actual_id != province_id ||
        !read(province + 0x188, controller) || controller != controller_index ||
        !is(pointer(province + 0xc0), 0x29b4d58) || !geometry ||
        !read(geometry + 0xd2, geography) || (geography & 1) == 0)
        return 0;
    return province;
}

std::string show_province(std::string_view arguments, const Frame& current, const Map& active) {
    std::array<std::string_view, 4> fields{};
    for (auto& field : fields) {
        const auto separator = arguments.find(' ');
        if ((separator == arguments.npos) != (&field == &fields.back()))
            return error("expected show_province OLD_OR_DASH NEW DATE COUNTRY");
        field = arguments.substr(0, separator);
        if (separator != arguments.npos) arguments.remove_prefix(separator + 1);
    }
    int expected{}, desired{}, date{}, controller{};
    ProvincePanel panel;
    if ((fields[0] != "-" && !number(fields[0], expected)) || !number(fields[1], desired) ||
        !number(fields[2], date) || !number(fields[3], controller) ||
        current.date != date || current.player != controller || !province_panel(current, active, panel))
        return error("requires the matching paused default map and ordinary province view");
    if (panel.province != expected || (panel.province > 0 && panel.controller != current.player))
        return error("current own province panel changed");
    const auto world = pointer(image + 0x33dd6b0);
    int pending_events{};
    std::uint8_t blocked{}, special{};
    if (!read(world + 0x56c, pending_events) || pending_events != 0 ||
        !read(current.interface + 0x3f9, blocked) || blocked != 0 ||
        !read(current.interface + 0x3fa, special) || special != 0)
        return error("normal province panel unavailable during an event or special view");
    const auto province = own_land_province(world, desired, current.player);
    if (!province) return error("select an exact own-controlled land province");
    if (desired == expected) return "{\"ok\":true,\"submitted\":false,\"already_desired\":true}";
    // Stock ordinary province selector opens or updates this details panel.
    // Its bool means input consumed, not whether the pane actually changed.
    reinterpret_cast<bool(__fastcall*)(std::uintptr_t, std::uintptr_t)>(image + 0xbbf9e0)(
        current.interface, province);
    return "{\"ok\":true,\"submitted\":true}";
}
#endif

std::string command(std::string_view input) {
    const auto current = frame();
    const auto active = map(current);
    if (input == "status") return state(current, active);
#ifdef IRON_MAP_PROVINCE_PANEL
    if (input == "province_panel_status") {
        ProvincePanel panel;
        if (!province_panel(current, active, panel))
            return error("ordinary province view unavailable");
        const bool own = panel.province > 0 && panel.controller == current.player;
        return "{\"ok\":true,\"state\":{\"date_raw\":" + std::to_string(current.date) +
            ",\"country_index\":" + std::to_string(current.player) +
            ",\"panel_open\":" + (panel.interface_mode == 0 ? "true" : "false") +
            ",\"province_id\":" + (own ? std::to_string(panel.province) : "null") +
            ",\"state_id\":" + (own ? std::to_string(panel.state) : "null") + "}}";
    }
    if (input.starts_with("show_province "))
        return show_province(input.substr(sizeof("show_province ") - 1), current, active);
#endif
    if (!input.starts_with("map_mode ")) return error("expected status or map_mode OLD NEW DATE COUNTRY");
    auto args = input.substr(sizeof("map_mode ") - 1);
    std::array<std::string_view, 4> parts{};
    for (std::size_t i = 0; i != parts.size(); ++i) {
        const auto split = args.find(' ');
        if ((split == args.npos) != (i + 1 == parts.size())) return error("expected map_mode OLD NEW DATE COUNTRY");
        parts[i] = args.substr(0, split);
        if (split != args.npos) args.remove_prefix(split + 1);
    }
    int date{}, player{};
    if (!number(parts[2], date) || !number(parts[3], player) || !active.dispatcher ||
        !current.paused || current.date != date || current.player != player)
        return error("requires the matching paused recording view");
    const auto* expected = named(parts[0]);
    const auto* desired = named(parts[1]);
    if (!expected || !desired) return error("unsupported recording map mode");
    if (expected->native_id != active.current) return error("recording map mode changed");
    if (desired == expected) return "{\"ok\":true,\"submitted\":false,\"already_desired\":true}";
    // Same visual dispatcher as the ordinary all-map-modes menu. Do not
    // dispatch disabled/DLC-specific, scripted or panel-owned temporary modes.
    reinterpret_cast<void(__fastcall*)(std::uintptr_t, int, bool)>(image + switch_mode)(
        active.dispatcher, desired->native_id, false);
    return "{\"ok\":true,\"submitted\":true}";
}
const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string response;
    response = base == image && payload ? command(payload) : error("image mismatch");
    return response.c_str();
}
DWORD WINAPI initialize(void*) {
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) ||
        iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0xab8110, "4056415541574883ec40450fb6e88bf2")) return 13;
#ifdef IRON_MAP_PROVINCE_PANEL
    if (!pin(image, 0xbbf9e0, "488bc448895810574883ec70488bfac6400800488bd9488d5018488bcfe86eb3") ||
        !pin(image, 0xbbfbb7, "488b8bc8000000488bd7e80a23c2004533c033d2488bcbe8edd5ffff0fb684") ||
        !pin(image, 0x17e1ed0, "40534883ec2048899100060000488bd94885d27409488b82c0000000eb0233c048898108060000e8") ||
        !pin(image, 0x17e1ba0, "40534883ec2048899100060000488bd94885d27409488b82c0000000eb0233c048898108060000e8"))
        return 14;
    return add("native_map_view_v2", callback);
#else
    return add("native_map_view_v1", callback);
#endif
}
}
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
