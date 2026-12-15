#ifdef IRON_PRODUCTION_LIFECYCLE_HOST
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
extern bool IronProductionLifecycleTestRead(std::uintptr_t, void*, std::size_t);
extern void* IronProductionLifecycleTestFunction(std::uintptr_t);
#else
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#include <array>
#include <cstring>
#include <fstream>
#include <string>
#include <string_view>
#endif

#include "command_production_lifecycle.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <unordered_set>

#ifndef IRON_PRODUCTION_LIFECYCLE_VERSION
#define IRON_PRODUCTION_LIFECYCLE_VERSION 1
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 1
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v1"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 2
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v2"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 3
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v3"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 4
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v4"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 5
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v5"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 6
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v6"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 7
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v7"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 8
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_v8"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 9
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v9"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 14
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v14"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 15
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v15"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 17
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_v17"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 18
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_lifecycle_exp_v18"
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 19
#define IRON_PRODUCTION_LIFECYCLE_OPERATION "native_production_active_naval_v19"
#else
#error Frozen production-lifecycle operations must remain versioned
#endif

namespace {

using Address = std::uintptr_t;
Address image{};

template <class T>
bool read(Address address, T& value) {
#ifdef IRON_PRODUCTION_LIFECYCLE_HOST
    return IronProductionLifecycleTestRead(address, &value, sizeof(value));
#else
    SIZE_T bytes{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address), &value,
                             sizeof(value), &bytes) && bytes == sizeof(value);
#endif
}

template <class Function>
Function engine(std::uintptr_t rva) {
#ifdef IRON_PRODUCTION_LIFECYCLE_HOST
    return reinterpret_cast<Function>(IronProductionLifecycleTestFunction(rva));
#else
    return reinterpret_cast<Function>(image + rva);
#endif
}

struct NativeString {
    char inline_data[16]{};
    std::uint64_t size{};
    std::uint64_t capacity{15};
};

struct NativeTextLayout {
    char inline_data[16]{};
    std::uint64_t size{};
    std::uint64_t capacity{};
};

bool read_native_text(Address address, std::string& out) {
    NativeTextLayout text{};
    if (!read(address, text) || text.size > 256 || text.capacity < text.size || text.capacity > 65536)
        return false;
    out.assign(static_cast<std::size_t>(text.size), '\0');
    if (!text.size) return true;
    if (text.capacity <= 15) {
        if (text.size > sizeof(text.inline_data)) return false;
        std::memcpy(out.data(), text.inline_data, out.size());
        return true;
    }
    Address data{};
    std::memcpy(&data, text.inline_data, sizeof(data));
    if (!data) return false;
#ifdef IRON_PRODUCTION_LIFECYCLE_HOST
    return IronProductionLifecycleTestRead(data, out.data(), out.size());
#else
    SIZE_T bytes{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data), out.data(),
                             out.size(), &bytes) && bytes == out.size();
#endif
}

bool tag_index(std::string_view tag, int& index) {
    NativeString name{};
    if (tag.size() != 3) return false;
    std::memcpy(name.inline_data, tag.data(), tag.size());
    name.size = tag.size();
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    if (!engine<Parse>(0x1168ae0)(native_tag.data(), &name)) return false;
    std::memcpy(&index, native_tag.data(), sizeof(index));
    return index > 0;
}

struct NativeContext {
    Address game_state{};
    Address country_table{};
    Address country{};
    Address idler{};
    Address manager{};
    Address political_manager{};
    int country_index{};
    int played{};
    int date_raw{};
    int country_count{};
    bool paused{};
};

bool read_context_by_index(int country_index, NativeContext& context) {
    context.country_index = country_index;
    std::uintptr_t state_pointer{}, table_pointer{}, country_pointer{}, idler_pointer{};
    int country_count{}, checked_country{};
    unsigned char paused{};
    if (country_index <= 0 || !read(image + 0x33dd6b0, state_pointer) || !state_pointer ||
        !read(state_pointer + 0x310, table_pointer) || !table_pointer ||
        !read(state_pointer + 0x31c, country_count) || country_index >= country_count ||
        !read(table_pointer + static_cast<Address>(country_index) * sizeof(Address), country_pointer) || !country_pointer ||
        !read(country_pointer + 8, checked_country) || checked_country != country_index ||
        !read(state_pointer + 0x520, context.played) || !read(state_pointer + 0x468, context.date_raw) ||
        !read(image + 0x33ddb10, idler_pointer) || !idler_pointer) return false;
    Address vtable{};
    if (!read(country_pointer, vtable) || vtable != image + 0x2864730 ||
        !read(idler_pointer, vtable) || vtable != image + 0x29e58d8 ||
        !read(idler_pointer + 0x6c1, paused) || paused > 1 ||
        !read(country_pointer + 0xf68, context.manager) || !context.manager) return false;
    Address owner{};
    if (!read(context.manager + 0x2a8, owner) || owner != country_pointer) return false;
    context.game_state = state_pointer;
    context.country_table = table_pointer;
    context.country = country_pointer;
    context.idler = idler_pointer;
    context.country_count = country_count;
    context.paused = paused == 1;

    // The verified politics adapter stores raw political power at +0xe0.
    // It is observational only here; production-line costs are not inferred from it.
    Address politics{};
    Address politics_owner{};
    if (read(country_pointer + 0xf90, politics) && politics &&
        read(politics + 0xc8, politics_owner) && politics_owner == country_pointer) {
        context.political_manager = politics;
    }
    return true;
}

