#include "command_production_lifecycle.hpp"

#include <algorithm>
#include <charconv>
#include <iomanip>
#include <limits>
#include <optional>
#include <sstream>
#include <string_view>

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

#if IRON_PRODUCTION_LIFECYCLE_VERSION == 8 || IRON_PRODUCTION_LIFECYCLE_VERSION == 17 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
#define IRON_LIFECYCLE_READY "true"
#else
#define IRON_LIFECYCLE_READY "false"
#endif

namespace iron::production_lifecycle {
namespace {

std::string json_string(std::string_view value) {
    std::ostringstream out;
    out << '"';
    static constexpr char hex[] = "0123456789abcdef";
    for (const unsigned char ch : value) {
        switch (ch) {
            case '"': out << "\\\""; break;
            case '\\': out << "\\\\"; break;
            case '\b': out << "\\b"; break;
            case '\f': out << "\\f"; break;
            case '\n': out << "\\n"; break;
            case '\r': out << "\\r"; break;
            case '\t': out << "\\t"; break;
            default:
                if (ch < 0x20) out << "\\u00" << hex[ch >> 4] << hex[ch & 0x0f];
                else out << static_cast<char>(ch);
        }
    }
    out << '"';
    return out.str();
}

std::vector<std::string_view> split(std::string_view input) {
    std::vector<std::string_view> result;
    while (!input.empty()) {
        const auto start = input.find_first_not_of(" \t\r\n");
        if (start == input.npos) break;
        input.remove_prefix(start);
        const auto end = input.find_first_of(" \t\r\n");
        result.push_back(input.substr(0, end));
        if (end == input.npos) break;
        input.remove_prefix(end);
    }
    return result;
}

template <class T>
bool decimal(std::string_view text, T& value) {
    if (text.empty()) return false;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value, 10);
    return parsed.ec == std::errc{} && parsed.ptr == text.data() + text.size();
}

bool typed_handle(std::string_view text, std::uint32_t expected_type, std::uint64_t& value) {
    if (!text.starts_with("0x") || text.size() < 4 || text.size() > 18) return false;
    text.remove_prefix(2);
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value, 16);
    return parsed.ec == std::errc{} && parsed.ptr == text.data() + text.size() && value != 0 &&
           static_cast<std::uint32_t>(value) == expected_type && static_cast<std::uint32_t>(value >> 32) != 0;
}

bool line_handle(std::string_view text, std::uint64_t& value) {
    return typed_handle(text, 56, value)
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
        || typed_handle(text, 57, value)
#endif
    ;
}

bool country_tag(std::string_view tag) {
    if (tag.size() != 3) return false;
    for (const char ch : tag) if (ch < 'A' || ch > 'Z') return false;
    return true;
}

const Line* find_line(const Snapshot& snapshot, std::uint64_t handle) {
    const Line* found = nullptr;
    for (const auto& line : snapshot.lines) {
        if (line.handle != handle) continue;
        if (found) return nullptr;
        found = &line;
    }
    return found;
}

bool observed_variant(const Snapshot& snapshot, std::uint64_t handle) {
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
    if (!snapshot.available_models_known) return false;
    return std::any_of(snapshot.available_models.begin(), snapshot.available_models.end(),
                       [handle](const auto& model) { return model.handle == handle; });
#else
    for (const auto& line : snapshot.lines) {
        if (static_cast<std::uint32_t>(line.handle) == 56 && line.equipment_variant_handle == handle) return true;
    }
    return false;
#endif
}

void model_json(std::ostream& out, std::uint64_t handle, std::uint64_t manufacturer,
                bool key_known, std::string_view type_key) {
    out << "{\"handle\":\"0x" << std::hex << handle << std::dec << "\",\"native_type\":"
        << static_cast<std::uint32_t>(handle) << ",\"native_id\":" << (handle >> 32)
        << ",\"equipment_type_key\":";
    if (key_known && !type_key.empty()) out << json_string(type_key);
    else out << "null";
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
    out << ",\"manufacturer_known\":false,\"manufacturer_semantics\":\"unknown\"";
#endif
    out << ",\"manufacturer_handle\":";
    if (manufacturer) out << "\"0x" << std::hex << manufacturer << std::dec << '"';
    else out << "null";
    out << '}';
}

