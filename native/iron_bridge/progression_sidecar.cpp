#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <array>
#include <cstring>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "bridge_api.h"
#include "command_progression.hpp"
#include "sidecar_pins.hpp"

#ifndef IRON_PROGRESSION_VERSION
#define IRON_PROGRESSION_VERSION 2
#endif

namespace {
using Address = std::uintptr_t;
#if IRON_PROGRESSION_VERSION == 2
constexpr const char* kOperation = "native_progression_exp_v2";
#elif IRON_PROGRESSION_VERSION == 3
constexpr const char* kOperation = "native_progression_v3";
#elif IRON_PROGRESSION_VERSION == 4
constexpr const char* kOperation = "native_progression_v4";
#else
#error IRON_PROGRESSION_VERSION must be 2, 3 or 4
#endif
Address image{};

template <class T>
bool read(Address address, T& value) {
    SIZE_T received{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                                        &value, sizeof(value), &received) && received == sizeof(value);
}

struct NativeString {
    char text[16]{};
    std::uint64_t size{};
    std::uint64_t capacity{15};
};

NativeString native_string(std::string_view value) {
    NativeString result{};
    result.size = value.size();
    if (value.size() < sizeof(result.text)) {
        std::memcpy(result.text, value.data(), value.size());
    } else {
        const char* data = value.data();
        std::memcpy(result.text, &data, sizeof(data));
        result.capacity = value.size();
    }
    return result;
}

bool read_string(Address address, std::string& value) {
    struct Layout { char inline_data[16]{}; std::uint64_t size{}, capacity{}; } text{};
    if (!read(address, text) || text.size > 4096 || text.capacity < text.size || text.capacity > 65536) return false;
    value.assign(static_cast<std::size_t>(text.size), '\0');
    if (!text.size) return true;
    if (text.capacity <= 15) {
        std::memcpy(value.data(), text.inline_data, value.size());
        return true;
    }
    Address data{};
    std::memcpy(&data, text.inline_data, sizeof(data));
    SIZE_T received{};
    return data && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
                                     value.data(), value.size(), &received) && received == value.size();
}

bool engine_id(std::string_view value) {
    if (value.empty() || value.size() > 200) return false;
    for (const char c : value) {
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '_' || c == '.' || c == '-')) return false;
    }
    return true;
}

bool parse_country(std::string_view tag, std::array<unsigned char, 16>& native_tag, int& country) {
    if (tag.size() != 3 || !std::all_of(tag.begin(), tag.end(), [](char c) { return c >= 'A' && c <= 'Z'; })) return false;
    const auto text = native_string(tag);
    using Parse = void*(__fastcall*)(void*, const NativeString*);
    if (!reinterpret_cast<Parse>(image + 0x1168ae0)(native_tag.data(), &text)) return false;
    std::memcpy(&country, native_tag.data(), sizeof(country));
    return country > 0;
}

#if IRON_PROGRESSION_VERSION >= 3
bool in_image_range(Address pointer, Address begin_rva, Address end_rva) {
    return pointer >= image + begin_rva && pointer < image + end_rva;
}
#endif