bool native_resolve(std::uint64_t handle, Address& pointer) {
    using Resolve = void* (__fastcall*)(const std::uint64_t*);
    auto value = engine<Resolve>(0x2284870)(&handle);
    pointer = reinterpret_cast<Address>(value);
    return pointer != 0;
}

bool read_variant(Address pointer, std::uint64_t expected_handle,
                  std::uint64_t& manufacturer_handle, bool& equipment_key_known,
                  std::string& equipment_type_key) {
    Address vtable{}, equipment_type{};
    std::uint64_t handle{};
    if (!pointer || !read(pointer, vtable) || vtable != image + 0x29ce250 ||
        !read(pointer + 8, handle) || handle != expected_handle ||
        static_cast<std::uint32_t>(handle) != 70 ||
#if IRON_PRODUCTION_LIFECYCLE_VERSION < 7
        !read(pointer + 0x1ec, manufacturer_handle) ||
#endif
        !read(pointer + 0x3f0, equipment_type) || !equipment_type) return false;
    Address type_vtable{};
    if (!read(equipment_type, type_vtable) || type_vtable != image + 0x29b5e20) return false;
    equipment_key_known = read_native_text(equipment_type + 0xd8, equipment_type_key);
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
    // +0x1ec has no established manufacturer semantics. Model metadata remains unknown.
    manufacturer_handle = 0;
#else
    if (manufacturer_handle) {
        Address manufacturer{};
        if (!native_resolve(manufacturer_handle, manufacturer)) return false;
    }
#endif
    return true;
}

#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
// CAddProductionLineCommand::Exec -> ed0ff0 -> ed1020 chooses the line
// constructor with these inherited CEquipmentType predicates, in this order.
// ff2c60 writes the type-56 military vtable; ff32d0 writes the type-57 naval one.
bool read_factory_category(Address variant, std::string& category) {
    Address type{}, vtable{};
    if (!read(variant + 0x3f0, type) || !type || !read(type, vtable) ||
        vtable != image + 0x29b5e20) return false;
    using Predicate = bool (__fastcall*)(void*);
    auto* object = reinterpret_cast<void*>(type);
    if (engine<Predicate>(0xcf4fe0)(object) || engine<Predicate>(0xcf4e10)(object))
        category = "military";
    else if (engine<Predicate>(0xcf5570)(object)) category = "naval";
    else category = "unknown";  // Includes the separate cf55e0/special-line route.
    return true;
}
#endif

#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
bool read_normal_gui_candidates(Address manager, std::vector<iron::production_lifecycle::Model>& out) {
    Address data{};
    int count{};
    if (!read(manager + 0xa0, data) || !read(manager + 0xac, count) || count < 0 || count > 65536 ||
        (count && !data)) return false;
    out.clear();
    out.reserve(static_cast<std::size_t>(count));
    std::unordered_set<std::uint64_t> unique_handles;
    using NormalGuiExcluded = bool (__fastcall*)(void*);
    auto normal_gui_excluded = engine<NormalGuiExcluded>(0xc33e20);
    for (int i = 0; i < count; ++i) {
        Address pointer{}, resolved{}, equipment_type{};
        std::uint64_t handle{}, manufacturer{};
        bool key_known{};
        std::string type_key;
        int availability_state{};
        unsigned char type_candidate{};
        if (!read(data + static_cast<Address>(i) * sizeof(Address), pointer) || !pointer ||
            !read(pointer + 8, handle) || static_cast<std::uint32_t>(handle) != 70 ||
            (handle >> 32) == 0 || !native_resolve(handle, resolved) || resolved != pointer ||
            !unique_handles.insert(handle).second ||
#if IRON_PRODUCTION_LIFECYCLE_VERSION < 7
            !read_variant(pointer, handle, manufacturer, key_known, type_key) ||
#endif
            !read(pointer + 0x20, availability_state) ||
            !read(pointer + 0x3f0, equipment_type) || !equipment_type ||
            !read(equipment_type + 0x446, type_candidate)) return false;

        // Match the country-scoped native list feeding the normal equipments_grid.
        if (normal_gui_excluded(reinterpret_cast<void*>(pointer)) || availability_state > 0 || type_candidate == 0)
            continue;
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
        if (!read_variant(pointer, handle, manufacturer, key_known, type_key)) return false;
#endif
        iron::production_lifecycle::Model model{pointer, handle, manufacturer, key_known, std::move(type_key)};
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
        if (!read_factory_category(pointer, model.factory_category)) return false;
#endif
        out.push_back(std::move(model));
    }
    return true;
}
#endif