void line_json(std::ostream& out, const Line& line) {
    out << "{\"handle\":\"0x" << std::hex << line.handle << std::dec
        << "\",\"native_type\":" << static_cast<std::uint32_t>(line.handle)
        << ",\"native_id\":" << (line.handle >> 32)
        << ",\"priority\":" << line.priority
        << ",\"requested_factories\":" << line.requested_factories
        << ",\"active_factories\":" << line.active_factories
        << ",\"auxiliary_factory_count_raw\":" << line.auxiliary_factory_count_raw
        << ",\"equipment_variant\":";
    if (line.equipment_variant_handle)
        model_json(out, line.equipment_variant_handle, line.manufacturer_handle,
                   line.equipment_type_key_known, line.equipment_type_key);
    else out << "null";
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 4
    out << ",\"factory_efficiency\":{\"known\":" << (line.efficiency_known ? "true" : "false")
        << ",\"current_raw\":";
    if (line.efficiency_known) out << line.efficiency_current_raw;
    else out << "null";
    out << ",\"cap_raw\":";
    if (line.efficiency_known) out << line.efficiency_cap_raw;
    else out << "null";
    out << ",\"native_scale\":32768,\"renderer_fraction_denominator\":3276800}";
#elif IRON_PRODUCTION_LIFECYCLE_VERSION >= 5
    out << ",\"factory_efficiency\":{\"current_known\":" << (line.efficiency_known ? "true" : "false")
        << ",\"current_raw\":";
    if (line.efficiency_known) out << line.efficiency_current_raw;
    else out << "null";
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 14
    out << ",\"current_source_rva\":" << (static_cast<std::uint32_t>(line.handle)==56?"\"0x19bef10\"":"null") << ",\"cap_known\":false,\"cap_raw\":null"
#else
    out << ",\"current_source_rva\":\"0x19bef10\",\"cap_known\":false,\"cap_raw\":null"
#endif
        << ",\"native_scale\":32768,\"percentage_points_divisor\":32768,"
        << "\"normalized_fraction_denominator\":3276800}";
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 15
    out << ",\"line_kind\":" << json_string(static_cast<std::uint32_t>(line.handle)==71?"ship_refit":(static_cast<std::uint32_t>(line.handle)==57?"naval":"military"))
        << ",\"refit_source_ship_handle\":";
    if(line.refit_source_ship_handle)out<<"\"0x"<<std::hex<<line.refit_source_ship_handle<<std::dec<<'"';else out<<"null";
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    out << ",\"naval_work\":";
    if(line.naval_work_known)out<<"{\"known\":true,\"produced_raw\":"<<line.naval_produced_raw
        <<",\"unit_cost_raw\":"<<line.naval_unit_cost_raw<<",\"cached_speed_raw\":"<<line.naval_speed_raw
        <<",\"fixed_scale\":100000,\"reserved_manpower\":"<<line.naval_reserved_manpower
        <<",\"amount\":"<<line.naval_amount<<",\"refund_status\":\"not_inferred\"}";
    else out<<"null";
    out<<",\"manufacturer_assignment\":{\"known\":"<<(line.line_manufacturer_known?"true":"false")<<",\"handle\":";
    if(line.line_manufacturer_handle)out<<"\"0x"<<std::hex<<line.line_manufacturer_handle<<std::dec<<'"';else out<<"null";
    out<<'}';
#endif
    out << '}';
}

