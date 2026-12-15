#include "army_special_plan_stock.hpp"

namespace {
constexpr char operation[] = "native_army_paradrop_v1";
constexpr unsigned paradrop_type = 4;
using namespace iron::stock_army_plan;

struct Plan {
    Address pointer{};
    int id{}, source{}, target{};
    bool executing{};
    std::vector<Handle> assigned;
};
struct Army {
    const iron::NativeArmyGroup* entry{};
    std::vector<Handle> offered;
    std::vector<Plan> plans;
};

bool read_plans(const iron::NativeArmyGroup& group,
                const std::unordered_map<Address,Handle>& own_units,std::vector<Plan>& plans) {
    const bool valid=visit_registered_orders(group,[&](Address order,int id,unsigned kind) {
        if (kind==paradrop_type) {
            Plan plan{order,id};
            unsigned char active{};
            std::vector<int> targets;
            std::vector<Address> members;
            if (!read(order+0xb8,plan.source) || plan.source<0 || !read(order+0x248,active) || active>1
                || !list_at(order+0x70,targets) || targets.size()>1 || !list_at(order+0x210,members)) return false;
            plan.executing=active!=0;
            plan.target=targets.empty() ? 0 : targets.front();
            for (Address member:members) {
                const auto it=own_units.find(member);
                if (it==own_units.end()) return false;
                plan.assigned.push_back(it->second);
            }
            std::sort(plan.assigned.begin(),plan.assigned.end());
            plans.push_back(std::move(plan));
        }
        return true;
    });
    if (!valid) return false;
    std::sort(plans.begin(),plans.end(),[](const auto& a,const auto& b){return a.id<b.id;});
    return true;
}

bool read_armies(const iron::NativeArmySnapshot& state,std::vector<Army>& armies) {
    std::unordered_map<Address,Handle> own_members;
    std::unordered_map<Handle,Address> unit_pointers;
    for (const auto& unit:state.units) {
        own_members.emplace(unit.pointer+0xb8,unit.handle);
        unit_pointers.emplace(unit.handle,unit.pointer);
    }
    for (const auto& group:state.armies) {
        Army army{&group};
        if (!read_plans(group,own_members,army.plans)) return false;
        for (Handle handle:group.member_handles) {
            if (unit_offered(unit_pointers.at(handle),group.pointer,true)) army.offered.push_back(handle);
        }
        armies.push_back(std::move(army));
    }
    return true;
}

void plan_json(std::ostream& out,const Plan& plan) {
    out << "{\"order_id\":" << plan.id << ",\"source_province_id\":" << plan.source
        << ",\"target_province_id\":" << plan.target << ",\"executing\":" << plan.executing
        << ",\"assigned_unit_handles\":";
    handles_json(out,plan.assigned);
    out << '}';
}

std::string request(std::string_view payload) {
    const auto args = words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_army_paradrop_v1\",\"ready\":true,"
               "\"normal_command_queue\":true,\"plan_source\":true,\"plan_target\":true,\"plan_delete\":true,\"plan_execution\":true}";
    const bool list = args.size()==2 && args[0]=="list";
    const bool sources = args.size()==4 && args[0]=="sources";
    const bool post = !args.empty() && args[0]=="normalPost";
    if (!list && !sources && !(args.size()==10 && (post || args[0]=="build")))
        return error("expected list TAG, sources TAG date group, or build/normalPost TAG date group verb order source old_target target units");

    iron::NativeArmySnapshot own;
    std::string problem;
    Address clock{};
    std::vector<Army> armies;
    if (!iron::read_native_army_snapshot(image,args[1],own,problem) || !paused_actor(own,clock)
        || !read_armies(own,armies)) return error("requires the current paused country's registered army plans");

    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation
        << "\",\"country\":\"" << args[1] << "\",\"date_raw\":" << own.date_raw
        << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"memberships\":[";
        for (std::size_t index=0;index<own.units.size();++index) {
            if (index) out << ',';
            const auto& unit=own.units[index];
            out << "{\"unit_handle\":";
            handle_json(out,unit.handle);
            out << ",\"group_handle\":";
            handle_json(out,unit.army_handle);
            out << '}';
        }
        out << "],\"armies\":[";
        for (std::size_t index=0;index<armies.size();++index) {
            if (index) out << ',';
            const auto& army=armies[index];
            out << "{\"group_handle\":";
            handle_json(out,army.entry->handle);
            out << ",\"selectable_unit_handles\":";
            handles_json(out,army.offered);
            out << ",\"plans\":[";
            for (std::size_t p=0;p<army.plans.size();++p) {
                if (p) out << ',';
                plan_json(out,army.plans[p]);
            }
            out << "]}";
        }
        if (!paused_actor(own,clock)) return error("played country or pause changed");
        out << "]}";
        return out.str();
    }