#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 4
bool read_line_efficiency(Address pointer, iron::production_lifecycle::Line& line) {
    using GetLineAverage = std::int64_t* (__fastcall*)(void*, std::int64_t*);
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 4
    using GetOtherEfficiencyValue = std::int64_t* (__fastcall*)(void*, std::int64_t*, void*);
    std::int64_t current{}, cap{};
    auto* cap_result = engine<GetLineAverage>(0x19bef10)(reinterpret_cast<void*>(pointer), &cap);
    auto* current_result = engine<GetOtherEfficiencyValue>(0x19bf350)(reinterpret_cast<void*>(pointer), &current, nullptr);
    if (cap_result != &cap || current_result != &current) return false;
    line.efficiency_current_raw = current;
    line.efficiency_cap_raw = cap;
    line.efficiency_cap_known = true;
#else
    std::int64_t current{};
    auto* current_result = engine<GetLineAverage>(0x19bef10)(reinterpret_cast<void*>(pointer), &current);
    if (current_result != &current) return false;
    line.efficiency_current_raw = current;
    line.efficiency_cap_raw = 0;
    line.efficiency_cap_known = false;
#endif
    return true;
}
#endif

bool native_read(void*, std::string_view tag, iron::production_lifecycle::Snapshot& out) {
    NativeContext context{};
    if (!tag_index(tag, context.country_index) || !read_context_by_index(context.country_index, context)) return false;
    Address line_data{};
    int capacity{}, count{};
    if (!read(context.manager + 0x58, line_data) || !read(context.manager + 0x60, capacity) ||
        !read(context.manager + 0x64, count) || count < 0 || count > 4096 || capacity < count ||
        (count && !line_data)) return false;

    out = {};
    out.country = context.country_index;
    out.played = context.played;
    out.date_raw = context.date_raw;
    out.paused = context.paused;
    out.queue_count = count;
    if (context.political_manager) {
        std::uintptr_t owner{};
        out.political_power_known = read(context.political_manager + 0xe0, out.political_power_raw) &&
                                    read(context.political_manager + 0xc8, owner) && owner == context.country;
    }
    out.lines.reserve(static_cast<std::size_t>(count));
    std::unordered_set<std::uint64_t> unique_handles;
    for (int i = 0; i < count; ++i) {
        iron::production_lifecycle::Line line{};
        Address owner{}, vtable{}, resolved{};
        if (!read(line_data + static_cast<Address>(i) * sizeof(Address), line.pointer) || !line.pointer ||
            !read(line.pointer, vtable) || !read(line.pointer + 8, line.handle) || !line.handle ||
            !read(line.pointer + 0x20, owner) || owner != context.manager ||
            !read(line.pointer + 0x44, line.priority) || line.priority != i ||
            !read(line.pointer + 0xe8, line.requested_factories) || line.requested_factories < 0 ||
            !read(line.pointer + 0x18, line.active_factories) || line.active_factories < 0 ||
            !read(line.pointer + 0x1c, line.auxiliary_factory_count_raw) || line.auxiliary_factory_count_raw < 0 ||
            !native_resolve(line.handle, resolved) || resolved != line.pointer ||
            !unique_handles.insert(line.handle).second) return false;
        const auto type = static_cast<std::uint32_t>(line.handle);
        if (vtable == image + 0x29f8520
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
            || vtable == image + 0x29f86a0
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 15
            || vtable == image + 0x29f8c60
#endif
        ) {
            if (type != (vtable == image + 0x29f8520 ? 56u : (vtable == image + 0x29f86a0 ? 57u : 71u))) return false;
            Address variant{};
            if (!read(line.pointer + 0x88, variant) || !variant ||
                !read(variant + 8, line.equipment_variant_handle) ||
                static_cast<std::uint32_t>(line.equipment_variant_handle) != 70) return false;
            Address variant_resolved{};
            if (!native_resolve(line.equipment_variant_handle, variant_resolved) || variant_resolved != variant ||
                !read_variant(variant, line.equipment_variant_handle, line.manufacturer_handle,
                              line.equipment_type_key_known, line.equipment_type_key)) return false;
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 4
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
            if(type==57){
                if(!read(line.pointer+0x38,line.naval_produced_raw)||line.naval_produced_raw<0 ||
                   !read(line.pointer+0x28,line.naval_unit_cost_raw)||line.naval_unit_cost_raw<0 ||
                   !read(line.pointer+0x30,line.naval_speed_raw) ||
                   !read(line.pointer+0x118,line.naval_reserved_manpower)||line.naval_reserved_manpower<0 ||
                   !read(line.pointer+0x48,line.naval_amount))return false;
                if(!read(line.pointer+0x90,line.line_manufacturer_handle))return false;
                line.line_manufacturer_known=line.line_manufacturer_handle==0;
                if(line.line_manufacturer_handle){
                    Address organisation{},org_vtable{};int org_owner{};
                    line.line_manufacturer_known=static_cast<std::uint32_t>(line.line_manufacturer_handle)==79 &&
                        native_resolve(line.line_manufacturer_handle,organisation)&&read(organisation,org_vtable)&&org_vtable==image+0x29e4568 &&
                        read(organisation+0x120,org_owner)&&org_owner==context.country_index;
                }
                line.naval_work_known=true;
            }
#endif
            // Naval construction has no military factory-efficiency semantics.
            if (type == 56) line.efficiency_known = read_line_efficiency(line.pointer, line);
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 15
            if(type==71){
                Address source_ship{},ship_vtable{};std::uint64_t checked_ship_handle{};
                if(!read(line.pointer+0x118,line.refit_source_ship_handle) ||
                   static_cast<std::uint32_t>(line.refit_source_ship_handle)!=51 ||
                   !(line.refit_source_ship_handle>>32) || !native_resolve(line.refit_source_ship_handle,source_ship) ||
                   !read(source_ship,ship_vtable) || ship_vtable!=image+0x29d4888 ||
                   !read(source_ship+8,checked_ship_handle) || checked_ship_handle!=line.refit_source_ship_handle)return false;
            }
#endif
        } else if (vtable == image + 0x29f86a0) {
            if (type != 57) return false;
        } else if (vtable != image + 0x29f8800) {
            return false;
        }
        out.lines.push_back(std::move(line));
    }
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
    if (context.country_index == context.played)
        out.available_models_known = read_normal_gui_candidates(context.manager, out.available_models);
#endif
    return true;
}

