#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "navy_organization_inventory.hpp"
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
using namespace iron::navy_organization_inventory;
constexpr char operation[]="native_navy_organization_v6";
Address registered_image{};

std::string request(Address image,const char* wire) {
    const auto args=words(wire);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_navy_organization_v6\",\"ready\":true,\"normal_command_queue\":true,"
               "\"fleet_reassignment\":true,\"fleet_creation\":true}";
    const bool list=args.size()==2 && args[0]=="list";
    const bool build=args.size()>=2 && args[0]=="build";
    const bool post=args.size()>=2 && args[0]=="normalPost";
    const bool create=(build || post) && args[1]=="create";
    const bool reassign=(build || post) && args[1]=="reassign";
    if (!list && !(create && args.size()==8) && !(reassign && args.size()==10))
        return error("expected list TAG or build/normalPost create/reassign TAG date roster source members [destination members] selection");
    const auto tag=args[list?1:2];
    Country owner;
    unsigned date{};
    Address clock{};
    if (!country(image,tag,owner) || !read(owner.state+0x468,date) || !paused_at(image,owner,date,clock))
        return error("requires the current paused country");
    std::vector<Fleet> fleets;
    if (const auto* problem=inventory_error(image,owner,fleets)) return error(problem);
    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation << "\",\"country\":\"" << tag
        << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"fleets\":";
        write_inventory(out,owner,fleets);
        if (!paused_at(image,owner,date,clock)) return error("current country or date changed");
        return out.str()+"}";
    }

    unsigned expected_date{};
    Handle source_id{}, target_id{};
    std::vector<Handle> roster, source_members, target_members, selected;
    if (!number(args[3],expected_date) || expected_date!=date || !handles(args[4],roster)
        || !handle(args[5],source_id) || !handles(args[6],source_members)
        || !handles(args.back(),selected) || selected.empty() || selected.size()>256
        || (reassign && (!handle(args[7],target_id) || source_id==target_id || !handles(args[8],target_members))))
        return error("invalid fleet organization selection");
    if (fleets.size()!=roster.size() || !std::equal(fleets.begin(),fleets.end(),roster.begin(),
        [](const Fleet& fleet,Handle id){return fleet.id==id;})) return error("own fleet roster changed");
    const auto source=std::find_if(fleets.begin(),fleets.end(),[&](const Fleet& fleet){return fleet.id==source_id;});
    const auto target=std::find_if(fleets.begin(),fleets.end(),[&](const Fleet& fleet){return fleet.id==target_id;});
    if (source==fleets.end() || !membership_matches(*source,source_members)
        || (create && !source->theatre)
        || (reassign && (target==fleets.end() || !membership_matches(*target,target_members))))
        return error("own source, destination or naval-theatre membership changed");
    if (reassign && target->reserve) return error("the stock command does not assign to a reserve fleet");
    std::vector<Address> pointers;
    for (const auto id:selected) {
        const auto task=std::find_if(source->tasks.begin(),source->tasks.end(),[&](const TaskForce& row){return row.id==id;});
        if (task==source->tasks.end() || task->logical_country!=owner.index)
            return error("selected task force does not belong to the actor and its exact parent fleet");
        pointers.push_back(task->pointer);
    }
    const auto count=static_cast<int>(pointers.size());
    struct NativeArray {const Address* data; int capacity, count; void* allocator;};
    const NativeArray input{pointers.data(),count,count,nullptr};

    using Queue=void* (__fastcall*)(Address);
    using Allocate=void* (__fastcall*)(std::size_t);
    using ConstructCreate=void* (__fastcall*)(void*,const NativeArray*,int);
    using ConstructReassign=void* (__fastcall*)(void*,Address,const NativeArray*);
    using Prepare=void (__fastcall*)(void*);
    using Destroy=void (__fastcall*)(void*,unsigned);
    using Can=bool (__fastcall*)(void*,void*);
    using Post=bool (__fastcall*)(void*,void*,unsigned char);
    auto* const queue=reinterpret_cast<Queue>(image+0xb8e400)(clock);
    if (!queue) return error("normal fleet organization queue unavailable");
    auto* const cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(create ? 0x90 : 0x48);
    if (!cmd) return error("normal fleet organization allocation failed");
    const auto drop=reinterpret_cast<Destroy>(image+(create?0x13e03b0:0xe52910));
    const auto built=create
        ? reinterpret_cast<ConstructCreate>(image+0x13db5b0)(cmd,&input,0)
        : reinterpret_cast<ConstructReassign>(image+0x13df190)(cmd,target->pointer,&input);
    if (create && built==cmd) reinterpret_cast<Prepare>(image+0x13f28f0)(cmd);
    const auto address=reinterpret_cast<Address>(built);
    Address ref_data{};
    Handle built_target{};
    unsigned ref_count{};
    bool verified=built==cmd && typed(image,address,create?0x2a2aec8:0x2a2b048)
        && read(address+(create?0x38:0x30),ref_data) && ref_data
        && read(address+(create?0x44:0x3c),ref_count) && ref_count==selected.size();
    if (verified && create) {
        int actor{};
        unsigned ships{}, template_id{}, flags{};
        verified=read(address+0x28,actor) && actor==owner.index
            && read(address+0x2c,built_target) && built_target==source->theatre
            && read(address+0x5c,ships) && !ships && read(address+0x68,template_id) && !template_id
            && read(address+0x6c,flags) && flags==8;
    } else if (verified) {
        verified=read(address+0x28,built_target) && built_target==target_id;
    }
    for (std::size_t i=0;verified && i<selected.size();++i) {
        Handle ref{};
        verified=read(ref_data+i*sizeof(Handle),ref) && ref==selected[i];
    }
    if (!verified || !paused_at(image,owner,date,clock)) {
        drop(cmd,1);
        return error("original fleet organization fields or context changed");
    }
    const bool can=reinterpret_cast<Can>(image+(create?0x13edc00:0x13ef720))(cmd,nullptr);
    const bool submitted=post&&can;
    const bool accepted=submitted&&reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);
    if (!submitted) drop(cmd,1);

    out << ",\"action\":\"" << args[1] << "\",\"source_fleet\":";
    write_handle(out,source_id);
    out << ",\"destination_fleet\":";
    write_handle(out,target_id);
    out << ",\"selected_tasks\":";
    write_ids(out,selected);
    out << ",\"source_may_become_empty\":" << (selected.size()==source->tasks.size())
        << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"posted\":" << submitted
        << ",\"queue_accepted\":" << accepted << ",\"organization_effect\":null}";
    return out.str();
}