    int date{};
    Handle group_id{};
    if (!resolve_number(args[2],date) || date!=own.date_raw || !resolve_number(args[3],group_id,16))
        return error("stale date or invalid group handle");
    const auto army=std::find_if(armies.begin(),armies.end(),[group_id](const auto& row){return row.entry->handle==group_id;});
    if (army==armies.end()) return error("not a current owned army");
    ProvinceDirectory provinces;
    if (!provinces.load()) return error("province directory unavailable");
    const auto source_gate=reinterpret_cast<ValidProvince>(image+0x10bf2a0);
    const auto target_gate=reinterpret_cast<ValidProvince>(image+0x10be700);
    if (sources) {
        out << ",\"source_province_ids\":[";
        bool first=true;
        if (!army->offered.empty()) {
            for (int id=1;id<provinces.count;++id) {
                const auto province=provinces.get(id);
                if (!province || !source_gate(province,army->entry->pointer)) continue;
                if (!first) out << ',';
                out << id;
                first=false;
            }
        }
        out << "]}";
        return out.str();
    }

    const bool create=args[4]=="create", target_change=args[4]=="target", cancel=args[4]=="delete";
    const bool execution=args[4]=="execution";
    const bool enable=args[9]=="1";
    int order{}, source{}, old_target{}, target{};
    if ((!create && !target_change && !cancel && !execution) || !resolve_number(args[5],order)
        || !resolve_number(args[6],source) || source<=0 || !resolve_number(args[7],old_target) || old_target<0
        || !resolve_number(args[8],target) || target<0) return error("invalid paradrop plan selection");

    std::vector<Address> units;
    std::vector<Handle> handles;
    if (create) {
        const Address province=provinces.get(source);
        if (order || old_target || target || !province || !source_gate(province,army->entry->pointer)
            || !find_units(args[9],own,*army,units,handles)) return error("choose a legal source and eligible current army members");
    } else {
        const auto plan=std::find_if(army->plans.begin(),army->plans.end(),[order](const auto& row){return row.id==order;});
        if (plan==army->plans.end() || plan->source!=source || plan->target!=old_target)
            return error("choose the exact current paradrop plan");
        if (execution) {
            if ((!enable && args[9]!="0") || target!=old_target || plan->executing==enable
                || (enable && (!plan->target || plan->assigned.empty())))
                return error("set a different execution state on the exact plan; enabling requires a target and assigned divisions");
        } else {
            if (plan->executing || args[9]!="-") return error("stop this plan before editing or deleting it");
            if (cancel ? target!=0 : target==old_target) return error("invalid or unchanged paradrop target");
        }
        if (target_change && target) {
            const Address province=provinces.get(target);
            if (!province || !target_gate(plan->pointer,province)) return error("stock paradrop target is not eligible");
        }
    }

    using GetQueue = Address (__fastcall*)(Address);
    using Allocate = Address (__fastcall*)(std::size_t);
    using Destroy = void* (__fastcall*)(void*,unsigned);
    using Can = bool (__fastcall*)(Address,void*);
    using Post = bool (__fastcall*)(Address,Address,unsigned char);

    if (!paused_actor(own,clock)) return error("played country or pause changed");
    const auto queue=reinterpret_cast<GetQueue>(image+0xb8e400)(clock);
    if (!queue) return error("normal queue unavailable");
    const auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(create ? 0x50 : 0x38);
    if (!command) return error("cannot allocate normal paradrop command");
    Address vtable{}, gate{}, destroy{}, built{};
    if (create) {
        struct Selection { const Address* data; int capacity, count; Address allocator; };
        const auto count=static_cast<int>(units.size());
        const Selection selected{units.data(),count,count,0};
        using Construct = Address (__fastcall*)(Address,Address,int,int,const Selection*);
        built=reinterpret_cast<Construct>(image+0x18cab60)(command,army->entry->pointer,source,0,&selected);
        vtable=0x2a86420;
        gate=0x18dfa50;
        destroy=0x18cc9e0;
    } else if (target_change) {
        using Construct = Address (__fastcall*)(Address,Address,int,int);
        built=reinterpret_cast<Construct>(image+0x18cad40)(command,army->entry->pointer,order,target);
        vtable=0x2a864e0;
        gate=0x18dfce0;
        destroy=0xe220f0;
    } else if (execution) {
        using Construct = Address (__fastcall*)(Address,Address,int,unsigned char,unsigned char);
        built=reinterpret_cast<Construct>(image+0x18c8c50)(command,army->entry->pointer,order,enable,0);
        vtable=0x2a85d60;
        gate=0x18defb0;
        destroy=0xe220f0;
    } else {
        using Construct = Address (__fastcall*)(Address,Address,int);
        built=reinterpret_cast<Construct>(image+0x18c89d0)(command,army->entry->pointer,order);
        vtable=0x2a84c20;
        gate=0x18def50;
        destroy=0xe220f0;
    }
    Handle actual_group{};
    int actual_order{}, actual_province{};
    unsigned char execution_flag{}, child_groups{};
    std::vector<Handle> actual_units;
    const bool exact=built==command && typed(command,vtable) && read(command+0x28,actual_group) && actual_group==group_id
        && read(command+0x30,actual_order) && actual_order==order
        && (cancel || execution || (read(command+0x34,actual_province) && actual_province==(create?source:target)))
        && (!execution || (read(command+0x34,execution_flag) && execution_flag==static_cast<unsigned char>(enable)
                           && read(command+0x35,child_groups) && !child_groups))
        && (!create || (list_at(command+0x38,actual_units) && actual_units==handles));
    const auto drop=reinterpret_cast<Destroy>(image+destroy);
    if (!exact || !paused_actor(own,clock)) {
        drop(reinterpret_cast<void*>(command),1);
        return error("stock constructor did not match frozen selection");
    }
    const bool can=reinterpret_cast<Can>(image+gate)(command,nullptr);
    const bool submitted=post && can;
    const bool accepted=submitted && reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);
    if (!submitted) drop(reinterpret_cast<void*>(command),1);
    out << ",\"verb\":\"" << args[4] << "\",\"group_handle\":";
    handle_json(out,group_id);
    out << ",\"order_id\":" << order << ",\"source_province_id\":" << source
        << ",\"before_target_province_id\":" << old_target << ",\"target_province_id\":" << target
        << ",\"unit_handles\":";
    handles_json(out,handles);
    if (execution) out << ",\"execution_enabled\":" << enable;
    out << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"posted\":" << submitted
        << ",\"queue_accepted\":" << accepted << ",\"plan_effect\":null}";
    return out.str();
}