bool native_command(void*, const iron::production_lifecycle::Snapshot& snapshot,
                    const iron::production_lifecycle::Request& request, bool post,
                    iron::production_lifecycle::Result& out) {
    auto reject = [&out](const char* reason) { out.error = reason; return true; };
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
    if (request.action == iron::production_lifecycle::Action::add_line && !request.manufacturer_none_selected)
        return reject("v7 Add requires explicit normal optional manufacturer selection none");
#endif
    NativeContext context{};
    if (!read_context_by_index(snapshot.country, context) || context.country_index != snapshot.country ||
        context.played != snapshot.country || context.date_raw != snapshot.date_raw || !context.paused) {
        return reject("native country, date or pause guard changed before command construction");
    }
    Address queue_data{};
    int queue_capacity{}, queue_count{};
    if (!read(context.manager + 0x58, queue_data) || !read(context.manager + 0x60, queue_capacity) ||
        !read(context.manager + 0x64, queue_count) || queue_count < 0 || queue_count != snapshot.queue_count ||
        queue_capacity < queue_count || (queue_count && !queue_data))
        return reject("native production queue changed before command construction");
    if (request.action == iron::production_lifecycle::Action::add_line &&
        queue_count != request.expected_queue_count)
        return reject("native production queue count changed before line creation");

    const bool removing = request.action == iron::production_lifecycle::Action::remove_line;
    Address target_variant{};
    std::uint64_t manufacturer_handle{};
    bool equipment_key_known{};
    std::string equipment_type_key;
    if (!removing) {
        if (!native_resolve(request.target_equipment_variant_handle, target_variant) ||
            !read_variant(target_variant, request.target_equipment_variant_handle,
                          manufacturer_handle, equipment_key_known, equipment_type_key))
            return reject("target equipment variant is not a live CEquipmentVariant typed identity");
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
        std::vector<iron::production_lifecycle::Model> current_gui_candidates;
        if (!snapshot.available_models_known ||
            !read_normal_gui_candidates(context.manager, current_gui_candidates) ||
            std::none_of(current_gui_candidates.begin(), current_gui_candidates.end(), [&](const auto& model) {
                return model.handle == request.target_equipment_variant_handle && model.pointer == target_variant;
            }))
            return reject("target equipment variant is no longer in the current normal-GUI own-country catalog");
#else
        const auto observed = std::find_if(snapshot.lines.begin(), snapshot.lines.end(), [&](const auto& line) {
            return line.equipment_variant_handle == request.target_equipment_variant_handle &&
                   static_cast<std::uint32_t>(line.handle) == 56;
        });
        if (observed == snapshot.lines.end())
            return reject("target variant is not observed in the current owned military production queue");
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
        std::string factory_category;
        #if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
        if (!read_factory_category(target_variant, factory_category))
            return reject("target equipment factory category unavailable");
        if (factory_category != "military" && factory_category != "naval")
            return reject("target equipment factory category is not verified military or naval");
        // Native CanExecute only validates ownership, not normal UI set-model eligibility.
        // Naval Set stays closed until that separate menu path is certified.
#if IRON_PRODUCTION_LIFECYCLE_VERSION < 14
        if (request.action == iron::production_lifecycle::Action::set_model && factory_category != "military")
            return reject("naval model selection normal-menu eligibility is not yet verified");
#endif
#else
        if (!read_factory_category(target_variant, factory_category) || factory_category != "military")
            return reject("target equipment factory category is not verified military");
#endif
#endif
        out.target_identity_verified = true;
        out.resolved_equipment_variant_handle = request.target_equipment_variant_handle;
        out.resolved_manufacturer_handle = manufacturer_handle;
    }

    const iron::production_lifecycle::Line* current_line = nullptr;
    if (request.action != iron::production_lifecycle::Action::add_line) {
        const auto found = std::find_if(snapshot.lines.begin(), snapshot.lines.end(), [&](const auto& line) {
            return line.handle == request.line_handle && (static_cast<std::uint32_t>(line.handle) == 56
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
                || static_cast<std::uint32_t>(line.handle) == 57
#endif
            );
        });
        if (found == snapshot.lines.end()) return reject("current military line identity is not present in the snapshot");
        current_line = &*found;
        Address resolved{};
        Address owner{};
        std::uint64_t current_variant{};
        int priority{}, requested{};
        if (!native_resolve(current_line->handle, resolved) || resolved != current_line->pointer ||
            !read(current_line->pointer + 0x20, owner) || owner != context.manager ||
            !read(current_line->pointer + 0x44, priority) || priority != request.expected_priority ||
            !read(current_line->pointer + 0xe8, requested) || requested != request.expected_requested_factories ||
            !read(current_line->pointer + 0x88, resolved) || !resolved ||
            !read(resolved + 8, current_variant) || current_variant != request.expected_equipment_variant_handle)
            return reject("current production line or equipment model identity changed before build");
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
        Address line_vtable{}, variant_resolved{};
        std::uint64_t ignored_manufacturer{};
        bool ignored_key_known{};
        std::string ignored_key;
        const auto expected_line_vtable = static_cast<std::uint32_t>(current_line->handle) == 56 ? 0x29f8520 : (static_cast<std::uint32_t>(current_line->handle)==57?0x29f86a0:0x29f8c60);
        if (!read(current_line->pointer, line_vtable) || line_vtable != image + expected_line_vtable ||
            !native_resolve(current_variant, variant_resolved) || variant_resolved != resolved ||
            !read_variant(resolved, current_variant, ignored_manufacturer, ignored_key_known, ignored_key))
            return reject("current military line native identity changed before build");
#endif
        #if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
        if (request.action == iron::production_lifecycle::Action::set_model &&
            static_cast<std::uint32_t>(current_line->handle) != 56) {
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 14
            std::string category;
            std::uint64_t assigned_manufacturer{};
            if (!read_factory_category(target_variant,category) || category != "naval")
                return reject("naval model target must remain in the normal naval category");
            if (!read(current_line->pointer+0x90,assigned_manufacturer) || assigned_manufacturer != 0)
                return reject("naval model selection currently requires a verified no-MIO source line");
#else
            return reject("naval model selection normal-menu eligibility is not yet verified");
#endif
        }
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 14
        if (request.action == iron::production_lifecycle::Action::set_model &&
            static_cast<std::uint32_t>(current_line->handle) == 56) {
            std::string category;
            if (!read_factory_category(target_variant,category) || category != "military")
                return reject("military model target must remain in the normal military category");
        }
#endif
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 17
        std::uint64_t assigned_manufacturer{};
        if(!read(current_line->pointer+0x90,assigned_manufacturer)||assigned_manufacturer!=0)
            return reject("formal production lifecycle requires a verified no-MIO source line");
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 17
        if((request.action==iron::production_lifecycle::Action::set_model || request.action==iron::production_lifecycle::Action::remove_line) &&
           static_cast<std::uint32_t>(current_line->handle)==57 &&
           current_line->active_factories!=0)
            return reject("active naval lifecycle change is pending; formal scope is naval lines with no active dockyards");
#endif
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
        if(static_cast<std::uint32_t>(current_line->handle)!=57 || !current_line->naval_work_known)
            return reject("active naval action requires a verified ordinary naval line");
        int fresh_active{},fresh_reserved{};std::int64_t fresh_produced{},fresh_cost{};
        if(!read(current_line->pointer+0x18,fresh_active)||fresh_active!=request.expected_active_factories||fresh_active<=0 ||
           !read(current_line->pointer+0x38,fresh_produced)||fresh_produced!=request.expected_produced_raw||fresh_produced<0 ||
           (IRON_PRODUCTION_LIFECYCLE_VERSION==18 && fresh_produced==0) ||
           !read(current_line->pointer+0x28,fresh_cost)||fresh_cost!=request.expected_unit_cost_raw||fresh_cost<=0 ||
           !read(current_line->pointer+0x118,fresh_reserved)||fresh_reserved!=request.expected_reserved_manpower)
            return reject("active dockyards, invested work, unit cost or reserved manpower changed before build");
        if(request.action==iron::production_lifecycle::Action::set_model){
            Address old_definition{},new_definition{};
            if(!read(resolved+0x3f0,old_definition)||!read(target_variant+0x3f0,new_definition)||old_definition==new_definition)
                return reject("v18 Set is scoped to different equipment definitions; same-definition work retention is pending");
        }
#endif
        out.source_identity_verified = true;
    }

    struct EntityRefArgument { std::uint64_t unused_vtable{}; std::uint64_t handle{}; };
    EntityRefArgument model_ref{};
    model_ref.handle = request.target_equipment_variant_handle;
    EntityRefArgument line_ref{};
    line_ref.handle = request.line_handle;
    EntityRefArgument manufacturer_ref{};
    manufacturer_ref.handle = manufacturer_handle;

    std::uintptr_t size{};
    std::uintptr_t vtable_rva{};
    std::uintptr_t constructor_rva{};
    std::uintptr_t can_execute_rva{};
    std::uintptr_t destructor_rva{};
    if (request.action == iron::production_lifecycle::Action::add_line) {
        size = 0x40; vtable_rva = 0x2a0fbc8; constructor_rva = 0x11cd270;
        can_execute_rva = 0x11edb10; destructor_rva = 0xe22190;
    } else if (request.action == iron::production_lifecycle::Action::set_model) {
        size = 0x38; vtable_rva = 0x2a0ff88; constructor_rva = 0x11d1550;
        can_execute_rva = 0x11f2c30; destructor_rva = 0xe220f0;
    } else {
        size = 0x30; vtable_rva = 0x2a10048; constructor_rva = 0x11d0210;
        can_execute_rva = 0x11f18b0; destructor_rva = 0x244930;
    }

    using Allocate = void* (__fastcall*)(std::size_t);
    auto* command = engine<Allocate>(0x25a01dc)(size);
    if (!command) return reject("native production lifecycle command allocation failed");
    const auto command_address = reinterpret_cast<Address>(command);
    if (request.action == iron::production_lifecycle::Action::add_line) {
        using Constructor = void* (__fastcall*)(void*, const int*, const EntityRefArgument*,
                                                const EntityRefArgument*, unsigned char);
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
        // Native GUI 17d7608 -> 17d1ec0 -> 17d211b accepts this explicit no-selection route.
        // This is a command argument chosen by the caller, not a recovered variant manufacturer.
        const EntityRefArgument* optional_manufacturer = nullptr;
        (void)manufacturer_ref;
#else
        const auto* optional_manufacturer = manufacturer_handle ? &manufacturer_ref : nullptr;
#endif
        engine<Constructor>(constructor_rva)(
            command, reinterpret_cast<const int*>(context.country + 8), &model_ref,
            optional_manufacturer, 0);
    } else if (request.action == iron::production_lifecycle::Action::set_model) {
        using Constructor = void* (__fastcall*)(void*, const EntityRefArgument*, const EntityRefArgument*);
        engine<Constructor>(constructor_rva)(command, &line_ref, &model_ref);
    } else {
        using Constructor = void* (__fastcall*)(void*, const EntityRefArgument*);
        engine<Constructor>(constructor_rva)(command, &line_ref);
    }

    Address command_vtable{};
    std::uint64_t first_handle{}, second_handle{};
    int country_tag{};
    if (request.action == iron::production_lifecycle::Action::add_line) {
        unsigned char front{};
        out.constructed_verified = read(command_address, command_vtable) && command_vtable == image + vtable_rva &&
            read(command_address + 0x28, country_tag) && country_tag == snapshot.country &&
            read(command_address + 0x2c, first_handle) && first_handle == request.target_equipment_variant_handle &&
            read(command_address + 0x34, second_handle) && second_handle == manufacturer_handle &&
            read(command_address + 0x3c, front) && front == 0;
    } else if (request.action == iron::production_lifecycle::Action::set_model) {
        out.constructed_verified = read(command_address, command_vtable) && command_vtable == image + vtable_rva &&
            read(command_address + 0x28, first_handle) && first_handle == request.line_handle &&
            read(command_address + 0x30, second_handle) && second_handle == request.target_equipment_variant_handle;
    } else {
        out.constructed_verified = read(command_address, command_vtable) && command_vtable == image + vtable_rva &&
            read(command_address + 0x28, first_handle) && first_handle == request.line_handle;
    }

    using Destroy = void* (__fastcall*)(void*, unsigned);
    const auto destroy = engine<Destroy>(destructor_rva);
    if (!out.constructed_verified) {
        destroy(command, 1);
        return reject("native constructor produced unexpected command identity fields");
    }
    using CanExecute = bool (__fastcall*)(void*, void*);
    out.can_execute = engine<CanExecute>(can_execute_rva)(command, nullptr);
    if (!post || !out.can_execute) {
        destroy(command, 1);
        if (!out.can_execute) out.error = "native CanExecute rejected the action";
        return true;
    }

    Address idler{};
    if (!read(image + 0x33ddb10, idler) || idler != context.idler) {
        destroy(command, 1);
        return reject("normal command queue idler changed before post");
    }
    using GetQueue = void* (__fastcall*)(void*);
    auto* queue = engine<GetQueue>(0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) {
        destroy(command, 1);
        return reject("normal game command queue unavailable");
    }
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    out.posted = true;
    out.queue_accepted = engine<Post>(0x22c4250)(queue, command, 0);
    return true;
}