void snapshot_json(std::ostream& out, std::string_view tag, const Snapshot& snapshot) {
    out << "{\"country\":" << json_string(tag)
        << ",\"country_index\":" << snapshot.country
        << ",\"played\":" << (snapshot.country == snapshot.played ? "true" : "false")
        << ",\"date_raw\":" << snapshot.date_raw
        << ",\"paused\":" << (snapshot.paused ? "true" : "false")
        << ",\"queue_count\":" << snapshot.queue_count
        << ",\"political_power_raw\":";
    if (snapshot.political_power_known) out << snapshot.political_power_raw;
    else out << "null";
    out << ",\"political_power_scale\":100000,\"army_experience_raw\":null"
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 4
        << ",\"factory_supply\":null,\"efficiency_source\":\"native_line_getters\","
        << "\"efficiency_native_scale\":32768,\"efficiency_renderer_fraction_denominator\":3276800,"
        << "\"efficiency_renderer_formula\":\"raw / 3276800 = normalized fraction; raw / 32768 = percentage points\","
        << "\"lines\":[";
#else
        << ",\"factory_supply\":null,\"efficiency_raw\":null,\"lines\":[";
#endif
    std::int64_t active_sum = 0;
    std::int64_t requested_sum = 0;
    for (std::size_t i = 0; i < snapshot.lines.size(); ++i) {
        if (i) out << ',';
        line_json(out, snapshot.lines[i]);
        active_sum += snapshot.lines[i].active_factories;
        requested_sum += snapshot.lines[i].requested_factories;
    }
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
    out << "],\"active_factories_sum\":" << active_sum
        << ",\"requested_factories_sum\":" << requested_sum
        << ",\"model_catalog_known\":" << (snapshot.available_models_known ? "true" : "false")
        << ",\"model_catalog_count\":";
    if (snapshot.available_models_known) out << snapshot.available_models.size();
    else out << "null";
    out << '}';
#else
    out << "],\"active_factories_sum\":" << active_sum
        << ",\"requested_factories_sum\":" << requested_sum << '}';
#endif
}

std::string error(std::string_view message) {
    return "{\"ok\":false,\"ready\":false,\"error\":" + json_string(message) +
           ",\"posted\":false,\"effect_verified\":false}";
}

std::string status() {
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    return R"({"ok":true,"operation":"native_production_active_naval_v19","ready":true,"experimental":false,"abi_ready":true,"live_validated":true,"live_validation_basis":"normal_ctor_Can_queue_14_17_and_work_read_18","active_naval_write_live_validated_at_build":false,"same_candidate_active_write_record_required":true,"normal_command_queue":true,"active_naval_model_set":true,"active_naval_remove":true,"military_writes":false,"add_line":false,"MIO_selection":false,"refit_writes":false,"source_scope":"active_no_MIO_exact_nonnegative_work_guard","model_scope":"different_equipment_definitions_only","remove_zero_progress_allowed":true,"work_scale":100000,"command_fee_raw":null,"refund_status":"not_inferred","independent_readback_required":true})";
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    return R"({"ok":true,"operation":"native_production_lifecycle_exp_v18","ready":false,"experimental":true,"abi_ready":true,"live_validated":false,"normal_command_queue":true,"active_naval_model_set":true,"active_naval_remove":true,"military_writes":false,"add_line":false,"MIO_selection":false,"refit_writes":false,"source_scope":"active_no_MIO_with_positive_invested_work","model_scope":"different_equipment_definitions_only","work_scale":100000,"command_fee_raw":null,"refund_status":"not_inferred","independent_readback_required":true})";
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
    return "{\"ok\":true,\"operation\":\"" IRON_PRODUCTION_LIFECYCLE_OPERATION "\","
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 8
           "\"ready\":true,\"experimental\":false,\"abi_ready\":true,\"live_validated\":true,"
#else
           "\"ready\":false,\"experimental\":true,\"abi_ready\":true,\"live_validated\":false,"
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
           "\"variant_manufacturer_semantics\":\"unknown\",\"add_manufacturer_selection\":\"explicit_none_only\","
#endif
           "\"read_only\":false,\"normal_command_queue\":true,\"military_line_add\":true,"
           "\"military_model_set\":true,\"military_line_remove\":true,"
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
           "\"naval_line_add\":true,\"naval_line_remove\":true,"
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 14
           "\"naval_model_set\":true,\"naval_model_set_manufacturer_scope\":\"verified_source_none\","
#else
           "\"naval_model_set\":false,"
#endif
#endif
           "\"model_catalog_source\":\"normal_gui_equipments_grid_country_production_manager\","
           "\"model_catalog_complete_for_native_pool\":true,\"equipment_database_complete\":false,"
           "\"efficiency_current_getter_rva\":\"0x19bef10\",\"efficiency_cap_raw\":null,"
           "\"efficiency_cap_status\":\"unknown\",\"efficiency_native_scale\":32768,"
           "\"efficiency_renderer_fraction_denominator\":3276800,\"ship_refit\":false,"
           "\"command_fee_raw\":null,\"army_experience_raw\":null,\"effect_verified\":false}";
#elif IRON_PRODUCTION_LIFECYCLE_VERSION >= 5
    return "{\"ok\":true,\"operation\":\"" IRON_PRODUCTION_LIFECYCLE_OPERATION "\","
           "\"ready\":false,\"experimental\":true,\"abi_ready\":true,\"live_validated\":false,"
           "\"read_only\":true,\"line_efficiency_native_read\":true,"
           "\"efficiency_current_getter_rva\":\"0x19bef10\",\"efficiency_cap_raw\":null,"
           "\"efficiency_cap_status\":\"unknown\",\"efficiency_native_scale\":32768,"
           "\"efficiency_renderer_fraction_denominator\":3276800,\"normal_command_queue\":false,"
           "\"equipment_database_complete\":false,\"target_models\":\"current_owned_queue_variants_only\"}";
#elif IRON_PRODUCTION_LIFECYCLE_VERSION == 4
    return "{\"ok\":true,\"operation\":\"" IRON_PRODUCTION_LIFECYCLE_OPERATION "\","
           "\"ready\":false,\"experimental\":true,\"abi_ready\":true,\"live_validated\":false,"
           "\"read_only\":true,\"line_efficiency_native_read\":true,"
           "\"efficiency_current_getter_rva\":\"0x19bf350\",\"efficiency_cap_getter_rva\":\"0x19bef10\","
           "\"efficiency_native_scale\":32768,\"efficiency_renderer_fraction_denominator\":3276800,"
           "\"normal_command_queue\":false,\"equipment_database_complete\":false,"
           "\"target_models\":\"current_owned_queue_variants_only\"}";
#else
    return "{\"ok\":true,\"operation\":\"" IRON_PRODUCTION_LIFECYCLE_OPERATION "\","
           "\"ready\":false,\"experimental\":true,\"abi_ready\":true,\"live_validated\":false,"
           "\"normal_command_queue\":true,\"military_line_add\":true,\"military_model_set\":true,"
           "\"military_line_remove\":true,\"target_models\":\"current_owned_queue_variants_only\","
           "\"equipment_database_complete\":false,\"ship_refit\":false,\"naval_line_actions\":false,"
           "\"command_fee_raw\":null,\"army_experience_raw\":null,\"efficiency_raw\":null,"
           "\"effect_verified\":false,\"independent_readback_required\":true}";
#endif
}

}  // namespace

