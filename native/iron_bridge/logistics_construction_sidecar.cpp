#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <array>
#include <cstring>
#include <functional>
#include <string>
#include <string_view>
#include <unordered_set>
#include <utility>

#include "bridge_api.h"
#include "logistics_construction.hpp"
#include "sidecar_pins.hpp"

namespace {

#define IRON_CONSTRUCTION_ADD_OPERATION "native_logistics_construction_exp_v1"

std::uintptr_t image{};

template <class T>
bool read(std::uintptr_t address, T& value) {
    SIZE_T bytes{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             &value, sizeof(value), &bytes) && bytes == sizeof(value);
}

bool native_text(std::uintptr_t address, std::string& out) {
    struct NativeText { char inline_data[16]{}; std::uint64_t size{}; std::uint64_t capacity{}; } text;
    if (!read(address, text) || text.size > 4096 || text.capacity < text.size ||
        text.capacity > 65536 || (text.capacity > 15 && text.size == 0)) return false;
    out.assign(static_cast<std::size_t>(text.size), '\0');
    if (text.size == 0) return true;
    if (text.capacity <= 15) {
        if (text.size > sizeof(text.inline_data)) return false;
        std::memcpy(out.data(), text.inline_data, out.size());
        return true;
    }
    std::uintptr_t data{};
    std::memcpy(&data, text.inline_data, sizeof(data));
    SIZE_T bytes{};
    return data && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
                                     out.data(), out.size(), &bytes) && bytes == out.size();
}

bool native_catalog(void*, std::vector<iron::ConstructionBuildingCatalogItem>& out,
                    std::string& error) {
    std::uintptr_t database{}, vtable{}, data{};
    int count{};
    if (!read(image + 0x33dd268, database) || !database ||
        !read(database, vtable) || vtable != image + 0x28618b8 ||
        !read(database + 0x40, data) || !data ||
        !read(database + 0x4c, count) || count < 0 || count > 10000) {
        error = "CBuildingDatabase main template array unavailable";
        return false;
    }
    out.clear();
    std::unordered_set<int> ids;
    for (int i = 0; i < count; ++i) {
        std::uintptr_t candidate{}, candidate_vtable{};
        int id{};
        if (!read(data + static_cast<std::uintptr_t>(i) * sizeof(std::uintptr_t), candidate) || !candidate ||
            !read(candidate, candidate_vtable)) {
            error = "CBuildingDatabase contains an unreadable template entry";
            return false;
        }
        if (candidate_vtable == image + 0x2861a70) continue;
        if (candidate_vtable != image + 0x2861988 || !read(candidate + 8, id) || id <= 0) {
            error = "CBuildingDatabase contains an unknown or invalid template type";
            return false;
        }
        if (!ids.insert(id).second) {
            error = "building template IDs are not unique in CBuildingDatabase";
            return false;
        }
        iron::ConstructionBuildingCatalogItem item;
        item.building_type_id = id;
        if (!native_text(candidate + 0x210, item.localized_name) ||
            !native_text(candidate + 0x230, item.localized_plural)) {
            error = "building template localized name fields are unreadable";
            return false;
        }
        unsigned char reference_enabled{};
        int reference_province_kind{};
        if (!read(candidate + 0x20, reference_enabled) || reference_enabled > 1 ||
            !read(candidate + 0x2bc, reference_province_kind)) {
            error = "building reference type flags unavailable";
            return false;
        }
        item.state_applicable = reference_enabled && reference_province_kind <= 0;
        item.province_applicable = reference_enabled && reference_province_kind > 0;
        item.applicability_evidence = "native_reference_factory_type_only_not_current_executability";
        out.push_back(std::move(item));
    }
    if (out.empty()) {
        error = "CBuildingDatabase contains no real building templates";
        return false;
    }
    return true;
}