const char* __cdecl callback(Address base, const char* payload) {
    static thread_local std::string result;
    if (base != image) result = "{\"ok\":false,\"ready\":false,\"error\":\"image mismatch\"}";
    else {
        iron::production_lifecycle::Api api{nullptr, native_read, native_command};
        result = iron::production_lifecycle::command(api, payload ? payload : "");
    }
    return result.c_str();
}

#ifdef IRON_PRODUCTION_LIFECYCLE_HOST
const char* IronProductionLifecycleTestCallback(Address base, const char* payload) {
    return callback(base, payload);
}
#elif !defined(IRON_PRODUCTION_DISCOVERY_V10)
DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto register_operation = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!register_operation) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto build = iron::game_build::identify(iron::sidecar::hash_file(path));
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 8
    if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
#else
    if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
    if (!iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd") ||
        !iron::sidecar::pin(image, 0x11cd270, "48895c241848894c2408574883ec30498bf9488bd9c64108") ||
        !iron::sidecar::pin(image, 0x11d1550, "48895c241848894c2408574883ec30498bf8488bd9c64108") ||
        !iron::sidecar::pin(image, 0x11d0210, "48894c2408534883ec30488bd9c6410800c7410cffffffff") ||
        !iron::sidecar::pin(image, 0x11edb10, "48895c241048896c2418565741564881ec30010000488bf1") ||
        !iron::sidecar::pin(image, 0x11f2c30, "48895c24084889742410574883ec20488bf14883c128e855") ||
        !iron::sidecar::pin(image, 0x11f18b0, "4883ec284883c128e8e3aeffff84c00f95c04883c428c3cc") ||
        !iron::sidecar::pin(image, 0x11dc130, "48895c2410488974241848897c242041564883ec70488bd9") ||
        !iron::sidecar::pin(image, 0x11e6be0, "40534883ec20488bd94883c128833900750a837904000f84") ||
        !iron::sidecar::pin(image, 0x11e3260, "48895c2410574883ec304883c128833900750a8379040075") ||
        !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d681200007624488b056cb327014885c074") ||
        !iron::sidecar::pin(image, 0x19bf350, "40555356574154415541564157488dac2428ffffff4881ec") ||
        !iron::sidecar::pin(image, 0x19bef10, "40534883ec20448b4118488bdae87efe") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f48") ||
        !iron::sidecar::pin(image, 0xe22190, "40534883ec20488d0503d397") ||
        !iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d397") ||
        !iron::sidecar::pin(image, 0x244930, "40534883ec20488d0563ab55") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ff") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048")) return 13;
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
    if (!iron::sidecar::pin(image, 0x1d2e610, "48894c2408555356574154415541564157488dac2458f0ff") ||
        !iron::sidecar::pin(image, 0x11ad0b0, "48895c241856574154415641574883ec300f297424204c8b") ||
        !iron::sidecar::pin(image, 0xc33e20, "40534883ec20488bd9488b89f0030000e83b180c") ||
        !iron::sidecar::pin(image, 0xc07bf0, "48895c2410574883ec30803d107aa80200488bd90f84dd00")) return 14;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
    if (!iron::sidecar::pin(image, 0x17d7608, "33d2488d4c2430e8aca8ffff")) return 15;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
    if (!iron::sidecar::pin(image, 0xed1020, "4c8bdc49895b0849896b1849897320574154415541564157") ||
        !iron::sidecar::pin(image, 0xcf4fe0, "40534883ec20488bd9488b8938050000483bcb") ||
        !iron::sidecar::pin(image, 0xcf4e10, "40534883ec20488bd9488b8938050000483bcb") ||
        !iron::sidecar::pin(image, 0xcf5570, "40534883ec20488bd9488b8938050000483bcb") ||
        !iron::sidecar::pin(image, 0xff2c78, "488d05a158a001488903") ||
        !iron::sidecar::pin(image, 0xff330f, "488d058a53a001488907")) return 16;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
    if (!iron::sidecar::pin(image, 0x19be48d, "49899e88000000")) return 17;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 14
    if (!iron::sidecar::pin(image,0x17d2047,"e804f59fff") ||
        !iron::sidecar::pin(image,0x17d760f,"e8aca8ffff") ||
        !iron::sidecar::pin(image,0x1d2ec17,"498b8df0030000") ||
        !iron::sidecar::pin(image,0x17d7468,"488b8790000000")) return 18;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 15
    if(!iron::sidecar::pin(image,0xff6024,"488d05352ca001498906") ||
       !iron::sidecar::pin(image,0xd75479,"48894320"))return 19;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    if(!iron::sidecar::pin(image,0x15502a5,"4c8b43384d85c0740dbaac2f") ||
       !iron::sidecar::pin(image,0x1550335,"4c8b4328ba53280000488bcf") ||
       !iron::sidecar::pin(image,0x2550438,"4869c1a0860100482bf8") ||
       !iron::sidecar::pin(image,0x11e6cb7,"48c7473800000000") ||
       !iron::sidecar::pin(image,0xff3b70,"48895c24084889742410574883ec2048") ||
       !iron::sidecar::pin(image,0xee183f,"ff90e8000000") ||
       !iron::sidecar::pin(image,0x1fdc5a2,"e8693c1fff") ||
       !iron::sidecar::pin(image,0xff33f4,"8b911801000085d27e27488b") ||
       !iron::sidecar::pin(image,0xff3416,"e855c5d6ff"))return 21;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 8
    if (build == &iron::game_build::v1_19_5_0) {
        // Confirm the actual Add/Set/Remove dispatch, not only nearby function bytes.
        constexpr Address tables[][4] = {
            {0x2a0fbc8, 0xe22190, 0x11edb10, 0x11dc130},
            {0x2a0ff88, 0xe220f0, 0x11f2c30, 0x11e6be0},
            {0x2a10048, 0x244930, 0x11f18b0, 0x11e3260},
        };
        for (const auto& table : tables) {
            Address destroy{}, can{}, execute{};
            if (!read(image + table[0], destroy) || destroy != image + table[1]
                    || !read(image + table[0] + 9 * sizeof(Address), can) || can != image + table[2]
                    || !read(image + table[0] + 10 * sizeof(Address), execute) || execute != image + table[3])
                return 22;
        }
    }
#endif
    return register_operation(IRON_PRODUCTION_LIFECYCLE_OPERATION, callback);
}

#endif

}  // namespace

#if !defined(IRON_PRODUCTION_LIFECYCLE_HOST) && !defined(IRON_PRODUCTION_DISCOVERY_V10)
extern "C" BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
#endif
