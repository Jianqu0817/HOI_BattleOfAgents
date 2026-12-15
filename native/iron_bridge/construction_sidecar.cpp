#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <array>
#include <cstring>
#include <string>
#include <string_view>

#include "bridge_api.h"
#include "command_construction.hpp"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {

#ifdef IRON_CONSTRUCTION_V2
constexpr char kOperation[] = "native_construction_v2";
#else
constexpr char kOperation[] = "native_construction_exp_v1";
#endif

std::uintptr_t image{};

template <class T>
bool read(std::uintptr_t address, T& value) {
    SIZE_T bytes{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             &value, sizeof(value), &bytes) && bytes == sizeof(value);
}

bool native_read(void*, std::string_view tag, iron::ConstructionSnapshot& out) {
    struct NativeString {
        char text[16]{};
        std::uint64_t size{};
        std::uint64_t capacity{15};
    } name;
    std::memcpy(name.text, tag.data(), tag.size());
    name.size = tag.size();

    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    reinterpret_cast<Parse>(image + 0x1168ae0)(native_tag.data(), &name);
    std::memcpy(&out.country, native_tag.data(), sizeof(out.country));

    std::uintptr_t state{}, table{}, country{}, vtable{}, idler{}, manager{}, owner{}, data{};
    int country_count{}, country_index{}, queue_count{}, queue_capacity{};
    unsigned char paused{};
    if (out.country <= 0 ||
        !read(image + 0x33dd6b0, state) || !state ||
        !read(state + 0x310, table) || !table ||
        !read(state + 0x31c, country_count) || out.country >= country_count ||
        !read(table + static_cast<std::uintptr_t>(out.country) * sizeof(std::uintptr_t), country) || !country ||
        !read(country, vtable) || vtable != image + 0x2864730 ||
        !read(country + 8, country_index) || country_index != out.country ||
        !read(state + 0x520, out.played) ||
        !read(state + 0x468, out.date_raw) ||
        !read(image + 0x33ddb10, idler) || !idler ||
        !read(idler, vtable) || vtable != image + 0x29e58d8 ||
        !read(idler + 0x6c1, paused) || paused > 1 ||
        !read(country + 0xf68, manager) || !manager ||
        !read(manager + 0x2a8, owner) || owner != country ||
        !read(manager + 0x70, data) ||
        !read(manager + 0x78, queue_capacity) ||
        !read(manager + 0x7c, queue_count) ||
        queue_count < 0 || queue_count > 100000 || queue_capacity < queue_count ||
        (queue_count != 0 && !data)) {
        return false;
    }

    out.paused = paused == 1;
    out.lines.clear();
    out.lines.reserve(static_cast<std::size_t>(queue_count));
    for (int i = 0; i < queue_count; ++i) {
        iron::ConstructionLine line;
        std::uintptr_t line_owner{}, resolved{};
        if (!read(data + static_cast<std::uintptr_t>(i) * sizeof(std::uintptr_t), line.pointer) ||
            !line.pointer || !read(line.pointer, line.vtable) ||
            !read(line.pointer + 8, line.handle) || !line.handle ||
            !read(line.pointer + 0x20, line_owner) || line_owner != manager ||
            !read(line.pointer + 0x44, line.priority) || line.priority != i) {
            return false;
        }

        if (line.vtable == image + 0x29f8268) {
            line.kind = iron::GeneralLineKind::building;
            line.amount_known = read(line.pointer + 0x48, line.amount_raw) && line.amount_raw >= 0;
            if (!line.amount_known) return false;
        } else if (line.vtable == image + 0x29f8c60) {
            line.kind = iron::GeneralLineKind::ship_refit;
        } else if (line.vtable == image + 0x2aa4860) {
            line.kind = iron::GeneralLineKind::railway;
        } else {
            // A full list is the contract: don't publish a prefix with unknown entries omitted.
            return false;
        }

        using Resolve = void* (__fastcall*)(const std::uint64_t*);
        resolved = reinterpret_cast<std::uintptr_t>(
            reinterpret_cast<Resolve>(image + 0x2284870)(&line.handle));
        if (resolved != line.pointer) return false;
        for (const auto& old : out.lines) if (old.handle == line.handle) return false;
        out.lines.push_back(line);
    }
    return true;
}

