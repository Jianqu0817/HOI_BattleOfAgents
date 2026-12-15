#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "navy_organization_inventory.hpp"
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
using namespace iron::navy_organization_inventory;

constexpr char operation[]="native_navy_ship_organization_v1";
Address registered_image{};

bool location(Address image, const TaskForce& task, Address& province, unsigned& id) {
    return read(task.pointer+0x1f0,province) && typed(image,province,0x29ee358) && read(province+0xa4,id) && id;
}

bool selected_ships(const TaskForce& source, const std::vector<Handle>& selected, std::vector<Address>& result) {
    std::vector<Address> ships;
    if (!array(source.pointer+0x348,ships) || ships.size()!=source.ships.size()) return false;
    for (const auto id:selected) {
        const auto found=std::find(source.ships.begin(),source.ships.end(),id);
        if (found==source.ships.end()) return false;
        const auto pointer=ships[static_cast<std::size_t>(found-source.ships.begin())];
        Handle actual{};
        Address parent{};
        if (!read(pointer+8,actual) || actual!=id || !read(pointer+0x728,parent) || parent!=source.pointer) return false;
        result.push_back(pointer);
    }
    return true;
}

std::string request(Address image, const char* wire) {
    const auto args=words(wire);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_navy_ship_organization_v1\",\"ready\":true,"
               "\"normal_command_queue\":true,\"ship_transfer\":true,\"task_force_split\":true}";
    const bool list=args.size()==2 && args[0]=="list";
    const bool post=args.size()==10 && args[0]=="normalPost";
    const bool run=(args.size()==10 && args[0]=="build") || post;
    const bool split=run && args[1]=="split";
    const bool transfer=run && args[1]=="transfer";
    if (!list && !split && !transfer)
        return error("expected list TAG or build/normalPost split/transfer TAG date province source source_ships target target_ships selection");

    const auto tag=args[list?1:2];
    Country owner;
    Address clock{};
    unsigned date{};
    if (!country(image,tag,owner) || !read(owner.state+0x468,date) || !paused_at(image,owner,date,clock))
        return error("requires the current paused country");
    std::vector<Fleet> fleets;
    if (const auto* problem=inventory_error(image,owner,fleets)) return error(problem);
    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation
        << "\",\"country\":\"" << tag << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true";

    if (list) {
        out << ",\"fleets\":";
        write_inventory(out,owner,fleets);
        out << ",\"locations\":{";
        bool first=true;
        for (const auto& fleet:fleets) for (const auto& task:fleet.tasks) {
            Address province{};
            unsigned id{};
            if (!location(image,task,province,id)) return error("normal task-force location unavailable");
            if (!first) out << ',';
            first=false;
            write_handle(out,task.id);
            out << ':' << id;
        }
        if (!paused_at(image,owner,date,clock)) return error("current country or date changed");
        return out.str()+"}}";
    }

    unsigned expected_date{}, expected_province{};
    Handle source_id{}, target_id{};
    std::vector<Handle> expected_source, expected_target, selection;
    if (!number(args[3],expected_date) || expected_date!=date || !number(args[4],expected_province) || !expected_province
        || !handle(args[5],source_id) || !source_id || !handles(args[6],expected_source)
        || !handle(args[7],target_id) || !handles(args[8],expected_target)
        || !handles(args[9],selection) || selection.empty()
        || (split ? target_id || !expected_target.empty() : !target_id || target_id==source_id))
        return error("invalid frozen ship selection");
    const TaskForce* source=nullptr;
    const TaskForce* target=nullptr;
    for (const auto& fleet:fleets) for (const auto& task:fleet.tasks) {
        if (task.id==source_id) source=&task;
        if (task.id==target_id) target=&task;
    }
    Address province{}, target_province{};
    unsigned actual_id{}, target_province_id{};
    if (!source || source->logical_country!=owner.index || source->ships!=expected_source
        || !location(image,*source,province,actual_id) || actual_id!=expected_province
        || (split && selection.size()>=source->ships.size())
        || (transfer && (!target || target->logical_country!=owner.index || target->ships!=expected_target
            || !location(image,*target,target_province,target_province_id) || target_province!=province)))
        return error("choose owned task forces with unchanged ship rosters at the required common location");
    std::vector<Address> ship_pointers;
    if (!selected_ships(*source,selection,ship_pointers)) return error("selected ship is not an exact member of the source");

    struct NativeArray {const Address* data; int capacity,count; void* allocator;};
    const auto count=static_cast<int>(ship_pointers.size());
    const NativeArray input{ship_pointers.data(),count,count,nullptr};
    using Queue=void* (__fastcall*)(Address);
    using Allocate=void* (__fastcall*)(std::size_t);
    using Split=void* (__fastcall*)(void*,const NativeArray*,unsigned char,Address);
    using Transfer=void* (__fastcall*)(void*,const NativeArray*,Address,unsigned char,int,unsigned char);
    using Destroy=void (__fastcall*)(void*,unsigned);
    using Can=bool (__fastcall*)(void*,void*);
    using Post=bool (__fastcall*)(void*,void*,unsigned char);
    auto* const queue=reinterpret_cast<Queue>(image+0xb8e400)(clock);
    if (!queue) return error("normal ship organization queue unavailable");
    auto* const cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(0x58);
    if (!cmd) return error("normal ship organization command allocation failed");
    // These are the stock selected-ship split and co-located transfer buttons.
    const auto built=split ? reinterpret_cast<Split>(image+0x13f6fe0)(cmd,&input,0,0)
        : reinterpret_cast<Transfer>(image+0x13f6cd0)(cmd,&input,target->pointer,0,-1,0);
    const auto drop=reinterpret_cast<Destroy>(image+0x13e0660);
    const auto address=reinterpret_cast<Address>(built);
    Address ref_data{};
    Handle built_target{}, built_fleet{}, null_ref{};
    int parameter{};
    unsigned ref_count{};
    unsigned char extra{}, create{};
    bool verified=read(image+0x33eb2a0,null_ref) && built==cmd && typed(image,address,0x2a2d920) && read(address+0x28,ref_data) && ref_data
        && read(address+0x34,ref_count) && ref_count==selection.size()
        && read(address+0x40,built_target) && built_target==(split?null_ref:target_id) && read(address+0x48,built_fleet) && built_fleet==null_ref
        && read(address+0x50,parameter) && parameter==(split?0:-1) && read(address+0x54,extra) && !extra
        && read(address+0x55,create) && create==static_cast<unsigned char>(split);
    // Original constructors may order the CRefs independently of the user's selection order.
    std::unordered_set<Handle> remaining(selection.begin(),selection.end());
    for (std::size_t i=0;verified && i<selection.size();++i) {
        Handle ref{};
        verified=read(ref_data+i*sizeof(Handle),ref) && remaining.erase(ref)==1;
    }
    if (!verified || !paused_at(image,owner,date,clock)) {
        drop(cmd,1);
        return error("original ship organization command fields or context changed");
    }
    const bool can=reinterpret_cast<Can>(image+0x1400370)(cmd,nullptr);
    const bool submitted=post&&can;
    const bool accepted=submitted&&reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);
    if (!submitted) drop(cmd,1);

    out << ",\"action\":\"" << args[1] << "\",\"location_province\":" << actual_id << ",\"source_task_force\":";
    write_handle(out,source_id);
    out << ",\"destination_task_force\":";
    write_handle(out,target_id);
    out << ",\"selected_ships\":";
    write_ids(out,selection);
    out << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"posted\":" << submitted
        << ",\"queue_accepted\":" << accepted << ",\"organization_effect\":null}";
    return out.str();
}

const char* __cdecl callback(Address image, const char* wire) {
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
    if (!pin(image,0x13f6cd0,"48895c241848894c2408555657415441")
        || !pin(image,0x13f6fe0,"4c8bdc49894b08535556574154415541")
        || !pin(image,0x1c4a17d,"e84ecb7aff488bd8e90c010000e8e1a6")
        || !pin(image,0x189c85f,"e87ca7b5ff488bd8eb03488bde48895c")
        || !pin(image,0x13e0660,"48895c2408574883ec208bfa488bd948")
        || !pin(image,0x1400370,"48895c24105556574154415541564157")
        || !pin(image,0x13fca10,"48895c24205556574154415541564157")
        || !pin(image,0xdb72a0,"488b81d0000000c3")
        || !pin(image,0xdbe060,"83b9c400000000750332c0c3")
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
