#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
constexpr std::uintptr_t request_leave_dialog = 0xe38e40, confirm_leave_dialog = 0x19069f0;
std::uintptr_t image{};

template<class T>
bool read(std::uintptr_t address, T& value) {
    SIZE_T size{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(address),
                             &value, sizeof(value), &size) && size == sizeof(value);
}
std::uintptr_t ptr(std::uintptr_t address) {
    std::uintptr_t value{};
    return read(address, value) ? value : 0;
}
bool is(std::uintptr_t object, std::uintptr_t type) { return object && ptr(object) == image + type; }

struct Gameplay { std::uintptr_t idler{}, popups{}; int date{}, country{}; };
Gameplay gameplay() {
    const auto app = ptr(image + 0x3500298);
    const auto idler = ptr(image + 0x33ddb10);
    const auto world = ptr(image + 0x33dd6b0);
    if (!is(app, 0x2796308) || !is(idler, 0x29e58d8) || ptr(app + 0x38) != idler ||
        !is(world, 0x279f168)) return {};
    const auto interface = ptr(idler + 0x6b8);
    const auto popup_manager = ptr(idler + 0x4f8);
    unsigned char blocked{}, returning{}, paused{};
    std::uint32_t flags{};
    int date{}, country{};
    if (!interface || ptr(interface + 0x180) != idler || !is(popup_manager, 0x29c7580) ||
        !read(idler + 0x928, blocked) || blocked != 0 || !read(idler + 0x789, returning) || returning ||
        !read(idler + 0x6c1, paused) || paused != 1 || !read(world + 0xc0, flags) || (flags & 1) ||
        !read(world + 0x468, date) || date <= 0 || !read(world + 0x520, country) || country <= 0) return {};
    return {idler, popup_manager, date, country};
}

struct Queue { std::uintptr_t data{}; int capacity{}, count{}; };
bool queue(std::uintptr_t manager, Queue& out) {
    return read(manager + 0xd48, out) && out.count >= 0 && out.count <= out.capacity &&
        out.count <= 128 && (!out.count || out.data);
}
bool positive(std::string_view value, int& target) {
    auto parsed = std::from_chars(value.data(), value.data() + value.size(), target);
    return parsed.ec == std::errc{} && parsed.ptr == value.data() + value.size() && target > 0;
}
bool is_leave_popup(std::uintptr_t popup, std::uintptr_t idler) {
    int mode{};
    return is(popup, 0x2a88fa0) && ptr(popup + 0x5e8) == idler &&
        read(popup + 0x1180, mode) && mode == 3;
}
std::uintptr_t entry(const Queue& q, int i) { return ptr(q.data + static_cast<std::uintptr_t>(i) * 8); }
std::string result(std::string_view input) {
    const auto game = gameplay();
    if (input == "status")
        return std::string("{\"ok\":true,\"return_to_menu\":true,\"ready\":") +
            (game.idler ? "true" : "false") + ",\"date_raw\":" + std::to_string(game.date) +
            ",\"country_index\":" + std::to_string(game.country) + "}";
    if (!input.starts_with("leave ")) return "{\"ok\":false,\"error\":\"expected leave and paused checkpoint identity\"}";
    const auto args = input.substr(sizeof("leave ") - 1);
    const auto split = args.find(' ');
    int date{}, country{};
    Queue before{}, after{};
    if (split == args.npos || !positive(args.substr(0, split), date) || !positive(args.substr(split + 1), country) ||
        !game.idler || date != game.date || country != game.country || !queue(game.popups, before))
        return "{\"ok\":false,\"error\":\"actual paused normal gameplay does not match the exit checkpoint\"}";
    for (int i = 0; i < before.count; ++i)
        if (is_leave_popup(entry(before, i), game.idler))
            return "{\"ok\":false,\"error\":\"an existing return-to-menu dialog is already pending\"}";

    // Mode 3 is the normal career overview's confirmed return-to-menu path.
    // Operate only the exact confirmation this call appended, never another modal.
    reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + request_leave_dialog)(game.idler);
    if (!queue(game.popups, after) || after.count != before.count + 1)
        return "{\"ok\":false,\"error\":\"return-to-menu dialog was not identified; inspect state before any further action\"}";
    const auto dialog = entry(after, before.count);
    if (!is_leave_popup(dialog, game.idler))
        return "{\"ok\":false,\"error\":\"unrecognized new dialog; return not confirmed\"}";
    const bool confirmed = reinterpret_cast<bool(__fastcall*)(std::uintptr_t)>(image + confirm_leave_dialog)(dialog);
    if (!confirmed) return "{\"ok\":false,\"error\":\"normal return-to-menu confirmation did not acknowledge\"}";
    return "{\"ok\":true,\"submitted\":true,\"mode\":\"return_to_menu\",\"date_raw\":" +
        std::to_string(date) + ",\"country_index\":" + std::to_string(country) + "}";
}
const char* __cdecl dispatch(std::uintptr_t base, const char* payload) {
    static thread_local std::string response;
    response = base == image && payload ? result(payload) : "{\"ok\":false,\"error\":\"image mismatch\"}";
    return response.c_str();
}
DWORD WINAPI initialize(void*) {
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto build = iron::game_build::identify(iron::sidecar::hash_file(path));
    if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0xe38e40, "80b928090000007511488b89b8060000") ||
        !pin(image, 0xbb9560, "48895c24104889742418574883ec208b") ||
        !pin(image, 0x19069f0, "40534883ec208b9180110000488bd985")) return 13;
    return add("native_session_exit_v1", dispatch);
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