bool native_read(void*, std::string_view tag, iron::ConstructionSnapshot& out) {
    struct NativeString { char text[16]{}; std::uint64_t size{}; std::uint64_t capacity{15}; } name;
    std::memcpy(name.text, tag.data(), tag.size());
    name.size = tag.size();
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    reinterpret_cast<Parse>(image + 0x1168ae0)(native_tag.data(), &name);
    std::memcpy(&out.country, native_tag.data(), sizeof(out.country));

    std::uintptr_t game_state{}, table{}, country{}, vtable{}, idler{}, manager{}, owner{}, data{};
    int country_count{}, country_index{}, queue_count{}, queue_capacity{};
    unsigned char paused{};
    if (out.country <= 0 ||
        !read(image + 0x33dd6b0, game_state) || !game_state ||
        !read(game_state + 0x310, table) || !table ||
        !read(game_state + 0x31c, country_count) || out.country >= country_count ||
        !read(table + static_cast<std::uintptr_t>(out.country) * sizeof(std::uintptr_t), country) || !country ||
        !read(country, vtable) || vtable != image + 0x2864730 ||
        !read(country + 8, country_index) || country_index != out.country ||
        !read(game_state + 0x520, out.played) || !read(game_state + 0x468, out.date_raw) ||
        !read(image + 0x33ddb10, idler) || !idler ||
        !read(idler, vtable) || vtable != image + 0x29e58d8 ||
        !read(idler + 0x6c1, paused) || paused > 1 ||
        !read(country + 0xf68, manager) || !manager ||
        !read(manager + 0x2a8, owner) || owner != country ||
        !read(manager + 0x70, data) || !read(manager + 0x78, queue_capacity) ||
        !read(manager + 0x7c, queue_count) || queue_count < 0 || queue_count > 100000 ||
        queue_capacity < queue_count || (queue_count && !data)) {
        return false;
    }

    out.paused = paused == 1;
    out.lines.clear();
    out.lines.reserve(static_cast<std::size_t>(queue_count));
    std::unordered_set<std::uint64_t> handles;
    for (int i = 0; i < queue_count; ++i) {
        iron::ConstructionLine line;
        std::uintptr_t line_owner{}, resolved{};
        if (!read(data + static_cast<std::uintptr_t>(i) * sizeof(std::uintptr_t), line.pointer) ||
            !line.pointer || !read(line.pointer, line.vtable) ||
            !read(line.pointer + 8, line.handle) || !line.handle ||
            !read(line.pointer + 0x20, line_owner) || line_owner != manager ||
            !read(line.pointer + 0x44, line.priority) || line.priority != i) return false;
        if (line.vtable == image + 0x29f8268) {
            line.kind = iron::GeneralLineKind::building;
            line.amount_known = read(line.pointer + 0x48, line.amount_raw) && line.amount_raw >= 0;
            if (!line.amount_known) return false;
        } else if (line.vtable == image + 0x29f8c60) {
            line.kind = iron::GeneralLineKind::ship_refit;
        } else if (line.vtable == image + 0x2aa4860) {
            line.kind = iron::GeneralLineKind::railway;
        } else {
            return false;
        }
        using Resolve = void* (__fastcall*)(const std::uint64_t*);
        resolved = reinterpret_cast<std::uintptr_t>(
            reinterpret_cast<Resolve>(image + 0x2284870)(&line.handle));
        if (resolved != line.pointer || !handles.insert(line.handle).second) return false;
        out.lines.push_back(line);
    }
    return true;
}

bool native_targets(void*, const iron::ConstructionSnapshot& snapshot,
                    std::vector<iron::ConstructionLineTarget>& targets, std::string& error) {
    targets.clear();
    for (const auto& line : snapshot.lines) {
        if (line.kind != iron::GeneralLineKind::building) continue;
        std::uintptr_t building{}, vtable{}, building_template{}, context{};
        int instance_id{}, template_id{}, province_kind{}, context_location{}, context_slot{};
        unsigned char enabled{}, flags{};
        if (!read(line.pointer + 0x78, building) || !building || !read(building, vtable) || vtable != image + 0x2a065c8 ||
            !read(building + 8, instance_id) || !read(building + 0x1e0, building_template) || !building_template ||
            !read(building_template, vtable) || vtable != image + 0x2861988 || !read(building_template + 8, template_id) ||
            template_id <= 0 || template_id != instance_id || !read(building_template + 0x20, enabled) || enabled != 1 ||
            !read(building_template + 0x2bc, province_kind) || !read(building + 0x1d8, context) || !context ||
            !read(context + 0x68, flags) || !read(context + 0x6c, context_location) || !read(context + 0x70, context_slot)) {
            error = "building line target object identity unavailable";
            return false;
        }
        alignas(8) std::array<unsigned char, 0x18> reference{};
        using TargetGetter = void*(__fastcall*)(void*, void*);
        const auto returned = reinterpret_cast<TargetGetter>(image + 0x11632b0)(reinterpret_cast<void*>(building), reference.data());
        iron::ConstructionLineTarget target;
        const auto ref = reinterpret_cast<std::uintptr_t>(reference.data());
        target.handle = line.handle;
        target.amount_raw = line.amount_raw;
        if (returned != reference.data() || !read(ref, vtable) || vtable != image + 0x29ee730 ||
            !read(ref + 8, target.location_id) || !read(ref + 0xc, target.building_type_id) || target.building_type_id != template_id ||
            !read(ref + 0x10, target.slot_id) || target.slot_id < 0) {
            error = "normal building target getter returned an invalid reference";
            return false;
        }
        if (flags & 1) {
            if (province_kind <= 0 || target.location_id != context_location || target.location_id <= 0 || target.slot_id != 0) {
                error = "province line target reference disagrees with its native context"; return false;
            }
            target.location_kind = "province";
        } else if (context_slot > 0) {
            if (province_kind > 0 || target.location_id != -1 || target.slot_id != context_slot) {
                error = "slot line target reference disagrees with its native context"; return false;
            }
            target.location_kind = "slot";
        } else {
            if (province_kind > 0 || target.location_id != context_location || target.location_id <= 0 || target.slot_id != 0) {
                error = "state line target reference disagrees with its native context"; return false;
            }
            target.location_kind = "state";
        }
        targets.push_back(std::move(target));
    }
    return true;
}