bool native_command(void*, const iron::ConstructionLine& line,
                    iron::ConstructionAction action, int value, bool post,
                    iron::ConstructionCommandResult& out) {
    std::uintptr_t idler{}, current_vtable{};
    std::uint64_t current_handle{};
    if (!read(line.pointer, current_vtable) || current_vtable != line.vtable ||
        !read(line.pointer + 8, current_handle) || current_handle != line.handle ||
        !read(image + 0x33ddb10, idler) || !idler ||
        !read(idler, current_vtable) || current_vtable != image + 0x29e58d8) {
        return false;
    }

    using Allocate = void* (__fastcall*)(std::size_t);
    auto* command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0x38);
    if (!command) return false;

    const bool priority = action == iron::ConstructionAction::reorder;
    using Constructor = void* (__fastcall*)(void*, void*, int);
    reinterpret_cast<Constructor>(image + (priority ? 0x11cdac0 : 0x11d00f0))(
        command, reinterpret_cast<void*>(line.pointer), value);

    const auto address = reinterpret_cast<std::uintptr_t>(command);
    std::uintptr_t command_vtable{};
    std::uint64_t command_handle{};
    int command_value{};
    out.constructed_verified =
        read(address, command_vtable) &&
        command_vtable == image + (priority ? 0x2a11008 : 0x2a10c48) &&
        read(address + 0x28, command_handle) && command_handle == line.handle &&
        read(address + 0x30, command_value) && command_value == value;

    using Destroy = void* (__fastcall*)(void*, unsigned);
    const auto destroy = reinterpret_cast<Destroy>(image + 0xe220f0);
    if (!out.constructed_verified) {
        destroy(command, 1);
        return false;
    }

    using CanExecute = bool (__fastcall*)(void*, void*);
    out.can_execute = reinterpret_cast<CanExecute>(image + (priority ? 0x11ee6b0 : 0x11f17c0))(
        command, nullptr);
    if (!post || !out.can_execute) {
        destroy(command, 1);
        return true;
    }

    using GetQueue = void* (__fastcall*)(void*);
    auto* queue = reinterpret_cast<GetQueue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) {
        destroy(command, 1);
        return false;
    }
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    out.posted = true;
    out.queue_accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    // The normal Post path consumes the command even when the queue rejects it.
    return true;
}

const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    if (base != image) return "{\"ok\":false,\"ready\":false,\"error\":\"image mismatch\"}";
    iron::ConstructionApi api{nullptr, native_read, native_command};
    result = iron::construction_command(api, payload ? payload : "");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;

    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, static_cast<DWORD>(std::size(path)))) return 12;
    const auto* build = iron::game_build::identify(iron::sidecar::hash_file(path));
    if (!build) return 12;
#ifndef IRON_CONSTRUCTION_V2
    if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
    if (!iron::sidecar::pin(image, 0x11cdac0, "48895c241048894c2408574883ec30418bf8") ||
        !iron::sidecar::pin(image, 0x11ee6b0, "4883ec28837930007c13") ||
        !iron::sidecar::pin(image, 0x11df6c0, "48895c24104889742418574883ec20") ||
        !iron::sidecar::pin(image, 0x11d00f0, "48895c241048894c2408574883ec30418bf8") ||
        !iron::sidecar::pin(image, 0x11f17c0, "4883ec284883c128e863b0ffff84c00f95c0") ||
        !iron::sidecar::pin(image, 0x11e2f30, "40534883ec30488bd94883c128833900750a") ||
        !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d681200007624") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
        !iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901") ||
        !iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430")) {
        return 13;
    }
    return add(kOperation, callback);
}

}  // namespace

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