std::string command(const Api& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.empty()) return error("expected status, list, models or military line build/post action");
    if (args[0] == "status" && args.size() == 1) return status();

    const bool list = args[0] == "list";
    const bool models = args[0] == "models";
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    const bool add_build=false,add_post=false;
    const bool set_build=args[0]=="naval_model_build",set_post=args[0]=="naval_model_post";
    const bool remove_build=args[0]=="naval_remove_build",remove_post=args[0]=="naval_remove_post";
    const bool refit=false,refit_post=false;
#else
    const bool add_build = args[0] == "line_add_build";
    const bool add_post = args[0] == "line_add_post";
    const bool set_build = args[0] == "line_model_build";
    const bool set_post = args[0] == "line_model_post";
    const bool refit=false, refit_post=false;
    const bool remove_build = args[0] == "line_remove_build";
    const bool remove_post = args[0] == "line_remove_post";
#endif
    const bool add = add_build || add_post;
    const bool set = set_build || set_post;
    const bool remove = remove_build || remove_post || refit;
    const bool post = add_post || set_post || remove_post || refit_post;
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 4 || IRON_PRODUCTION_LIFECYCLE_VERSION == 5
    if (!list && !models && !(args[0] == "status" && args.size() == 1))
        return error("production lifecycle read-only experiment supports only status, list and models");
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
    [[maybe_unused]] constexpr std::size_t add_arguments = 6;
#else
    [[maybe_unused]] constexpr std::size_t add_arguments = 5;
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    if((!list&&!models&&!set&&!remove)||args.size()!=((list||models)?2:(set?12:11)))return error("invalid v18 active naval payload");
#else
    if ((!list && !models && !add && !set && !remove) ||
        args.size() != ((list || models) ? 2 : (add ? add_arguments : ((set || refit) ? 8 : 7)))) {
        return error("invalid production-lifecycle payload");
    }
