#include "army_special_plan_stock.hpp"

namespace {
using namespace iron::stock_army_plan;
constexpr char operation[]="native_army_amphibious_v1";
constexpr unsigned naval_invasion_type=3;
using SourceGate = bool (__fastcall*)(Address,Address,Address,Address);
using TargetGate = bool (__fastcall*)(Address,int);

struct Plan {
    Address pointer{};
    int id{}, source{};
    bool executing{};
    std::vector<int> destinations;
    std::vector<Handle> assigned;
};

struct Army {
    const iron::NativeArmyGroup* entry{};
    std::vector<Handle> offered;
    std::vector<Plan> plans;
};

bool read_armies(const iron::NativeArmySnapshot& own,std::vector<Army>& armies) {
    std::unordered_map<Address,Handle> members;
    std::unordered_map<Handle,Address> divisions;
    for (const auto& unit:own.units) {
        members.emplace(unit.pointer+0xb8,unit.handle);
        divisions.emplace(unit.handle,unit.pointer);
    }
    for (const auto& group:own.armies) {
        Army navy{&group};
        const bool valid=visit_registered_orders(group,[&](Address order,int id,unsigned kind) {
            if (kind!=naval_invasion_type) return true;
            Plan plan{order,id};
            unsigned char active{};
            std::vector<Address> units;
            if (!read(order+0xb8,plan.source) || plan.source<0 || !read(order+0x248,active) || active>1
                || !list_at(order+0x70,plan.destinations) || !list_at(order+0x210,units)) return false;
            plan.executing=active!=0;
            for (const auto unit:units) {
                const auto row=members.find(unit);
                if (row==members.end()) return false;
                plan.assigned.push_back(row->second);
            }
            std::sort(plan.assigned.begin(),plan.assigned.end());
            navy.plans.push_back(std::move(plan));
            return true;
        });
        if (!valid) return false;
        std::sort(navy.plans.begin(),navy.plans.end(),[](const auto& a,const auto& b){return a.id<b.id;});
        for (const auto handle:group.member_handles)
            if (unit_offered(divisions.at(handle),group.pointer,false)) navy.offered.push_back(handle);
        armies.push_back(std::move(navy));
    }
    return true;
}

void provinces_json(std::ostream& out,const std::vector<int>& items) {
    out << '[';
    for (std::size_t i=0;i<items.size();++i) {
        if (i) out << ',';
        out << items[i];
    }
    out << ']';
}

void plan_json(std::ostream& out,const Plan& plan) {
    out << "{\"order_id\":" << plan.id << ",\"source_port_id\":" << plan.source
        << ",\"executing\":" << plan.executing << ",\"target_province_ids\":";
    provinces_json(out,plan.destinations);
    out << ",\"assigned_unit_handles\":";
    handles_json(out,plan.assigned);
    out << '}';
}

bool province_list(std::string_view text,std::vector<int>& result) {
    if (text=="-") return true;
    while (!text.empty()) {
        int value{};
        const auto comma=text.find(',');
        if (!resolve_number(text.substr(0,comma),value) || value<=0) return false;
        result.push_back(value);
        if (comma==text.npos) return true;
        text.remove_prefix(comma+1);
    }
    return false;
}

bool port_allowed(Address province,Address group) {
    // The original widget reaches this predicate with its country tag and the selected army.
    return province && reinterpret_cast<SourceGate>(image+0x10bf0c0)(province,group+0x3c,group,0);
}

std::string request(std::string_view payload) {
    const auto args=words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_army_amphibious_v1\",\"ready\":true,\"normal_command_queue\":true,"
               "\"plan_source\":true,\"plan_targets\":true,\"plan_delete\":true,\"plan_execution\":true}";
    const bool list=args.size()==2 && args[0]=="list";
    const bool ports=args.size()==4 && args[0]=="ports";
    const bool targets=args.size()==5 && args[0]=="targets";
    const bool post=!args.empty() && args[0]=="normalPost";
    if (!list && !ports && !targets && !(args.size()==10 && (post || args[0]=="build")))
        return error("expected list TAG, ports TAG date army, targets TAG date army order or guarded plan command");

    iron::NativeArmySnapshot own;
    std::string reason;
    Address clock{};
    std::vector<Army> armies;
    if (!iron::read_native_army_snapshot(image,args[1],own,reason) || !paused_actor(own,clock)
        || !read_armies(own,armies)) return error("requires the current paused country's registered armies");
    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << own.date_raw << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"memberships\":[";
        for (std::size_t i=0;i<own.units.size();++i) {
            if (i) out << ',';
            out << "{\"unit_handle\":";
            handle_json(out,own.units[i].handle);
            out << ",\"group_handle\":";
            handle_json(out,own.units[i].army_handle);
            out << '}';
        }
        out << "],\"armies\":[";
        for (std::size_t i=0;i<armies.size();++i) {
            if (i) out << ',';
            const auto& army=armies[i];
            out << "{\"group_handle\":";
            handle_json(out,army.entry->handle);
            out << ",\"selectable_unit_handles\":";
            handles_json(out,army.offered);
            out << ",\"plans\":[";
            for (std::size_t index=0;index<army.plans.size();++index) {
                if (index) out << ',';
                plan_json(out,army.plans[index]);
            }
            out << "]}";
        }
        if (!paused_actor(own,clock)) return error("current player or pause changed");
        return out.str()+"]}";
    }