bool native_read(void*, std::string_view tag, iron::ProgressionSnapshot& out) {
    out = {};
    out.country_tag = std::string(tag);
    if (!parse_country(tag, out.native_tag, out.country)) return false;

    Address state{}, country_table{}, country{}, country_vtable{}, idler{}, idler_vtable{};
    Address palette{}, progress{}, progress_vtable{}, political_manager{}, political_owner{};
    int country_count{}, country_index{};
    unsigned char paused{};
    if (!read(image + 0x33dd6b0, state) || !state ||
        !read(state + 0x310, country_table) || !country_table ||
        !read(state + 0x31c, country_count) || country_count <= out.country || country_count > 10000 ||
        !read(country_table + static_cast<Address>(out.country) * sizeof(Address), country) || !country ||
        !read(country, country_vtable) || country_vtable != image + 0x2864730 ||
        !read(country + 8, country_index) || country_index != out.country ||
        !read(state + 0x520, out.played) || out.played != country_index ||
        !read(state + 0x468, out.date_raw) || out.date_raw <= 0 ||
        !read(image + 0x33ddb10, idler) || !idler ||
        !read(idler, idler_vtable) || idler_vtable != image + 0x29e58d8 ||
        !read(idler + 0x6c1, paused) || paused > 1 ||
        !read(country + 0x1378, palette) || !palette ||
        !read(palette, country_vtable) || country_vtable != image + 0x2863c08 ||
        !read(country + 0x1380, progress) || !progress ||
        !read(progress, progress_vtable) || progress_vtable != image + 0x27b7ad8) return false;

    Address owner{};
    if (!read(progress + 8, owner) || owner != country ||
        !read(country + 0xf90, political_manager) || !political_manager ||
        !read(political_manager + 0xc8, political_owner) || political_owner != country ||
        !read(political_manager + 0xe0, out.political_power_raw)) return false;
    out.paused = paused == 1;
    out.country_palette = palette;

    Address regular_focus{};
    if (!read(progress + 0x10, regular_focus)) return false;
    if (regular_focus) {
        Address vtable{};
        if (!read(regular_focus, vtable) ||
            (vtable != image + 0x27b7990 && vtable != image + 0x27b7b28) ||
            !read_string(regular_focus + 0x18, out.regular_focus_id) || !engine_id(out.regular_focus_id)) return false;
        out.has_regular_focus = true;
    }

    Address active_focus{};
    if (!read(progress + 0x18, active_focus)) return false;
    if (active_focus) {
        Address vtable{}, owner_palette{};
        if (!read(active_focus, vtable) || vtable != image + 0x2863c58 ||
            !read(active_focus + 8, owner_palette) || owner_palette != palette ||
            !read_string(active_focus + 0x18, out.continuous_focus_id) || !engine_id(out.continuous_focus_id)) return false;
        out.has_continuous_focus = true;
    }

    Address database{}, database_vtable{}, data{};
    int count{};
    if (!read(image + 0x33dd2a0, database) || !database ||
        !read(database, database_vtable) || database_vtable != image + 0x2863cd8 ||
        !read(database + 0x30, data) || !read(database + 0x3c, count) ||
        count < 0 || count > 100000 || (count && !data)) return false;
    std::vector<Address> pointers(static_cast<std::size_t>(count));
    SIZE_T received{};
    if (count && (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data), pointers.data(),
                                    pointers.size() * sizeof(Address), &received) ||
                  received != pointers.size() * sizeof(Address))) return false;
    std::vector<Address> seen;
    seen.reserve(pointers.size());
    out.continuous_focuses.reserve(pointers.size());
    for (const auto pointer : pointers) {
        Address vtable{}, owner_palette{};
        if (!pointer || std::find(seen.begin(), seen.end(), pointer) != seen.end() ||
            !read(pointer, vtable) || vtable != image + 0x2863c58 ||
            !read(pointer + 8, owner_palette)) return false;
        iron::ContinuousFocus focus;
        focus.pointer = pointer;
        focus.palette = owner_palette;
        focus.palette_matches = owner_palette == palette;
        if (!read_string(pointer + 0x18, focus.id) || !engine_id(focus.id) ||
            !read_string(pointer + 0x38, focus.name)) return false;
#if IRON_PROGRESSION_VERSION >= 3
        if (!read(pointer + 0x358, focus.daily_cost_raw)) return false;
        focus.daily_cost_known = true;
#endif
        seen.push_back(pointer);
        out.continuous_focuses.push_back(std::move(focus));
    }
    out.continuous_focus_database_complete = true;
    return true;
}

bool lookup_focus(void*, const iron::ProgressionSnapshot& snapshot, std::string_view id,
                  iron::ContinuousFocus& out) {
    Address database{}, vtable{};
    if (!read(image + 0x33dd2a0, database) || !database ||
        !read(database, vtable) || vtable != image + 0x2863cd8) return false;
    using Lookup = void*(__fastcall*)(void*, const char*);
    const std::string key(id);
    const auto pointer = reinterpret_cast<Address>(reinterpret_cast<Lookup>(image + 0x709c00)(
        reinterpret_cast<void*>(database), key.c_str()));
    if (!pointer) return false;
    const auto match = std::find_if(snapshot.continuous_focuses.begin(), snapshot.continuous_focuses.end(),
        [&](const auto& focus) { return focus.pointer == pointer; });
    if (match == snapshot.continuous_focuses.end() || match->id != id) return false;
    out = *match;
    return true;
}