bool native_add_guarded(const iron::ConstructionSnapshot& snapshot,
                        const iron::ConstructionAddRequest& request, bool post,
                        iron::ConstructionAddResult& out,
                        const std::function<bool()>& unchanged,
                        std::string_view expected_script_key = {}) {
    out.before_target_amount_raw = request.expected_target_amount_raw;
    auto reject = [&out](const char* reason) { out.error = reason; return true; };
    std::uintptr_t game_state{}, table{}, country{}, country_vtable{}, database{}, database_vtable{};
    int country_count{}, database_count{};
    if (!read(image + 0x33dd6b0, game_state) || !game_state ||
        !read(game_state + 0x310, table) || !table ||
        !read(game_state + 0x31c, country_count) || snapshot.country >= country_count ||
        !read(table + static_cast<std::uintptr_t>(snapshot.country) * sizeof(std::uintptr_t), country) || !country ||
        !read(country, country_vtable) || country_vtable != image + 0x2864730 ||
        !read(image + 0x33dd268, database) || !database ||
        !read(database, database_vtable) || database_vtable != image + 0x28618b8) {
        return reject("game state, played country or CBuildingDatabase unavailable");
    }

    std::uintptr_t template_data{};
    if (!read(database + 0x40, template_data) || !template_data ||
        !read(database + 0x4c, database_count) || database_count < 0 || database_count > 10000) {
        return reject("CBuildingDatabase main template array unavailable");
    }
    std::uintptr_t building_template{};
    for (int i = 0; i < database_count; ++i) {
        std::uintptr_t candidate{}, candidate_vtable{};
        int candidate_id{};
        if (!read(template_data + static_cast<std::uintptr_t>(i) * sizeof(std::uintptr_t), candidate) || !candidate) {
            return reject("CBuildingDatabase contains an unreadable template entry");
        }
        if (!read(candidate, candidate_vtable)) return reject("CBuildingTemplate vtable unreadable");
        if (candidate_vtable == image + 0x2861a70) continue;  // Database sentinel, not a building template.
        if (candidate_vtable != image + 0x2861988 || !read(candidate + 8, candidate_id)) {
            return reject("CBuildingDatabase contains an unknown template type");
        }
        if (candidate_id != request.building_type_id) continue;
        if (building_template) return reject("building type id is not unique in CBuildingDatabase");
        building_template = candidate;
    }
    if (!building_template) return reject("building type id is not present in CBuildingDatabase");
    if (!expected_script_key.empty()) {
        using DefinitionName = const void* (__fastcall*)(void*);
        const auto name = reinterpret_cast<std::uintptr_t>(
            reinterpret_cast<DefinitionName>(image + 0x2541070)(reinterpret_cast<void*>(building_template)));
        std::string actual_key;
        if (!name || !native_text(name, actual_key) || actual_key != expected_script_key)
            return reject("runtime building template script key differs");
    }

    // Use the same normal province-reference factory as UI helper 1204e40.
    std::uintptr_t province_data{}, province_address{}, state_address{}, province_vtable{};
    int province_count{}, province_id{}, state_owner{}, controller{}, state_id{};
    if (!read(game_state + 0x2b0, province_data) || !province_data ||
        !read(game_state + 0x2bc, province_count) || province_count < 1 || province_count > 100000 ||
        request.province_id >= province_count ||
        !read(province_data + static_cast<std::uintptr_t>(request.province_id) * 8, province_address) ||
        !province_address || !read(province_address, province_vtable) || province_vtable != image + 0x29ee358 ||
        !read(province_address + 0xa4, province_id) || province_id != request.province_id ||
        !read(province_address + 0xc0, state_address) || !state_address ||
        !read(state_address, province_vtable) || province_vtable != image + 0x29b4d58 ||
        !read(state_address + 0x58, state_id) || state_id <= 0 ||
        !read(state_address + 0xc8, state_owner) || state_owner != snapshot.country ||
        !read(state_address + 0xcc, controller) || controller != snapshot.country ||
        !read(province_address + 0x188, controller) || controller != snapshot.country) {
        return reject("province identity requires a played-owned and controlled state and province");
    }
    unsigned char reference_enabled{};
    int reference_province_kind{};
    if (!read(building_template + 0x20, reference_enabled) || reference_enabled != 1 ||
        !read(building_template + 0x2bc, reference_province_kind) || reference_province_kind <= 0) {
        return reject("building template is not a native province-reference type");
    }
    alignas(8) std::array<unsigned char, 0x18> reference{};
    using ProvinceReferenceCtor = void* (__fastcall*)(void*, void*, void*);
    auto* built_reference = reinterpret_cast<ProvinceReferenceCtor>(image + 0x145b650)(
        reference.data(), reinterpret_cast<void*>(building_template),
        reinterpret_cast<void*>(province_address));

    const auto reference_address = reinterpret_cast<std::uintptr_t>(reference.data());
    std::uintptr_t reference_vtable{};
    if (built_reference != reference.data() || !read(reference_address, reference_vtable) ||
        reference_vtable != image + 0x29ee730 ||
        !read(reference_address + 8, out.reference_state) ||
        !read(reference_address + 0xc, out.reference_building) ||
        !read(reference_address + 0x10, out.reference_slot)) {
        return reject("normal province factory did not return a CBuildingReference");
    }
    out.reference_verified = out.reference_building == request.building_type_id;
    out.target_identity_verified = out.reference_state == request.province_id && out.reference_slot == 0;
    if (!out.reference_verified) return reject("normal province factory reference building id did not match requested template");
    if (!out.target_identity_verified) return reject("normal province factory location fields did not match requested province");

    using Allocate = void* (__fastcall*)(std::size_t);
    auto* command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0x50);
    if (!command) return reject("CAddConstructionCommand allocation failed");
    using AddConstructor = void* (__fastcall*)(void*, unsigned char, const int*, void*, int);
    reinterpret_cast<AddConstructor>(image + 0x11cc8c0)(
        command, 1, reinterpret_cast<const int*>(country + 8), reference.data(), request.amount);

    const auto command_address = reinterpret_cast<std::uintptr_t>(command);
    std::uintptr_t command_vtable{};
    int tag{}, command_tag{}, command_state{}, command_building{}, command_province{};
    int command_amount{};
    unsigned char command_kind{};
    if (!read(country + 8, tag) ||
        !read(command_address, command_vtable) || command_vtable != image + 0x2a10b88 ||
        !read(command_address + 0x28, command_tag) || command_tag != tag ||
        !read(command_address + 0x38, command_state) || command_state != out.reference_state ||
        !read(command_address + 0x3c, command_building) || command_building != out.reference_building ||
        !read(command_address + 0x40, command_province) || command_province != out.reference_slot ||
        !read(command_address + 0x48, command_amount) || command_amount != request.amount ||
        !read(command_address + 0x4c, command_kind) || command_kind != 1) {
        using Destroy = void* (__fastcall*)(void*, unsigned);
        reinterpret_cast<Destroy>(image + 0xe22120)(command, 1);
        return reject("CAddConstructionCommand constructor fields did not match request");
    }
    out.constructed_verified = true;

    using CanExecute = bool (__fastcall*)(void*, void*);
    out.can_execute = reinterpret_cast<CanExecute>(image + 0x11ecdb0)(command, nullptr);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    const auto destroy = reinterpret_cast<Destroy>(image + 0xe22120);
    if (unchanged && !unchanged()) {
        destroy(command, 1);
        return reject("complete queue or province ownership changed during Can");
    }
    if (!post || !out.can_execute || !out.target_identity_verified) {
        if (!out.can_execute) out.error = "engine CanExecute rejected province/building target";
        destroy(command, 1);
        return true;
    }
    std::uintptr_t manager{}, current_data{}, current_idler{};
    int current_count{}, current_date{}, current_played{};
    unsigned char current_paused{};
    iron::ConstructionSnapshot fresh = snapshot;
    fresh.lines.clear();
    if (!read(country + 0xf68, manager) || !manager || !read(manager + 0x70, current_data) ||
        !read(manager + 0x7c, current_count) || current_count != request.expected_queue_count ||
        !read(game_state + 0x468, current_date) || current_date != snapshot.date_raw ||
        !read(game_state + 0x520, current_played) || current_played != snapshot.country ||
        !read(image + 0x33ddb10, current_idler) || !current_idler || !read(current_idler + 0x6c1, current_paused) || current_paused != 1) {
        destroy(command, 1); return reject("construction queue/date/control changed before Post");
    }
    for (std::size_t i = 0; i < snapshot.lines.size(); ++i) {
        const auto& previous = snapshot.lines[i];
        auto current = previous;
        std::uintptr_t pointer{}, owner{}, vtable{};
        std::uint64_t handle{};
        int priority{};
        if (!read(current_data + i * sizeof(std::uintptr_t), pointer) || pointer != previous.pointer ||
            !read(pointer, vtable) || vtable != previous.vtable || !read(pointer + 8, handle) || handle != previous.handle ||
            !read(pointer + 0x20, owner) || owner != manager || !read(pointer + 0x44, priority) || priority != static_cast<int>(i) ||
            (previous.kind == iron::GeneralLineKind::building && (!read(pointer + 0x48, current.amount_raw) || current.amount_raw < 0))) {
            destroy(command, 1); return reject("complete construction queue identity changed before Post");
        }
        fresh.lines.push_back(current);
    }
    std::vector<iron::ConstructionLineTarget> fresh_targets;
    std::string target_error;
    if (!native_targets(nullptr, fresh, fresh_targets, target_error) ||
        iron::construction_target_amount(fresh_targets, request.province_id, request.building_type_id) != request.expected_target_amount_raw) {
        destroy(command, 1); return reject("target construction amount changed before Post");
    }
    int final_owner{}, final_control{}, final_province_control{};
    if (!read(state_address + 0xc8, final_owner) || final_owner != snapshot.country ||
        !read(state_address + 0xcc, final_control) || final_control != snapshot.country ||
        !read(province_address + 0x188, final_province_control) || final_province_control != snapshot.country) {
        destroy(command, 1); return reject("province ownership/control changed before Post");
    }
    std::uintptr_t idler{};
    if (!read(image + 0x33ddb10, idler) || !idler) {
        destroy(command, 1);
        return reject("normal command queue idler unavailable");
    }
    using GetQueue = void* (__fastcall*)(void*);
    auto* queue = reinterpret_cast<GetQueue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) {
        destroy(command, 1);
        return reject("normal command queue unavailable");
    }
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    out.posted = true;
    out.queue_accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    return true;
}

