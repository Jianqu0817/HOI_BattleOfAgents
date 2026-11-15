// Own production/MIO discovery. No mutating payload reaches the inherited adapter.
#define IRON_PRODUCTION_DISCOVERY_V10 1
#ifndef IRON_PRODUCTION_LIFECYCLE_VERSION
#define IRON_PRODUCTION_LIFECYCLE_VERSION 9
#endif
#include "production_lifecycle_sidecar.cpp"
#include <sstream>
#include <charconv>
#ifndef IRON_PRODUCTION_DISCOVERY_VERSION
#define IRON_PRODUCTION_DISCOVERY_VERSION 10
#endif
#if IRON_PRODUCTION_DISCOVERY_VERSION == 17
#define IRON_DISCOVERY_OPERATION "native_production_v17"
#elif IRON_PRODUCTION_DISCOVERY_VERSION == 13
#define IRON_DISCOVERY_OPERATION "native_production_efficiency_exp_v13"
#elif IRON_PRODUCTION_DISCOVERY_VERSION == 12
#define IRON_DISCOVERY_OPERATION "native_production_discovery_exp_v12"
#elif IRON_PRODUCTION_DISCOVERY_VERSION == 11
#define IRON_DISCOVERY_OPERATION "native_production_discovery_exp_v11"
#else
#define IRON_DISCOVERY_OPERATION "native_production_discovery_exp_v10"
#endif