struct BuiltCommand {
    void* pointer{};
    bool verified{};
};

BuiltCommand construct_command(const iron::ProgressionSnapshot& state,
                               const iron::ContinuousFocus* target,
                               iron::ContinuousFocusAction action) {
    const bool set = action == iron::ContinuousFocusAction::set;
    if ((set && (!target || !target->pointer)) || (!set && target)) return {};
    using Allocate = void*(__fastcall*)(std::size_t);
    void* command = reinterpret_cast<Allocate>(image + 0x25a01dc)(set ? 0x38 : 0x30);
    if (!command) return {};
    if (set) {
        using Constructor = void*(__fastcall*)(void*, const void*, void*);
        reinterpret_cast<Constructor>(image + 0x11d09c0)(command, state.native_tag.data(),
                                                          reinterpret_cast<void*>(target->pointer));
    } else {
        using Constructor = void*(__fastcall*)(void*, const void*);
        reinterpret_cast<Constructor>(image + 0x11ce6c0)(command, state.native_tag.data());
    }

    const auto address = reinterpret_cast<Address>(command);
    Address command_vtable{}, command_target{};
    int command_country{};
    bool verified = read(address, command_vtable) &&
        command_vtable == image + (set ? 0x2a12b08 : 0x2a12bc8) &&
        read(address + 0x28, command_country) && command_country == state.country;
    if (set) verified = verified && read(address + 0x30, command_target) &&
        command_target == target->pointer;
    return {command, verified};
}

void destroy_command(void* command, iron::ContinuousFocusAction action) {
    using Destroy = void*(__fastcall*)(void*, unsigned);
    reinterpret_cast<Destroy>(image + (action == iron::ContinuousFocusAction::set ? 0xe220f0 : 0x244930))(
        command, 1);
}

bool command_can_execute(void* command, iron::ContinuousFocusAction action) {
    if (action == iron::ContinuousFocusAction::set) {
        using CanExecute = bool(__fastcall*)(void*, void*);
        return reinterpret_cast<CanExecute>(image + 0x11f26e0)(command, nullptr);
    }
    using CanExecute = bool(__fastcall*)(void*);
    return reinterpret_cast<CanExecute>(image + 0x11efff0)(command);
}

bool probe_can_execute(const iron::ProgressionSnapshot& state,
                       const iron::ContinuousFocus& focus, bool& result) {
    const auto built = construct_command(state, &focus, iron::ContinuousFocusAction::set);
    if (!built.pointer) return false;
    if (!built.verified) {
        destroy_command(built.pointer, iron::ContinuousFocusAction::set);
        return false;
    }
    result = command_can_execute(built.pointer, iron::ContinuousFocusAction::set);
    destroy_command(built.pointer, iron::ContinuousFocusAction::set);
    return true;
}

#if IRON_PROGRESSION_VERSION >= 3
bool evaluate_trigger(Address focus, Address offset, Address scope, bool& result) {
    Address vtable{}, evaluator{};
    const Address object = focus + offset;
    // Trigger objects are game-owned. Invoke only a virtual evaluator inside the pinned image.
    if (!read(object, vtable) || !in_image_range(vtable, 0x2785000, 0x310cf92) ||
        !read(vtable + 0x18, evaluator) || !in_image_range(evaluator, 0x1000, 0x2784d48)) return false;
    using Evaluate = bool(__fastcall*)(void*, void*);
    result = reinterpret_cast<Evaluate>(evaluator)(reinterpret_cast<void*>(object),
                                                   reinterpret_cast<void*>(scope));
    return true;
}