bool native_add(void*, const iron::ConstructionSnapshot& snapshot,
                const iron::ConstructionAddRequest& request, bool post,
                iron::ConstructionAddResult& out) {
    return native_add_guarded(snapshot, request, post, out, {});
}

const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    if (base != image) return "{\"ok\":false,\"ready\":false,\"error\":\"image mismatch\"}";
    iron::ConstructionAddApi api{{nullptr, native_read, nullptr}, native_add, native_catalog, native_targets};
    result = iron::construction_add_command(api, payload ? payload : "");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, static_cast<DWORD>(sizeof(path) / sizeof(path[0]))) ||
        iron::sidecar::hash_file(path) !=
            "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    if (!iron::sidecar::pin(image, 0x145b650, "40534883ec30c74108ffffffff488d05cc305901") ||
        !iron::sidecar::pin(image, 0x11632b0, "40534883ec204c8b81e0010000488bda488b89d8010000e8")) return 13;
    if (!iron::sidecar::pin(image, 0x11cc8c0, "c6410800488d05bd428401") ||
        !iron::sidecar::pin(image, 0x11ecdb0, "48895c241048896c2418") ||
        !iron::sidecar::pin(image, 0x145b7b0, "488d05792f5901c74108ffffffff") ||
        !iron::sidecar::pin(image, 0x145b700, "40534883ec30c74108ffffffff488d051c30590148c7410c174c") ||
        !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d681200007624") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
        !iron::sidecar::pin(image, 0xe22120, "40534883ec20488d0573d397")) return 13;
    return add(IRON_CONSTRUCTION_ADD_OPERATION, callback);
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