const char* __cdecl callback(Address base,const char* payload) {
    static thread_local std::string response;
    response=base==image ? request(payload) : error("image mismatch");
    return response.c_str();
}

DWORD WINAPI initialize(void*) {
    image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t executable[32768]{};
    if (!GetModuleFileNameW(nullptr,executable,32768)) return 12;
    const auto build=iron::game_build::identify(iron::sidecar::hash_file(executable));
    if (build!=&iron::game_build::v1_19_5_0) return 12;
    if (!( iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430")
        && iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d707f")
        && iron::sidecar::pin(image,0x2284870,"4883ec288b013d68120000762448")
        && iron::sidecar::pin(image,0xc4f0e0,"488b81a0020000c3cccccccccccc")
        && iron::sidecar::pin(image,0xc402a0,"48895c240848896c241048897424")
        && iron::sidecar::pin(image,0x25a01dc,"40534883ec20488bd9eb0f488bcb")
        && iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ffa088")
        && iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ff")
        && iron::sidecar::pin(image,0x18cab60,"48895c241048896c242048894c24")
        && iron::sidecar::pin(image,0xfda9ad,"e8ae018f00eb03498bc74533c048")
        && iron::sidecar::pin(image,0x18cad40,"48895c2410488974242048894c24")
        && iron::sidecar::pin(image,0xfdabe3,"e858018f004c8bf84533c0498bd7")
        && iron::sidecar::pin(image,0x18c89d0,"48895c241048894c2408574883ec")
        && iron::sidecar::pin(image,0x18d62ee,"488bd3488bcee8d7b1ffff39bea4")
        && iron::sidecar::pin(image,0x18d2144,"8d42fd83f801762383fa050f8554")
        && iron::sidecar::pin(image,0x10bf2a0,"48895c24084889742410574883ec")
        && iron::sidecar::pin(image,0x10be700,"405355574883ec30488b82b80000")
        && iron::sidecar::pin(image,0xc44d20,"48895c2408574883ec20488bf948")
        && iron::sidecar::pin(image,0xc45310,"48895c240848896c241048897424")
        && iron::sidecar::pin(image,0xce5ff0,"488b81c00000004885c0740d4883")
        && iron::sidecar::pin(image,0x18c8c50,"48895c2410488974241848894c")
        && iron::sidecar::pin(image,0xfd3baa,"e8a1508f00eb03498bc64533c0")
        && iron::sidecar::pin(image,0x154b2ed,"e85ed9370090498bd6488bc8e8")
        && iron::sidecar::pin(image,0x10cd534,"88914802000041bde820000045")
    )) return 13;
    if (!typed(image+0x2a86420+9*sizeof(Address),0x18dfa50)
        || !typed(image+0x2a86420+10*sizeof(Address),0x18dac20)
        || !typed(image+0x2a864e0+9*sizeof(Address),0x18dfce0)
        || !typed(image+0x2a864e0+10*sizeof(Address),0x18daf00)
        || !typed(image+0x2a84c20+9*sizeof(Address),0x18def50)
        || !typed(image+0x2a84c20+10*sizeof(Address),0x18d6050)
        || !typed(image+0x2a85d60+9*sizeof(Address),0x18defb0)
        || !typed(image+0x2a85d60+10*sizeof(Address),0x18d64a0)) return 14;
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