bool same_snapshot_identity(const iron::ProgressionSnapshot& left,
                            const iron::ProgressionSnapshot& right) {
    if (left.country != right.country || left.played != right.played ||
        left.date_raw != right.date_raw || left.paused != right.paused ||
        left.country_tag != right.country_tag || left.native_tag != right.native_tag ||
        left.country_palette != right.country_palette ||
        left.has_regular_focus != right.has_regular_focus ||
        left.regular_focus_id != right.regular_focus_id ||
        left.has_continuous_focus != right.has_continuous_focus ||
        left.continuous_focus_id != right.continuous_focus_id ||
        left.political_power_raw != right.political_power_raw ||
        left.continuous_focuses.size() != right.continuous_focuses.size()) return false;
    for (std::size_t i = 0; i < left.continuous_focuses.size(); ++i) {
        const auto& a = left.continuous_focuses[i];
        const auto& b = right.continuous_focuses[i];
        if (a.pointer != b.pointer || a.palette != b.palette || a.id != b.id ||
            a.name != b.name || a.daily_cost_raw != b.daily_cost_raw) return false;
    }
    return true;
}

bool native_diagnose(void*, iron::ProgressionSnapshot& snapshot) {
    iron::ProgressionSnapshot current;
    if (!native_read(nullptr, snapshot.country_tag, current) || !same_snapshot_identity(snapshot, current)) return false;

    alignas(16) std::array<unsigned char, 0xb0> scope{};
    using ScopeCtor = void(__fastcall*)(void*, int);
    using ScopeCountry = void(__fastcall*)(void*, const int*, unsigned char);
    using ScopeDestroy = void(__fastcall*)(void*);
    reinterpret_cast<ScopeCtor>(image + 0x57bee0)(scope.data(), 0);
    const auto destroy_scope = reinterpret_cast<ScopeDestroy>(image + 0x57c5f0);
    Address scope_vtable{};
    int scoped_country{};
    bool scope_valid = read(reinterpret_cast<Address>(scope.data()), scope_vtable) &&
        scope_vtable == image + 0x2852168;
    if (scope_valid) {
        reinterpret_cast<ScopeCountry>(image + 0x581970)(scope.data(), &current.country, 1);
        scope_valid = read(reinterpret_cast<Address>(scope.data()) + 8, scoped_country) &&
            scoped_country == current.country;
    }
    if (!scope_valid) {
        destroy_scope(scope.data());
        return false;
    }

    for (auto& focus : current.continuous_focuses) {
        focus.available_known = evaluate_trigger(focus.pointer, 0xd8,
            reinterpret_cast<Address>(scope.data()), focus.available);
        focus.enabled_known = evaluate_trigger(focus.pointer, 0x130,
            reinterpret_cast<Address>(scope.data()), focus.enabled);
        focus.can_execute_known = probe_can_execute(current, focus, focus.can_execute);
    }
    destroy_scope(scope.data());
    snapshot = std::move(current);
    return true;
}
#endif