#endif
    if (!country_tag(args[1])) return error("country tag must be three uppercase letters");

    Snapshot snapshot;
    if (!api.read || !api.read(api.context, args[1], snapshot))
        return error("complete owned military production snapshot unavailable");
    if (snapshot.country != snapshot.played) return error("requires the current played country");

    if (list) {
        std::ostringstream out;
        out << "{\"ok\":true,\"ready\":" IRON_LIFECYCLE_READY ",\"kind\":\"production_lifecycle_snapshot\",\"snapshot\":";
        snapshot_json(out, args[1], snapshot);
        out << ",\"effect_verified\":false}";
        return out.str();
    }
    if (models) {
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
        if (!snapshot.available_models_known)
            return error("complete normal-GUI own-country equipment candidate list is unavailable");
        std::ostringstream out;
        out << "{\"ok\":true,\"ready\":" IRON_LIFECYCLE_READY ",\"kind\":\"native_gui_equipment_candidates\","
            << "\"source\":\"country_production_manager+0xa0_native_equipment_grid\","
            << "\"country\":" << json_string(args[1]) << ",\"scope\":\"current_played_country_only\","
            << "\"normal_gui_base_pool_filters_reproduced\":true,\"complete_for_native_pool\":true,"
            << "\"display_category_filter_applied\":false,"
            << "\"complete_database\":false,"
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
            << "\"date_raw\":" << snapshot.date_raw << ",\"paused\":" << (snapshot.paused ? "true" : "false") << ','
#endif
            << "\"models\":[";
        for (std::size_t i = 0; i < snapshot.available_models.size(); ++i) {
            const auto& model = snapshot.available_models[i];
            if (i) out << ',';
            out << "{\"handle\":\"0x" << std::hex << model.handle << std::dec
                << "\",\"native_type\":" << static_cast<std::uint32_t>(model.handle)
                << ",\"native_id\":" << (model.handle >> 32) << ",\"equipment_type_key\":";
            if (model.equipment_type_key_known && !model.equipment_type_key.empty())
                out << json_string(model.equipment_type_key);
            else out << "null";
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
            out << ",\"manufacturer_known\":false,\"manufacturer_semantics\":\"unknown\"";
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
            out << ",\"factory_category\":" << json_string(model.factory_category)
                << ",\"factory_category_known\":" << (model.factory_category != "unknown" ? "true" : "false");
#endif
            out << ",\"manufacturer_handle\":";
            if (model.manufacturer_handle)
                out << "\"0x" << std::hex << model.manufacturer_handle << std::dec << '"';
            else out << "null";
            out << ",\"used_by_line_handles\":[";
            bool first_line = true;
            for (const auto& line : snapshot.lines) {
                if (line.equipment_variant_handle != model.handle) continue;
                if (!first_line) out << ',';
                first_line = false;
                out << "\"0x" << std::hex << line.handle << std::dec << '"';
            }
            out << "]}";
        }
        out << "]}";
        return out.str();
#else
        std::vector<std::uint64_t> seen;
        std::ostringstream out;
        out << "{\"ok\":true,\"ready\":false,\"kind\":\"observed_equipment_variants\","
            << "\"source\":\"current_owned_military_production_lines\",\"complete_database\":false,\"models\":[";
        bool first = true;
        for (const auto& line : snapshot.lines) {
            if (static_cast<std::uint32_t>(line.handle) != 56 || !line.equipment_variant_handle) continue;
            if (std::find(seen.begin(), seen.end(), line.equipment_variant_handle) != seen.end()) continue;
            seen.push_back(line.equipment_variant_handle);
            if (!first) out << ',';
            first = false;
            out << "{\"handle\":\"0x" << std::hex << line.equipment_variant_handle << std::dec
                << "\",\"native_type\":" << static_cast<std::uint32_t>(line.equipment_variant_handle)
                << ",\"native_id\":" << (line.equipment_variant_handle >> 32)
                << ",\"equipment_type_key\":";
            if (line.equipment_type_key_known && !line.equipment_type_key.empty())
                out << json_string(line.equipment_type_key);
            else out << "null";
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
            out << ",\"manufacturer_known\":false,\"manufacturer_semantics\":\"unknown\"";
#endif
            out << ",\"manufacturer_handle\":";
            if (line.manufacturer_handle) out << "\"0x" << std::hex << line.manufacturer_handle << std::dec << '"';
            else out << "null";
            out << ",\"used_by_line_handles\":[";
            bool first_line = true;
            for (const auto& user : snapshot.lines) {
                if (user.equipment_variant_handle != line.equipment_variant_handle) continue;
                if (!first_line) out << ',';
                first_line = false;
                out << "\"0x" << std::hex << user.handle << std::dec << '"';
            }
            out << "]}";
        }
        out << "]}";
        return out.str();
#endif
    }

    int date_raw{};
    Request request;
    if (!decimal(args[2], date_raw)) return error("invalid date_raw");
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    request.action=set?Action::set_model:Action::remove_line;
    if(!typed_handle(args[3],57,request.line_handle)||!decimal(args[4],request.expected_priority)||
       !decimal(args[5],request.expected_requested_factories)||!decimal(args[6],request.expected_active_factories)||
       !typed_handle(args[7],70,request.expected_equipment_variant_handle)||
       (set&&!typed_handle(args[8],70,request.target_equipment_variant_handle))||
       !decimal(args[set?9:8],request.expected_produced_raw)||!decimal(args[set?10:9],request.expected_unit_cost_raw)||
       !decimal(args[set?11:10],request.expected_reserved_manpower))return error("invalid active naval typed identity or progress guards");
    if(request.expected_active_factories<=0||request.expected_produced_raw<0||(IRON_PRODUCTION_LIFECYCLE_VERSION==18&&request.expected_produced_raw==0)||request.expected_unit_cost_raw<=0||request.expected_reserved_manpower<0)
        return error("requires actual active dockyards and exact valid work guards");