const char* __cdecl callback(Address image,const char* wire) {
    static thread_local std::string out;
    out=image==registered_image ? request(image,wire) : error("image base mismatch");
    return out.c_str();
}

DWORD WINAPI initialize(void*) {
    registered_image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t executable[32768]{};
    if (!GetModuleFileNameW(nullptr,executable,32768)
        || iron::game_build::identify(iron::sidecar::hash_file(executable))!=&iron::game_build::v1_19_5_0) return 12;
    using iron::sidecar::pin;
    const auto image=registered_image;
    if (!pin(image,0x189b73c,"e84f3ab4ff488bd8eb03498bdc48895d5080")
        || !pin(image,0x18a520d,"e87e9fb3ff4c8bf8eb034d8bfc41be080000")
        || !pin(image,0x13df190,"48895c241848894c2408574883ec30498bf8")
        || !pin(image,0x13ef720,"40574883ec30488bf94883c128e82e4188ff")
        || !pin(image,0xe52910,"48895c2408574883ec208bfa488bd9488b51")
        || !pin(image,0xdb72a0,"488b81d0000000c3")
        || !pin(image,0xdbe060,"83b9c400000000750332c0c3")
        || !pin(image,0x13db5b0,"48894c2408535657415641574883ec30418b")
        || !pin(image,0x13f28f0,"83496c08c3")
        || !pin(image,0x13edc00,"40534883ec3083792800488bd97e0c837944")
        || !pin(image,0x13e03b0,"48895c24084889742410574883ec208bfa33")
        || !pin(image,0xb8e400,"488b8930050000488b0148ffa088000000cc")
        || !pin(image,0x25a01dc,"40534883ec20488bd9eb0f488bcbe89dea04")
        || !pin(image,0x22c4250,"48895c2408555657488dac2470ffffff4881")) return 13;
    return add(operation,callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if (reason==DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const HANDLE thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