bool native_command(void*, const iron::ProgressionSnapshot& baseline, const iron::ContinuousFocus* target,
                    iron::ContinuousFocusAction action, bool post, iron::ProgressionCommandResult& out) {
    iron::ProgressionSnapshot current;
    if (!native_read(nullptr, baseline.country_tag, current) ||
        current.country != baseline.country || current.played != baseline.played ||
        current.date_raw != baseline.date_raw || current.paused != baseline.paused ||
        current.has_regular_focus != baseline.has_regular_focus ||
        current.regular_focus_id != baseline.regular_focus_id ||
        current.has_continuous_focus != baseline.has_continuous_focus ||
        current.continuous_focus_id != baseline.continuous_focus_id ||
        current.political_power_raw != baseline.political_power_raw ||
        current.country_palette != baseline.country_palette) return false;

    Address idler{}, idler_vtable{};
    if (!read(image + 0x33ddb10, idler) || !idler ||
        !read(idler, idler_vtable) || idler_vtable != image + 0x29e58d8) return false;
    if (!post) {
        unsigned char paused{};
        if (!read(idler + 0x6c1, paused) || paused != 1) return false;
    }

    Address target_pointer{};
    if (action == iron::ContinuousFocusAction::set) {
        if (!target || !target->pointer) return false;
        iron::ContinuousFocus fresh_target;
        if (!lookup_focus(nullptr, current, target->id, fresh_target) ||
            fresh_target.pointer != target->pointer || fresh_target.id != target->id) return false;
        target_pointer = fresh_target.pointer;
    } else if (target) {
        return false;
    }

    const auto set = action == iron::ContinuousFocusAction::set;
    iron::ContinuousFocus resolved_target;
    const iron::ContinuousFocus* command_target = nullptr;
    if (set) {
        const auto found = std::find_if(current.continuous_focuses.begin(), current.continuous_focuses.end(),
            [&](const auto& focus) { return focus.pointer == target_pointer; });
        if (found == current.continuous_focuses.end()) return false;
        resolved_target = *found;
        command_target = &resolved_target;
    }
    const auto built = construct_command(current, command_target, action);
    if (!built.pointer) return false;
    out.constructed_verified = built.verified;
    if (!out.constructed_verified) {
        destroy_command(built.pointer, action);
        return false;
    }
    out.can_execute = command_can_execute(built.pointer, action);
    if (!post || !out.can_execute) {
        destroy_command(built.pointer, action);
        return true;
    }

    using GetQueue = void*(__fastcall*)(void*);
    auto* queue = reinterpret_cast<GetQueue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) {
        destroy_command(built.pointer, action);
        return false;
    }
    using Post = bool(__fastcall*)(void*, void*, unsigned char);
    out.posted = true;
    out.queue_accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, built.pointer, 0);
    // Normal Post transfers ownership even when the queue rejects the command.
    return true;
}

const char* __cdecl callback(Address base, const char* payload) {
    static thread_local std::string result;
    if (base != image) return "{\"ok\":false,\"ready\":false,\"error\":\"image mismatch\"}";
#if IRON_PROGRESSION_VERSION >= 3
    iron::ProgressionApi api{nullptr, native_read, lookup_focus, native_command, native_diagnose};
#else
    iron::ProgressionApi api{nullptr, native_read, lookup_focus, native_command};
#endif
    result = iron::progression_command(api, payload ? payload : "");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;

    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, static_cast<DWORD>(sizeof(path) / sizeof(path[0]))) ||
        iron::sidecar::hash_file(path) !=
            "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;

    if (!iron::sidecar::pin(image, 0x11d09c0, "488d0541218401c64108004533c9") ||
        !iron::sidecar::pin(image, 0x11f26e0, "40534883ec20488b59304885db") ||
        !iron::sidecar::pin(image, 0x11e59c0, "40534883ec20488bd94883c128") ||
        !iron::sidecar::pin(image, 0x11ce6c0, "488d0501458401c64108004533c0") ||
        !iron::sidecar::pin(image, 0x11efff0, "40534883ec20488d5928488bcb") ||
        !iron::sidecar::pin(image, 0x11e0720, "4883ec284883c128e8636fa2ff") ||
        !iron::sidecar::pin(image, 0x709c00, "405341564883ec280fb602") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901") ||
        !iron::sidecar::pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9488901") ||
        !iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430")) return 13;
#if IRON_PROGRESSION_VERSION >= 3
    if (!iron::sidecar::pin(image, 0x709430, "48895c2410574881ecd0000000488bda") ||
        !iron::sidecar::pin(image, 0x591410, "40534883ec20488bd9e842010000488d") ||
        !iron::sidecar::pin(image, 0x594370, "48895c2408555657488dac2490feffff") ||
        !iron::sidecar::pin(image, 0x57bee0, "33d2488d057f622d02488901895108c7") ||
        !iron::sidecar::pin(image, 0x581970, "48895c2408574883ec20488bfa488bd9") ||
        !iron::sidecar::pin(image, 0x57c5f0, "40534883ec20488d056b5b2d02488bd9") ||
        !iron::sidecar::pin(image, 0x70ab9b, "49c78658030000a0860100") ||
        !iron::sidecar::pin(image, 0x70b18d, "488d9158030000488bcf") ||
        !iron::sidecar::pin(image, 0x2547ea0, "48895c2410565741564883ec3033db48")) return 14;
#endif
    return add(kOperation, callback);
}

}  // namespace

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}