#else
    if (add) {
        request.action = Action::add_line;
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
        if (args[5] != "none") return error("v7 Add requires explicit manufacturer selection none; other MIO selection is unimplemented");
        request.manufacturer_none_selected = true;
#endif
        if (!decimal(args[3], request.expected_queue_count) ||
            !typed_handle(args[4], 70, request.target_equipment_variant_handle))
            return error("line_add requires expected queue count and a full native equipment-variant handle");
    } else if (set) {
        request.action = Action::set_model;
        if (!line_handle(args[3], request.line_handle) ||
            !decimal(args[4], request.expected_priority) ||
            !decimal(args[5], request.expected_requested_factories) ||
            !typed_handle(args[6], 70, request.expected_equipment_variant_handle) ||
            !typed_handle(args[7], 70, request.target_equipment_variant_handle))
            return error("line_model requires typed handles, expected priority/request and target model");
    } else if(refit){
        return error("refit writes are pending");
    } else {
        request.action = Action::remove_line;
        if (!line_handle(args[3], request.line_handle) ||
            !decimal(args[4], request.expected_priority) ||
            !decimal(args[5], request.expected_requested_factories) ||
            !typed_handle(args[6], 70, request.expected_equipment_variant_handle))
            return error("line_remove requires a full typed line handle and exact current line guards");
    }

#endif
    if (!snapshot.paused) return error("requires a paused game");
    if (date_raw <= 0 || snapshot.date_raw != date_raw) return error("date changed since snapshot");
    if (snapshot.queue_count < 0 || static_cast<int>(snapshot.lines.size()) != snapshot.queue_count)
        return error("native production queue count is inconsistent");

    if (add) {
        if (request.expected_queue_count < 0 || request.expected_queue_count != snapshot.queue_count)
            return error("production queue count changed since snapshot");
        if (!observed_variant(snapshot, request.target_equipment_variant_handle)) {
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
            return error("target model is not an exact candidate in the current normal-GUI own-country catalog");
#else
            return error("target model is not an exact native variant observed in this country queue");
#endif
        }
    } else {
        const auto* target = find_line(snapshot, request.line_handle);
        if (!target) return error("line handle is not present exactly once in the current country queue");
        if (static_cast<std::uint32_t>(target->handle) != 56
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
            && static_cast<std::uint32_t>(target->handle) != 57
#endif
        ) {
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
            return error("production line native type is outside this operation scope");
#else
            return error("only native military production lines are enabled");
#endif
        }
        if (target->priority != request.expected_priority ||
            target->requested_factories != request.expected_requested_factories ||
            target->equipment_variant_handle != request.expected_equipment_variant_handle)
            return error("line priority, requested factories or equipment model changed since snapshot");
        if (set) {
            if (request.target_equipment_variant_handle == request.expected_equipment_variant_handle)
                return error("target equipment model is already selected");
            if (!observed_variant(snapshot, request.target_equipment_variant_handle)) {
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 6
                return error("target model is not an exact candidate in the current normal-GUI own-country catalog");
#else
                return error("target model is not an exact native variant observed in this country queue");
#endif
            }
        }
    }

