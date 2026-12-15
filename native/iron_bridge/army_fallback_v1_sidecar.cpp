#include "army_special_plan_stock.hpp"

namespace {
using namespace iron::stock_army_plan;
constexpr char operation[]="native_army_fallback_v1";
constexpr unsigned land_line_type=2;

struct Segment {
    int id{};
    std::vector<int> provinces;
    std::vector<Handle> assigned;
};

struct Plan {
    int id{};
    std::vector<int> provinces;
    std::vector<Segment> segments;
    std::vector<Handle> assigned;
};

struct Army {
    const iron::NativeArmyGroup* entry{};
    std::vector<Handle> offered;
    std::vector<Plan> plans;
    bool replace_only_fallback{};
};

bool read_armies(const iron::NativeArmySnapshot& own,std::vector<Army>& armies) {
    std::unordered_map<Address,Handle> members;
    std::unordered_map<Handle,Address> divisions;
    for (const auto& unit:own.units) {
        members.emplace(unit.pointer+0xb8,unit.handle);
        divisions.emplace(unit.handle,unit.pointer);
    }
    for (const auto& group:own.armies) {
        std::unordered_map<int,Address> registered;
        if (!visit_registered_orders(group,[&](Address order,int id,unsigned) {
            return registered.emplace(id,order).second;
        })) return false;
        Army army{&group};
        std::vector<Address> primary, auxiliary;
        if (!list_at(group.pointer+0xb0,primary) || !list_at(group.pointer+0xc8,auxiliary)) return false;
        std::unordered_set<Address> line_orders;
        for (const auto root:auxiliary) {
            int id{};
            unsigned kind{};
            unsigned char special{}, is_aux{};
            if (!read(root+0x244,id) || !read(root+0x30,kind)
                || !read(root+0x298,special) || !read(root+0x299,is_aux)) return false;
            if (kind!=land_line_type || !special || !is_aux) continue;
            Plan plan{id};
            std::vector<int> segments;
            if (!list_at(root+0x70,plan.provinces) || !list_at(root+0x2a0,segments)
                || plan.provinces.empty() || segments.empty()) return false;
            line_orders.insert(root);
            for (const int segment_id:segments) {
                const auto found=registered.find(segment_id);
                if (found==registered.end()) return false;
                const Address part=found->second;
                int parent{};
                std::vector<Address> assigned;
                Segment segment{segment_id};
                if (std::find(primary.begin(),primary.end(),part)==primary.end()
                    || !read(part+0x30,kind) || kind!=land_line_type || !read(part+0x298,special) || !special
                    || !read(part+0x299,is_aux) || is_aux || !read(part+0x29c,parent) || parent!=id
                    || !line_orders.insert(part).second || !list_at(part+0x70,segment.provinces)
                    || !list_at(part+0x210,assigned) || segment.provinces.empty()) return false;
                for (Address unit:assigned) {
                    const auto member=members.find(unit);
                    if (member==members.end()) return false;
                    segment.assigned.push_back(member->second);
                }
                std::sort(segment.assigned.begin(),segment.assigned.end());
                plan.assigned.insert(plan.assigned.end(),segment.assigned.begin(),segment.assigned.end());
                plan.segments.push_back(std::move(segment));
            }
            std::sort(plan.assigned.begin(),plan.assigned.end());
            plan.assigned.erase(std::unique(plan.assigned.begin(),plan.assigned.end()),plan.assigned.end());
            army.plans.push_back(std::move(plan));
        }
        army.replace_only_fallback=line_orders.size()==primary.size()+auxiliary.size();
        std::sort(army.plans.begin(),army.plans.end(),[](const auto& lhs,const auto& rhs){return lhs.id<rhs.id;});
        for (Handle handle:group.member_handles)
            if (unit_offered(divisions.at(handle),group.pointer,false)) army.offered.push_back(handle);
        armies.push_back(std::move(army));
    }
    return true;
}

void ids_json(std::ostream& out,const std::vector<int>& ids) {
    out << '[';
    for (std::size_t i=0;i<ids.size();++i) {
        if (i) out << ',';
        out << ids[i];
    }
    out << ']';
}

bool ids_from(std::string_view text,std::vector<int>& ids) {
    if (text=="-") return true;
    while (!text.empty()) {
        const auto comma=text.find(',');
        int id{};
        if (!resolve_number(text.substr(0,comma),id) || id<=0
            || std::find(ids.begin(),ids.end(),id)!=ids.end()) return false;
        ids.push_back(id);
        if (comma==text.npos) return true;
        text.remove_prefix(comma+1);
    }
    return false;
}

Address own_land(const ProvinceDirectory& map,int id,int country) {
    const auto province=map.get(id);
    Address geometry{};
    int controller{};
    unsigned char flags{};
    if (!province || !read(province+0xb8,geometry) || !geometry || !read(geometry+0xd2,flags)
        || !(flags&1) || !read(province+0x188,controller) || controller!=country) return 0;
    return geometry;
}

bool land_neighbors(const ProvinceDirectory& map,int id,int country,std::vector<int>& result) {
    const Address geometry=own_land(map,id,country);
    int capacity{}, count{};
    Address entries{};
    if (!geometry || !read(geometry+0x70,entries) || !read(geometry+0x78,capacity)
        || !read(geometry+0x7c,count) || count<0 || count>64 || capacity<count || (count && !entries)) return false;
    for (int i=0;i<count;++i) {
        int neighbor{};
        if (!read(entries+static_cast<Address>(i)*0x30+8,neighbor)) return false;
        if (own_land(map,neighbor,country)) result.push_back(neighbor);
    }
    std::sort(result.begin(),result.end());
    result.erase(std::unique(result.begin(),result.end()),result.end());
    return true;
}

std::string request(std::string_view text) {
    const auto args=words(text);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_army_fallback_v1\",\"ready\":true,\"normal_command_queue\":true,"
               "\"create\":true,\"delete\":true,\"replace_group_lines\":true}";
    const bool list=args.size()==2 && args[0]=="list";
    const bool neighbors=args.size()==4 && args[0]=="neighbors";
    const bool post=!args.empty() && args[0]=="normalPost";
    if (!list && !neighbors && !(args.size()==8 && (post || args[0]=="build")))
        return error("expected list TAG, neighbors TAG date province or a guarded fallback action");

    iron::NativeArmySnapshot own;
    Address clock{};
    std::string reason;
    if (!iron::read_native_army_snapshot(image,args[1],own,reason) || !paused_actor(own,clock))
        return error("requires the current paused country");
    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << own.date_raw << ",\"paused\":true,\"played\":true";

    int date{};
    if (!list && (!resolve_number(args[2],date) || date!=own.date_raw))
        return error("stale date");
    if (neighbors) {
        ProvinceDirectory map;
        int id{};
        std::vector<int> found;
        if (!resolve_number(args[3],id) || !map.load() || !land_neighbors(map,id,own.country,found)
            || !paused_actor(own,clock)) return error("choose a province on your current controlled land");
        out << ",\"province_id\":" << id << ",\"neighbor_province_ids\":";
        ids_json(out,found);
        return out.str()+'}';
    }

    std::vector<Army> armies;
    if (!read_armies(own,armies)) return error("fallback line registration unavailable");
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
            out << ",\"replace_only_fallback\":" << army.replace_only_fallback << ",\"plans\":[";
            for (std::size_t j=0;j<army.plans.size();++j) {
                if (j) out << ',';
                const auto& plan=army.plans[j];
                out << "{\"order_id\":" << plan.id << ",\"executing\":false,\"province_ids\":";
                ids_json(out,plan.provinces);
                out << ",\"assigned_unit_handles\":";
                handles_json(out,plan.assigned);
                out << ",\"segments\":[";
                for (std::size_t k=0;k<plan.segments.size();++k) {
                    if (k) out << ',';
                    const auto& segment=plan.segments[k];
                    out << "{\"order_id\":" << segment.id << ",\"province_ids\":";
                    ids_json(out,segment.provinces);
                    out << ",\"assigned_unit_handles\":";
                    handles_json(out,segment.assigned);
                    out << '}';
                }
                out << "]}";
            }
            out << "]}";
        }
        if (!paused_actor(own,clock)) return error("current player or pause changed");
        return out.str()+"]}";
    }

    Handle group_handle{};
    if (!resolve_number(args[3],group_handle,16)) return error("invalid army handle");
    auto army=std::find_if(armies.begin(),armies.end(),[&](const auto& row){return row.entry->handle==group_handle;});
    if (army==armies.end()) return error("choose one current own army");
    const Address group=army->entry->pointer;
    const auto verb=args[4];
    const bool create=verb=="create", replace=verb=="replace", cancel=verb=="delete";
    std::vector<int> old_roots, provinces;
    if ((!create && !replace && !cancel) || !ids_from(args[5],old_roots) || !ids_from(args[6],provinces))
        return error("invalid fallback line selection");
    if (cancel) {
        if (old_roots.size()!=1 || !provinces.empty() || args[7]!="-"
            || std::none_of(army->plans.begin(),army->plans.end(),[&](const auto& plan){return plan.id==old_roots.front();}))
            return error("choose the existing auxiliary root of this army's fallback line");
    } else if (replace) {
        std::vector<int> current;
        for (const auto& plan:army->plans) current.push_back(plan.id);
        if (current.empty() || current!=old_roots || !army->replace_only_fallback)
            return error("stock replace requires all current fallback roots and no unrelated order in the replaced slots");
        for (const auto& plan:army->plans)
            army->offered.insert(army->offered.end(),plan.assigned.begin(),plan.assigned.end());
        std::sort(army->offered.begin(),army->offered.end());
        army->offered.erase(std::unique(army->offered.begin(),army->offered.end()),army->offered.end());
    } else if (!old_roots.empty()) return error("new line cannot remove any old order");

    std::vector<Address> unit_ptrs;
    std::vector<Handle> units;
    if (!cancel) {
        ProvinceDirectory map;
        if (provinces.empty() || !map.load()) return error("draw a fallback line on controlled land");
        for (std::size_t i=0;i<provinces.size();++i) {
            std::vector<int> adjacent;
            if (!land_neighbors(map,provinces[i],own.country,adjacent)
                || (i && !std::binary_search(adjacent.begin(),adjacent.end(),provinces[i-1])))
                return error("draw contiguous provinces on your currently controlled land");
        }
        if (args[7]!="-" && !find_units(args[7],own,*army,unit_ptrs,units))
            return error("choose eligible members of this army");
    }

    using GetQueue = Address (__fastcall*)(Address);
    using Allocate = Address (__fastcall*)(std::size_t);
    using Destroy = void* (__fastcall*)(void*,unsigned);
    using Can = bool (__fastcall*)(Address,void*);
    using Post = bool (__fastcall*)(Address,Address,unsigned char);
    if (!paused_actor(own,clock)) return error("current player or pause changed");
    const auto queue=reinterpret_cast<GetQueue>(image+0xb8e400)(clock);
    if (!queue) return error("normal command queue unavailable");
    const auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(cancel ? 0x38 : 0x60);
    if (!command) return error("cannot allocate stock fallback command");
    Address built{};
    const Address table=cancel ? 0x2a84c20 : (replace ? 0x2a855e0 : 0x2a85520);
    if (cancel) {
        using Construct = Address (__fastcall*)(Address,Address,int);
        built=reinterpret_cast<Construct>(image+0x18c89d0)(command,group,old_roots.front());
    } else {
        struct Array { const void* data; int capacity,count; Address allocator; };
        const auto points_count=static_cast<int>(provinces.size()), unit_count=static_cast<int>(unit_ptrs.size());
        const Array points{provinces.data(),points_count,points_count,0}, selection{unit_ptrs.data(),unit_count,unit_count,0};
        using Construct = Address (__fastcall*)(Address,Address,const Array*,const Array*);
        built=reinterpret_cast<Construct>(image+(replace ? 0x18ca360 : 0x18c9630))(command,group,&points,&selection);
    }
    const auto drop=reinterpret_cast<Destroy>(image+(cancel ? 0xe220f0 : 0x18cc870));
    Handle built_group{};
    int built_order{};
    std::vector<int> built_provinces;
    std::vector<Handle> built_units;
    if (built!=command || !typed(command,table) || !read(command+0x28,built_group) || built_group!=group_handle
        || (cancel && (!read(command+0x30,built_order) || built_order!=old_roots.front()))
        || (!cancel && (!list_at(command+0x30,built_units) || built_units!=units
            || !list_at(command+0x48,built_provinces) || built_provinces!=provinces))
        || !paused_actor(own,clock)) {
        drop(reinterpret_cast<void*>(command),1);
        return error("stock constructor did not preserve the exact order, geometry or units");
    }
    const bool can=reinterpret_cast<Can>(image+(cancel ? 0x18def50 : 0x18df520))(command,nullptr);
    const bool submitted=post && can;
    const bool accepted=submitted && reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);
    if (!submitted) drop(reinterpret_cast<void*>(command),1);
    out << ",\"group_handle\":";
    handle_json(out,group_handle);
    out << ",\"verb\":\"" << verb << "\",\"old_root_ids\":";
    ids_json(out,old_roots);
    out << ",\"province_ids\":";
    ids_json(out,provinces);
    out << ",\"selected_unit_handles\":";
    handles_json(out,units);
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
    if (!(true
        && iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c")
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
        && iron::sidecar::pin(image,0xfd044a,"e8e1918f00eb03498bc74533")
        && iron::sidecar::pin(image,0x18c9630,"48895c24204c894424184889")
        && iron::sidecar::pin(image,0x18ca360,"48895c24204c894424184889")
        && iron::sidecar::pin(image,0x18c89d0,"48895c241048894c24085748")
        && iron::sidecar::pin(image,0x18d1150,"4c8944241848895424104889")
        && iron::sidecar::pin(image,0x10cdbf0,"48895c2410574883ec30803d")
        && iron::sidecar::pin(image,0x18da420,"48895c2408574883ec20488b")
    )) return 13;
    struct Witness { Address table, can, execute; };
    for (const auto row:std::initializer_list<Witness>{{0x2a85520,0x18df520,0x18d9030},{0x2a855e0,0x18df520,0x18da420},{0x2a84c20,0x18def50,0x18d6050}})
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