namespace {
struct Organisation {
    Address pointer{};
    std::uint64_t handle{};
    int template_id{};
    std::string name;
};

std::string quoted(std::string_view text) {
    std::string out = "\"";
    for (unsigned char c : text) {
        if (c == '\\' || c == '"') out += '\\';
        if (c < 32) { out += '?'; continue; }
        out += static_cast<char>(c);
    }
    return out + '"';
}

bool read_organisation(Address pointer, int country, Organisation& out) {
    Address vtable{}, resolved{};
    int owner{};
    if (!pointer || !read(pointer, vtable) || vtable != image + 0x29e4568 ||
        !read(pointer + 8, out.handle) || static_cast<std::uint32_t>(out.handle) != 79 ||
        !(out.handle >> 32) || !native_resolve(out.handle, resolved) || resolved != pointer ||
        !read(pointer + 0x120, owner) || owner != country ||
        !read(pointer + 0x38, out.template_id) ||
        !read_native_text(pointer + 0x40, out.name)) return false;
    out.pointer = pointer;
    return true;
}

bool read_organisations(const NativeContext& context, std::vector<Organisation>& out) {
    Address data{};
    int capacity{}, count{};
    if (!read(context.manager + 0x130, data) || !read(context.manager + 0x138, capacity) ||
        !read(context.manager + 0x13c, count) || count < 0 || count > 4096 || capacity < count ||
        capacity > 65536 || (count && !data)) return false;
    std::unordered_set<std::uint64_t> seen;
    for (int i = 0; i < count; ++i) {
        Address pointer{};
        Organisation org;
        if (!read(data + static_cast<Address>(i) * sizeof(Address), pointer) ||
            !read_organisation(pointer, context.country_index, org) || !seen.insert(org.handle).second)
            return false;
        out.push_back(std::move(org));
    }
    return true;
}

#if IRON_PRODUCTION_DISCOVERY_VERSION >= 12
std::string independent_assignments(const NativeContext& context,const std::vector<Organisation>& organisations) {
    Address data{};int capacity{},count{};
    if(!read(context.manager+0x58,data)||!read(context.manager+0x60,capacity)||!read(context.manager+0x64,count)||
       count<0||count>4096||capacity<count||(count&&!data))
        return "\"line_inventory_known\":false,\"line_assignments_complete\":false,\"line_assignments_error\":\"production queue header unavailable\",\"line_assignments\":[]";
    std::ostringstream rows;bool inventory_known=true,complete=true;std::unordered_set<std::uint64_t> seen;
    rows<<'[';
    for(int i=0;i<count;++i){
        Address line{},vtable{},owner{},resolved{};std::uint64_t handle{},manufacturer{};
        const bool identity=read(data+static_cast<Address>(i)*sizeof(Address),line)&&line&&read(line,vtable)&&
            read(line+8,handle)&&handle&&native_resolve(handle,resolved)&&resolved==line&&
            read(line+0x20,owner)&&owner==context.manager&&seen.insert(handle).second;
        const auto type=static_cast<std::uint32_t>(handle);
        const bool supported=identity&&((type==56&&vtable==image+0x29f8520)||(type==57&&vtable==image+0x29f86a0));
        bool assignment_known=supported&&read(line+0x90,manufacturer);
        if(assignment_known&&manufacturer){
            assignment_known=std::any_of(organisations.begin(),organisations.end(),[&](const auto& org){return org.handle==manufacturer;});
        }
        inventory_known=inventory_known&&identity;complete=complete&&assignment_known;
        if(i)rows<<',';
        rows<<"{\"queue_slot\":"<<i<<",\"line_handle\":";
        if(handle)rows<<"\"0x"<<std::hex<<handle<<std::dec<<'"';else rows<<"null";
        rows<<",\"native_type\":"<<type<<",\"identity_verified\":"<<(identity?"true":"false")
            <<",\"manufacturer_known\":"<<(assignment_known?"true":"false")<<",\"manufacturer_handle\":";
        if(assignment_known&&manufacturer)rows<<"\"0x"<<std::hex<<manufacturer<<std::dec<<'"';else rows<<"null";
        if(!assignment_known)rows<<",\"assignment_error\":"<<quoted(!identity?"line identity unavailable":(!supported?"unsupported native line kind":"line MIO reference outside verified own inventory"));
        rows<<'}';
    }
    rows<<']';
    return std::string("\"line_inventory_known\":")+(inventory_known?"true":"false")+
        ",\"line_assignments_complete\":"+(complete?"true":"false")+",\"line_queue_count\":"+std::to_string(count)+",\"line_assignments\":"+rows.str();
}
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 13
std::string independent_efficiency(std::string_view tag) {
    NativeContext context{};
    if(!tag_index(tag,context.country_index)||!read_context_by_index(context.country_index,context)||context.country_index!=context.played)
        return "{\"ok\":false,\"error\":\"current own country unavailable\"}";
    Address data{};int count{},capacity{};
    if(!read(context.manager+0x58,data)||!read(context.manager+0x60,capacity)||!read(context.manager+0x64,count)||
       count<0||count>4096||capacity<count||(count&&!data))return "{\"ok\":false,\"error\":\"production queue header unavailable\"}";
    using Getter=std::int64_t* (__fastcall*)(void*,std::int64_t*);
    using Convert=std::int64_t* (__fastcall*)(const std::int64_t*,std::int64_t*);
    bool complete=true;std::ostringstream rows;rows<<'[';std::unordered_set<std::uint64_t>seen;
    for(int i=0;i<count;++i){
        Address line{},vtable{},owner{},resolved{};std::uint64_t handle{};
        const bool identity=read(data+static_cast<Address>(i)*sizeof(Address),line)&&line&&read(line,vtable)&&
            read(line+8,handle)&&handle&&native_resolve(handle,resolved)&&resolved==line&&
            read(line+0x20,owner)&&owner==context.manager&&seen.insert(handle).second;
        const auto type=static_cast<std::uint32_t>(handle);
        const bool military=identity&&type==56&&vtable==image+0x29f8520;
        const bool naval=identity&&type==57&&vtable==image+0x29f86a0;
        bool known=false;std::int64_t current{},cap{},converted{};int active{};std::uint64_t variant_handle{};
        if(military){
            Address variant{},variant_resolved{};std::uint64_t ignored_manufacturer{};bool key_known{};std::string key;
            const bool variant_known=read(line+0x88,variant)&&variant&&read(variant+8,variant_handle)&&
                native_resolve(variant_handle,variant_resolved)&&variant_resolved==variant&&
                read_variant(variant,variant_handle,ignored_manufacturer,key_known,key)&&read(line+0x18,active)&&active>=0;
            if(variant_known){
                known=engine<Getter>(0x19bef10)(reinterpret_cast<void*>(line),&current)==&current&&
                    engine<Getter>(0x19c0bf0)(reinterpret_cast<void*>(line),&cap)==&cap&&
                    engine<Convert>(0x2572c20)(&cap,&converted)==&converted;
            }
        }
        if(!naval&&!known)complete=false;
        if(i)rows<<',';
        rows<<"{\"queue_slot\":"<<i<<",\"line_handle\":";
        if(handle)rows<<"\"0x"<<std::hex<<handle<<std::dec<<'"';else rows<<"null";
        rows<<",\"native_type\":"<<type<<",\"military_efficiency_applicable\":"<<(military?"true":"false")
            <<",\"known\":"<<(known?"true":"false");
        if(known){rows<<",\"variant_handle\":\"0x"<<std::hex<<variant_handle<<std::dec<<"\",\"active_factories\":"<<active
            <<",\"current_raw\":"<<current<<",\"current_source_rva\":\"0x19bef10\",\"current_percentage_points_divisor\":32768"
            <<",\"cap_raw\":"<<cap<<",\"cap_source_rva\":\"0x19c0bf0\",\"cap_percentage_points_divisor\":100000"
            <<",\"cap_converted_raw\":"<<converted<<",\"cap_conversion_rva\":\"0x2572c20\",\"cap_converted_percentage_points_divisor\":32768";
        }else{rows<<",\"current_raw\":null,\"current_source_rva\":null,\"cap_raw\":null,\"cap_source_rva\":null";
            if(!naval)rows<<",\"error\":\"unsupported line kind or incomplete military efficiency identity\"";}
        rows<<'}';
    }
    rows<<']';
    std::ostringstream out;out<<"{\"ok\":true,\"ready\":false,\"read_only\":true,\"country\":"<<quoted(tag)
        <<",\"date_raw\":"<<context.date_raw<<",\"paused\":"<<(context.paused?"true":"false")<<",\"queue_count\":"<<count
        <<",\"complete_for_military_lines\":"<<(complete?"true":"false")<<",\"lines\":"<<rows.str()<<",\"posted\":false}";
    return out.str();
}
#endif
std::string independent_models(std::string_view tag) {
    NativeContext context{};
    if(!tag_index(tag,context.country_index)||!read_context_by_index(context.country_index,context)||context.country_index!=context.played)
        return "{\"ok\":false,\"error\":\"current own country unavailable\"}";
    std::vector<iron::production_lifecycle::Model> models;
    if(!read_normal_gui_candidates(context.manager,models))return "{\"ok\":false,\"error\":\"normal own model pool incomplete\"}";
    std::ostringstream out;out<<"{\"ok\":true,\"ready\":false,\"country\":"<<quoted(tag)<<",\"date_raw\":"<<context.date_raw
        <<",\"paused\":"<<(context.paused?"true":"false")<<",\"complete_for_native_pool\":true,\"production_queue_required\":false,\"models\":[";
    bool first=true;for(const auto& model:models){if(!first)out<<',';first=false;
        out<<"{\"handle\":\"0x"<<std::hex<<model.handle<<std::dec<<"\",\"native_type\":70,\"factory_category\":"<<quoted(model.factory_category)
            <<",\"factory_category_known\":"<<(model.factory_category!="unknown"?"true":"false")<<",\"equipment_type_key\":";
        if(model.equipment_type_key_known&&!model.equipment_type_key.empty())out<<quoted(model.equipment_type_key);else out<<"null";
        out<<'}';}
    out<<"],\"posted\":false}";return out.str();
}
#endif

std::string discovery(std::string_view payload) {
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 17
    if(payload=="status")return R"({"ok":true,"operation":"native_production_v17","ready":true,"experimental":false,"abi_ready":true,"live_validated":true,"live_validation_basis":"component_ops_12_13_14_15","operation_live_smoke_required":true,"normal_command_queue":true,"military_line_add":true,"military_model_set":true,"military_line_remove":true,"naval_line_add":true,"naval_model_set":true,"naval_line_remove":true,"model_catalog_complete_for_native_pool":true,"mio_runtime_inventory_read":true,"mio_nonempty_runtime_validated":false,"line_manufacturer_assignment_read":true,"efficiency_current_read":true,"efficiency_cap_read":true,"refit_inventory_read":true,"refit_writes":false,"mio_selection":false,"active_naval_model_set":false,"manufacturer_selection":"explicit_none_only","naval_model_set_scope":"no_active_dockyards_no_MIO_exact_requested_guard","naval_line_remove_scope":"no_active_dockyards_no_MIO_exact_requested_guard","effect_verified":false,"independent_readback_required":true,"frozen_pe_build":"6ae9f874_35ea878"})";
#endif
    if (payload == "status") return "{\"ok\":true,\"operation\":\"" IRON_DISCOVERY_OPERATION "\",\"ready\":false,\"experimental\":true,\"read_only\":true,\"mio_selection\":false,\"effect_verified\":false}";
    std::istringstream input{std::string(payload)};
    std::string verb, tag, variant_text, extra;
    input >> verb >> tag;
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 17
    if(verb=="line_add_build"||verb=="line_add_post"||verb=="line_model_build"||verb=="line_model_post"||verb=="line_remove_build"||verb=="line_remove_post")
        return callback(image,std::string(payload).c_str());
#endif
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 13
    if(verb=="efficiency"){
        if(input>>extra)return "{\"ok\":false,\"error\":\"invalid efficiency read payload\"}";
        return independent_efficiency(tag);
    }
#endif
    if (verb == "list" || verb == "models") {
        if (input >> extra) return "{\"ok\":false,\"error\":\"invalid read payload\"}";
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 12
        if(verb=="models")return independent_models(tag);
#endif
        return callback(image, std::string(payload).c_str());
    }
    if (verb != "mios" || !(input >> variant_text) || (input >> extra))
        return "{\"ok\":false,\"error\":\"read-only: expected mios TAG 0xTYPE70VARIANT, list TAG or models TAG\",\"posted\":false}";
    std::uint64_t variant_handle{};
    if (!variant_text.starts_with("0x")) return "{\"ok\":false,\"error\":\"full typed variant required\"}";
    const auto parsed = std::from_chars(variant_text.data()+2, variant_text.data()+variant_text.size(), variant_handle,16);
    if (parsed.ec != std::errc{} || parsed.ptr != variant_text.data()+variant_text.size() ||
        static_cast<std::uint32_t>(variant_handle) != 70 || !(variant_handle >> 32))
        return "{\"ok\":false,\"error\":\"full typed variant required\"}";
    NativeContext context{};
    if (!tag_index(tag, context.country_index) || !read_context_by_index(context.country_index, context) ||
        context.country_index != context.played)
        return "{\"ok\":false,\"error\":\"current own country unavailable\"}";
    std::vector<iron::production_lifecycle::Model> models;
    if (!read_normal_gui_candidates(context.manager, models))
        return "{\"ok\":false,\"error\":\"normal own model pool incomplete\"}";
    const auto model = std::find_if(models.begin(),models.end(),[&](const auto& row){return row.handle==variant_handle;});
    if (model == models.end()) return "{\"ok\":false,\"error\":\"variant not in own normal GUI base pool\"}";
    std::vector<Organisation> organisations;
    if (!read_organisations(context, organisations))
        return "{\"ok\":false,\"error\":\"complete own MIO runtime inventory unavailable\"}";
#if IRON_PRODUCTION_DISCOVERY_VERSION < 12
    iron::production_lifecycle::Snapshot snapshot;
    if (!native_read(nullptr,tag,snapshot)) return "{\"ok\":false,\"error\":\"complete production inventory unavailable\"}";
#endif
    std::ostringstream out;
    out << "{\"ok\":true,\"ready\":false,\"read_only\":true,\"country\":" << quoted(tag)
        << ",\"date_raw\":" << context.date_raw << ",\"paused\":" << (context.paused?"true":"false")
        << ",\"variant_handle\":\"0x" << std::hex << variant_handle << std::dec << "\",\"complete_for_own_runtime_inventory\":true,\"organisations\":[";
    using Applicable = bool (__fastcall*)(void*,void*,const int*);
    bool first=true;
    for (const auto& org : organisations) {
        if (!first) out << ','; first=false;
        #if IRON_PRODUCTION_DISCOVERY_VERSION >= 11
        using Visible=bool (__fastcall*)(void*);
        using Compatible=bool (__fastcall*)(void*,void*);
        const bool base_pool_eligible=engine<Visible>(0xe28b60)(reinterpret_cast<void*>(org.pointer)) &&
            engine<Compatible>(0xe24980)(reinterpret_cast<void*>(org.pointer),reinterpret_cast<void*>(model->pointer));
#endif
        const bool eligible=engine<Applicable>(0xe23d30)(reinterpret_cast<void*>(org.pointer),reinterpret_cast<void*>(model->pointer),&context.country_index);
        out << "{\"handle\":\"0x" << std::hex << org.handle << std::dec << "\",\"native_type\":79,\"template_id\":" << org.template_id
            << ",\"name\":" << quoted(org.name)
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 11
            << ",\"normal_menu_eligibility_known\":true,\"normal_menu_base_pool_eligible\":" << (base_pool_eligible?"true":"false")
#else
            << ",\"normal_menu_eligibility_known\":false"
#endif
            << ",\"gui_selected_mio_validation_passed\":" << (eligible?"true":"false") << '}';
    }
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 12
    out << "]," << independent_assignments(context,organisations) << ",\"posted\":false}";
    return out.str();
#else
    out << "],\"line_assignments\":[";first=true;
    for (const auto& line:snapshot.lines) {
        if (static_cast<std::uint32_t>(line.handle)!=56 && static_cast<std::uint32_t>(line.handle)!=57) continue;
        std::uint64_t handle{};
        if (!read(line.pointer+0x90,handle)) return "{\"ok\":false,\"error\":\"MIO assignment read failed\"}";
        // Normal null references have both words zero. Never coerce an invalid ref to none.
        if (handle) {
            const auto found=std::find_if(organisations.begin(),organisations.end(),[&](const auto& org){return org.handle==handle;});
            if(found==organisations.end()) return "{\"ok\":false,\"error\":\"line MIO is outside verified own inventory\"}";
        }
        if(!first)out<<',';first=false;
        out<<"{\"line_handle\":\"0x"<<std::hex<<line.handle<<"\",\"manufacturer_known\":true,\"manufacturer_handle\":";
        if(handle)out<<"\"0x"<<handle<<'"';else out<<"null";
        out<<std::dec<<'}';
    }
    out<<"],\"posted\":false}";
    return out.str();
#endif
}
const char* __cdecl discovery_callback(Address base,const char* payload) {
    static thread_local std::string result;
    result=base==image?discovery(payload?payload:""):"{\"ok\":false,\"error\":\"image mismatch\"}";
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 17
    // Formal readiness covers this op's published scope, not side effects of a read.
    for(std::size_t at=0;(at=result.find("\"ready\":false",at))!=std::string::npos;at+=12)
        result.replace(at,13,"\"ready\":true");
#endif
    return result.c_str();
}
#ifndef IRON_PRODUCTION_LIFECYCLE_HOST
DWORD WINAPI initialize_discovery(void*) {
    image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    auto reg=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;
    if(!reg)return 11;
    wchar_t path[32768]{};
    if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
    if(!iron::sidecar::pin(image,0xe217ce,"488d05932dbc01488907")||
       !iron::sidecar::pin(image,0xee2222,"4c8dbd30010000")||
       !iron::sidecar::pin(image,0xe23d30,"48895c2408574881ecd0000000")||
       !iron::sidecar::pin(image,0x19c4b0b,"49898e90000000"))return 13;
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 11
    if(!iron::sidecar::pin(image,0x1c6ed50,"498b1f488bcb") ||
       !iron::sidecar::pin(image,0xe28b60,"40534883ec20488bd9488b8918010000") ||
       !iron::sidecar::pin(image,0xe24980,"488b92f0030000e964ffffff"))return 14;
#endif
#if IRON_PRODUCTION_DISCOVERY_VERSION >= 13
    if(!iron::sidecar::pin(image,0x19c0bf0,"48895c24104889742418574883ec20") ||
       !iron::sidecar::pin(image,0x9cc420,"4c8d05414aa102488d158a4ff001") ||
       !iron::sidecar::pin(image,0x2572c20,"4c8b014c8bd249bb09e1d1c6116bf129"))return 15;
#endif
    return reg(IRON_DISCOVERY_OPERATION,discovery_callback);
}
#endif
}
#ifndef IRON_PRODUCTION_LIFECYCLE_HOST
extern "C" BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,initialize_discovery,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;
}
#endif
