#include "army_special_plan_stock.hpp"

namespace {
using namespace iron::stock_army_plan;
constexpr char operation[]="native_army_amphibious_readiness_v1";
constexpr std::int64_t progress_scale=100000;
using PrepareHours = int (__fastcall*)(Address);
using ConvoysForUnit = int (__fastcall*)(Address);
using StockReady = bool (__fastcall*)(Address,void*);
using SeaGate = bool (__fastcall*)(Address,void*,void*);

struct UnitReadiness {
    Handle id{};
    int province{};
    bool at_start{};
};

bool describe(std::ostream& out,const ProvinceDirectory& provinces,const std::unordered_map<Address,const iron::NativeArmyUnit*>& units,
              Handle group_handle,Address order,int id) {
    std::vector<Address> members;
    std::vector<int> targets;
    std::int64_t progress{}, required_convoys{};
    Address original_source{};
    int source{}, reserved{};
    unsigned char executing{};
    if (!read(order+0xb8,source) || source<0 || !read(order+0xd8,progress) || progress<0
        || !read(order+0x10,reserved) || reserved<0 || !read(order+0x248,executing) || executing>1
        || !list_at(order+0x210,members) || !list_at(order+0x70,targets)) return false;
    if (source && !(original_source=provinces.get(source))) return false;
    const int needed=reinterpret_cast<PrepareHours>(image+0x10b1a90)(order);
    if (needed<0) return false;
    bool members_at_source=!members.empty() && original_source;
    std::vector<UnitReadiness> positions;
    for (Address member:members) {
        const auto found=units.find(member);
        if (found==units.end()) return false;
        const auto unit=found->second->pointer;
        Address position{}, transport_or_state{};
        int province{};
        unsigned subtype{};
        if (!read(unit+0x1f0,position) || (position && (!typed(position,0x29ee358) || !read(position+0xa4,province)))
            || !read(unit+8,subtype) || !read(unit+0x2f8,transport_or_state)) return false;
        const bool here=original_source && position==original_source;
        positions.push_back({found->second->handle,province,here});
        members_at_source=members_at_source&&here;
        // The original reserved-convoy tooltip sums exactly these own divisions.
        if (subtype==0 && !transport_or_state) {
            const int count=reinterpret_cast<ConvoysForUnit>(image+0x10a7010)(unit);
            if (count<0) return false;
            required_convoys+=count;
        }
    }
    std::sort(positions.begin(),positions.end(),[](const auto& a,const auto& b){return a.id<b.id;});
    const bool has_route=original_source && !targets.empty() && !members.empty();
    const bool stock=has_route&&reinterpret_cast<StockReady>(image+0x10b3840)(order,nullptr);
    const bool sea_gate=has_route&&reinterpret_cast<SeaGate>(image+0x10c2a10)(order,nullptr,nullptr);

    out << "{\"group_handle\":";
    handle_json(out,group_handle);
    out << ",\"order_id\":" << id << ",\"source_port_id\":" << source << ",\"executing\":" << (executing==1)
        << ",\"target_province_ids\":[";
    for (std::size_t i=0;i<targets.size();++i) {
        if (i) out << ',';
        out << targets[i];
    }
    out << "],\"preparation_progress_raw\":" << progress << ",\"preparation_scale_per_hour\":" << progress_scale
        << ",\"preparation_required_hours\":" << needed << ",\"preparation_ready\":" << (progress>=needed*progress_scale)
        << ",\"convoys_reserved\":" << reserved << ",\"convoys_required\":" << required_convoys
        << ",\"convoys_ready\":" << (reserved>=required_convoys) << ",\"all_assigned_at_start\":" << members_at_source
        << ",\"stock_ready\":" << stock << ",\"stock_sea_zone_gate\":";
    if (has_route) out << sea_gate;
    else out << "null";
    out << ",\"assigned_units\":[";
    for (std::size_t i=0;i<positions.size();++i) {
        if (i) out << ',';
        const auto& row=positions[i];
        out << "{\"unit_handle\":";
        handle_json(out,row.id);
        out << ",\"province_id\":" << row.province << ",\"at_start\":" << row.at_start << '}';
    }
    out << "]}";
    return true;
}

std::string request(std::string_view payload) {
    const auto args=words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_army_amphibious_readiness_v1\",\"ready\":true,\"read_only\":true}";
    int date{};
    if (args.size()!=3 || args[0]!="list" || !resolve_number(args[2],date)) return error("expected list TAG date");

    iron::NativeArmySnapshot own;
    ProvinceDirectory provinces;
    std::string problem;
    Address clock{};
    if (!iron::read_native_army_snapshot(image,args[1],own,problem) || own.date_raw!=date
        || !paused_actor(own,clock) || !provinces.load()) return error("requires current own paused orders and date");
    std::unordered_map<Address,const iron::NativeArmyUnit*> units;
    for (const auto& unit:own.units) units.emplace(unit.pointer+0xb8,&unit);

    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"plans\":[";
    bool first=true;
    for (const auto& group:own.armies) {
        if (!visit_registered_orders(group,[&](Address order,int id,unsigned kind) {
            if (kind!=3) return true;
            if (!first) out << ',';
            first=false;
            return describe(out,provinces,units,group.handle,order,id);
        })) return error("owned original readiness or group inventory unavailable");
    }
    if (!paused_actor(own,clock)) return error("current player or pause changed");
    return out.str()+"]}";
}

const char* __cdecl callback(Address base,const char* payload) {
    static thread_local std::string out;
    out=base==image ? request(payload) : error("image mismatch");
    return out.c_str();
}

DWORD WINAPI initialize(void*) {
    image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t exe[32768]{};
    if (!GetModuleFileNameW(nullptr,exe,32768) || iron::game_build::identify(iron::sidecar::hash_file(exe))!=&iron::game_build::v1_19_5_0) return 12;
    if (!( iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c")
        && iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d")
        && iron::sidecar::pin(image,0x2284870,"4883ec288b013d6812000076")
        && iron::sidecar::pin(image,0xc4f0e0,"488b81a0020000c3cccccccc")
        && iron::sidecar::pin(image,0xc402a0,"48895c240848896c24104889")
        && iron::sidecar::pin(image,0x10b1a90,"48895c241848896c24205657")
        && iron::sidecar::pin(image,0x10b1bd3,"8d0440c1e003e9b600000083")
        && iron::sidecar::pin(image,0x10b3a5d,"49f7add800000048c1fa0e48")
        && iron::sidecar::pin(image,0x10b3840,"48895c241055565741544155")
        && iron::sidecar::pin(image,0x10b38ab,"4839b0f8020000750a488bc8")
        && iron::sidecar::pin(image,0x10b38c7,"418b5d10488d059e1c20ff4c")
        && iron::sidecar::pin(image,0x10be0ae,"4c39b0f0010000750b4883c3")
        && iron::sidecar::pin(image,0x10a7010,"40534883ec2033db448bc348")
        && iron::sidecar::pin(image,0x10c2a10,"488bc44c8940184889501055")
        && iron::sidecar::pin(image,0x10be133,"e8d84800004c8d5c2470498b")
        && iron::sidecar::pin(image,0x10be97a,"e8c14effffeb0a83f8047509")
    )) return 13;
    return add(operation,callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if (reason==DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const HANDLE init=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);
        if (!init) return FALSE;
        CloseHandle(init);
    }
    return TRUE;
}