    int date{};
    Handle army_handle{};
    if (!resolve_number(args[2],date) || date!=own.date_raw || !resolve_number(args[3],army_handle,16))
        return error("stale date or invalid army");
    const auto army=std::find_if(armies.begin(),armies.end(),[army_handle](const auto& row){return row.entry->handle==army_handle;});
    if (army==armies.end()) return error("choose one current own army");
    Address group=army->entry->pointer;
    ProvinceDirectory provinces;
    if (!provinces.load()) return error("province directory unavailable");
    const auto target_gate=reinterpret_cast<TargetGate>(image+0x10b3470);
    const auto lookup=[&](int id)->const Plan* {
        const auto plan=std::find_if(army->plans.begin(),army->plans.end(),[id](const auto& item){return item.id==id;});
        return plan==army->plans.end() ? nullptr : &*plan;
    };
    out << ",\"group_handle\":";
    handle_json(out,army_handle);
    if (ports) {
        std::vector<int> offered;
        for (int id=1;id<provinces.count;++id) {
            Address static_province{};
            unsigned char land{};
            const Address p=provinces.get(id);
            if (p && read(p+0xb8,static_province) && static_province && read(static_province+0xd2,land)
                && (land&9)==9 && port_allowed(p,group)) offered.push_back(id);
        }
        if (!paused_actor(own,clock)) return error("current player or pause changed");
        out << ",\"source_port_ids\":";
        provinces_json(out,offered);
        return out.str()+'}';
    }
    if (targets) {
        int id{};
        if (!resolve_number(args[4],id)) return error("invalid order id");
        const Plan* plan=lookup(id);
        if (!plan || plan->source<=0) return error("choose this army's invasion plan with an origin");
        std::vector<int> offered;
        if (!plan->executing) for (int target=1;target<provinces.count;++target) {
            Address static_province{};
            unsigned char land{};
            const Address p=provinces.get(target);
            if (p && read(p+0xb8,static_province) && static_province && read(static_province+0xd2,land)
                && (land&9)==9 && std::find(plan->destinations.begin(),plan->destinations.end(),target)==plan->destinations.end()
                && target_gate(plan->pointer,target)) offered.push_back(target);
        }
        if (!paused_actor(own,clock)) return error("current player or pause changed");
        out << ",\"order_id\":" << id << ",\"target_province_ids\":";
        provinces_json(out,offered);
        return out.str()+'}';
    }