#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    const auto* guarded=find_line(snapshot,request.line_handle);
    if(!guarded||!guarded->naval_work_known||!guarded->line_manufacturer_known||guarded->line_manufacturer_handle!=0||guarded->active_factories!=request.expected_active_factories||
       guarded->naval_produced_raw!=request.expected_produced_raw||guarded->naval_unit_cost_raw!=request.expected_unit_cost_raw||
       guarded->naval_reserved_manpower!=request.expected_reserved_manpower)return error("active naval work baseline changed since snapshot");
#endif
    Result result;
    if (!api.command || !api.command(api.context, snapshot, request, post, result))
        return error(result.error.empty() ? "native command construction or identity verification failed" : result.error);

    const bool identities_verified = add ? result.target_identity_verified :
        (set ? result.source_identity_verified && result.target_identity_verified : result.source_identity_verified);
    const bool accepted = identities_verified && result.constructed_verified && result.can_execute &&
                          (!post || (result.posted && result.queue_accepted));
    std::ostringstream out;
    out << "{\"ok\":" << (accepted ? "true" : "false")
        << ",\"ready\":" IRON_LIFECYCLE_READY ",\"action\":"
        #if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
        << json_string(refit?"ship_refit_remove":(add ? "production_line_add" : (set ? "production_line_set_model" : "production_line_remove")))
#else
        << json_string(add ? "military_line_add" : (set ? "military_line_set_model" : "military_line_remove"))
#endif
        << ",\"source_identity_required\":" << (add ? "false" : "true")
        << ",\"source_identity_verified\":";
    if (add) out << "null";
    else out << (result.source_identity_verified ? "true" : "false");
    out << ",\"target_identity_required\":" << (remove ? "false" : "true")
        << ",\"target_identity_verified\":";
    if (remove) out << "null";
    else out << (result.target_identity_verified ? "true" : "false");
    out
        << ",\"constructed_verified\":" << (result.constructed_verified ? "true" : "false")
        << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
        << ",\"posted\":" << (result.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (result.queue_accepted ? "true" : "false")
        << ",\"effect_verified\":false,\"readback_required\":" << (post ? "true" : "false")
        << ",\"command_fee_raw\":null,\"army_experience_raw\":null,\"factory_supply\":null,"
        << "\"efficiency_raw\":null,\"before_queue_count\":" << snapshot.queue_count
        << ",\"political_power_before_raw\":";
    if (snapshot.political_power_known) out << snapshot.political_power_raw;
    else out << "null";
    if (add || set)
        out << ",\"target_equipment_variant_handle\":\"0x" << std::hex
            << request.target_equipment_variant_handle << std::dec << '"';
    if (request.line_handle) out << ",\"line_handle\":\"0x" << std::hex << request.line_handle << std::dec << '"';
    if (request.expected_equipment_variant_handle)
        out << ",\"expected_equipment_variant_handle\":\"0x" << std::hex
            << request.expected_equipment_variant_handle << std::dec << '"';
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
    out << ",\"variant_manufacturer_semantics\":\"unknown\",\"manufacturer_selection\":"
        << (add ? "\"none\"" : "null");
#endif
    if (result.resolved_manufacturer_handle)
        out << ",\"resolved_manufacturer_handle\":\"0x" << std::hex
            << result.resolved_manufacturer_handle << std::dec << '"';
    else out << ",\"resolved_manufacturer_handle\":null";
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
    out<<",\"invested_work_before_raw\":"<<request.expected_produced_raw<<",\"unit_cost_before_raw\":"<<request.expected_unit_cost_raw
       <<",\"work_fixed_scale\":100000,\"reserved_manpower_before\":"<<request.expected_reserved_manpower
       <<",\"industrial_refund_status\":\"not_inferred\",\"progress_policy\":"
       <<(set?"\"cross_equipment_definition_reset_by_normal_Set_exec\"":"\"line_work_discarded_by_normal_Remove\"");
#endif
    if (!result.error.empty()) out << ",\"error\":" << json_string(result.error);
    out << '}';
    return out.str();
}

}  // namespace iron::production_lifecycle