    const auto verb=args[4];
    const bool create=verb=="create", source=verb=="source", add=verb=="add", remove=verb=="remove";
    const bool cancel=verb=="delete", execution=verb=="execution", enable=args[9]=="1";
    unsigned char active{};
    int order{}, before_source{}, value{};
    std::vector<int> before_targets;
    if ((!create && !source && !add && !remove && !cancel && !execution) || !resolve_number(args[5],order)
        || !resolve_number(args[6],before_source) || !resolve_number(args[7],value)
        || !province_list(args[8],before_targets)) return error("invalid amphibious plan selection");
    std::vector<Address> unit_ptrs;
    std::vector<Handle> unit_ids;
    if (create) {
        if (order || before_source || !before_targets.empty() || !port_allowed(provinces.get(value),group)
            || !find_units(args[9],own,*army,unit_ptrs,unit_ids)) return error("select eligible members and an original departure port");
    } else {
        const Plan* plan=lookup(order);
        if (!plan || plan->source!=before_source || plan->destinations!=before_targets)
            return error("invasion order or original route no longer matches");
        active=plan->executing;
        if (execution) {
            if (value || (!enable && args[9]!="0") || plan->executing==enable
                || (enable && (plan->destinations.empty() || plan->assigned.empty() || !plan->source)))
                return error("change the execution state of the exact plan; enabling requires assigned units and a complete route");
        } else {
            if (plan->executing || args[9]!="-") return error("stop this plan before editing or cancelling");
            if (source && (value==before_source || !port_allowed(provinces.get(value),group)))
                return error("select a new original departure port");
            const bool contains=std::find(plan->destinations.begin(),plan->destinations.end(),value)!=plan->destinations.end();
            if (add && (contains || !provinces.get(value) || !target_gate(plan->pointer,value)))
                return error("not a new original landing target");
            if (remove && !contains) return error("choose a currently selected landing target");
            if (cancel && value) return error("cancellation takes only the exact order");
        }
    }
    using GetQueue = Address (__fastcall*)(Address);
    using Allocate = Address (__fastcall*)(std::size_t);
    using Destroy = void* (__fastcall*)(void*,unsigned);
    using Can = bool (__fastcall*)(Address,void*);
    using Post = bool (__fastcall*)(Address,Address,unsigned char);
    if (!paused_actor(own,clock)) return error("current player or pause changed");
    const auto queue=reinterpret_cast<GetQueue>(image+0xb8e400)(clock);
    if (!queue) return error("normal command queue unavailable");
    const auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(create || source ? 0x60 : 0x38);
    if (!command) return error("cannot allocate original invasion command");
    Address vtable{}, gate{}, destroy=0xe220f0, built{};
    if (create || source) {
        struct Selection { const Address* data; int capacity,count; Address allocator; };
        const auto count=static_cast<int>(unit_ptrs.size());
        const Selection selected{unit_ptrs.data(),count,count,0};
        using Construct = Address (__fastcall*)(Address,Address,int,unsigned char,const Selection*,int,int);
        built=reinterpret_cast<Construct>(image+0x18ca970)(command,group,value,0,create ? &selected : nullptr,order,0);
        vtable=0x2a85fa0; gate=0x18df800; destroy=0x18cca50;
    } else if (add || remove) {
        using Construct = Address (__fastcall*)(Address,Address,int,int);
        built=reinterpret_cast<Construct>(image+(add ? 0x18c62b0 : 0x18cb790))(command,group,order,value);
        vtable=add ? 0x2a86120 : 0x2a86060; gate=add ? 0x18ddf70 : 0x18e0440;
    } else if (execution) {
        using Construct = Address (__fastcall*)(Address,Address,int,unsigned char,unsigned char);
        built=reinterpret_cast<Construct>(image+0x18c8c50)(command,group,order,enable,0);
        vtable=0x2a85d60; gate=0x18defb0;
    } else {
        using Construct = Address (__fastcall*)(Address,Address,int);
        built=reinterpret_cast<Construct>(image+0x18c89d0)(command,group,order);
        vtable=0x2a84c20; gate=0x18def50;
    }
    Handle constructed_group{};
    int constructed_order{}, constructed_value{}, alternate{};
    unsigned char flag{}, children{};
    std::vector<Handle> constructed_units;
    const bool exact=built==command && typed(command,vtable) && read(command+0x28,constructed_group)
        && constructed_group==army_handle && read(command+0x30,constructed_order) && constructed_order==order
        && (!(create || source) || (read(command+0x34,alternate) && !alternate && read(command+0x38,constructed_value)
            && constructed_value==value && read(command+0x58,flag) && !flag
            && list_at(command+0x40,constructed_units) && constructed_units==unit_ids))
        && (!(add || remove) || (read(command+0x34,constructed_value) && constructed_value==value))
        && (!execution || (read(command+0x34,flag) && flag==static_cast<unsigned char>(enable)
                          && read(command+0x35,children) && !children));
    const auto drop=reinterpret_cast<Destroy>(image+destroy);
    if (!exact || !paused_actor(own,clock)) {
        drop(reinterpret_cast<void*>(command),1);
        return error("stock constructor did not preserve the exact plan and selection");
    }
    const bool can=reinterpret_cast<Can>(image+gate)(command,nullptr);
    const bool submitted=post && can;
    const bool accepted=submitted && reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);
    if (!submitted) drop(reinterpret_cast<void*>(command),1);
    out << ",\"verb\":\"" << verb << "\",\"order_id\":" << order << ",\"before_source_port_id\":" << before_source
        << ",\"value\":" << value << ",\"before_executing\":" << (active!=0) << ",\"before_targets\":";
    provinces_json(out,before_targets);
    out << ",\"selected_unit_handles\":";
    handles_json(out,unit_ids);
    if (execution) out << ",\"execution_enabled\":" << enable;
    out << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"posted\":" << submitted
        << ",\"queue_accepted\":" << accepted << ",\"plan_effect\":null}";
    return out.str();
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
    if (!GetModuleFileNameW(nullptr,exe,32768)
        || iron::game_build::identify(iron::sidecar::hash_file(exe))!=&iron::game_build::v1_19_5_0) return 12;
    if (!( iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c")
        && iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d")
        && iron::sidecar::pin(image,0x2284870,"4883ec288b013d6812000076")
        && iron::sidecar::pin(image,0xc4f0e0,"488b81a0020000c3cccccccc")
        && iron::sidecar::pin(image,0xc402a0,"48895c240848896c24104889")
        && iron::sidecar::pin(image,0xc44d20,"48895c2408574883ec20488b")
        && iron::sidecar::pin(image,0xc45310,"48895c240848896c24104889")
        && iron::sidecar::pin(image,0xce5ff0,"488b81c00000004885c0740d")
        && iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ff")
        && iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac24")
        && iron::sidecar::pin(image,0x25a01dc,"40534883ec20488bd9eb0f48")
        && iron::sidecar::pin(image,0x10bf0c0,"48896c241848897424204156")
        && iron::sidecar::pin(image,0xfd7dcf,"e8ec720e0084c00f847f0d00")
        && iron::sidecar::pin(image,0x18ca970,"48895c241048896c24184889")
        && iron::sidecar::pin(image,0xfd8349,"e822268f00eb03498bc44533")
        && iron::sidecar::pin(image,0xfd867e,"e8ed228f00eb03498bc44533")
        && iron::sidecar::pin(image,0x10b3470,"48895c240848896c24184889")
        && iron::sidecar::pin(image,0x18c62b0,"48895c241048897424204889")
        && iron::sidecar::pin(image,0xfd8881,"e82ada8e004c8be04533c049")
        && iron::sidecar::pin(image,0x18cb790,"48895c241048897424204889")
        && iron::sidecar::pin(image,0xfd8948,"e8432e8f004c8be04533c049")
        && iron::sidecar::pin(image,0x18c89d0,"48895c241048894c24085748")
        && iron::sidecar::pin(image,0xfd8b3c,"e88ffe8e00eb03498bc44533")
        && iron::sidecar::pin(image,0x18c8c50,"48895c241048897424184889")
        && iron::sidecar::pin(image,0x18d64a0,"48895c241048897424185748")
    )) return 13;
    struct Witness { Address table, can, execute; };
    for (const auto row:std::initializer_list<Witness>{{0x2a85fa0,0x18df800,0x18da970},{0x2a86120,0x18ddf70,0x18d25e0},
             {0x2a86060,0x18e0440,0x18db2a0},{0x2a84c20,0x18def50,0x18d6050},{0x2a85d60,0x18defb0,0x18d64a0}})
        if (!typed(image+row.table+9*sizeof(Address),row.can) || !typed(image+row.table+10*sizeof(Address),row.execute)) return 14;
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
