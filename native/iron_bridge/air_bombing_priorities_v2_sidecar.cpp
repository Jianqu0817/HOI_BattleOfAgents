#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "air_v6_inventory.hpp"
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

#include <algorithm>

namespace {
using namespace iron::air_v6_inventory;

constexpr char operation[] = "native_air_bombing_priorities_v2";
std::uintptr_t registered_image{};

bool paused_at(std::uintptr_t image, const Country& owner, unsigned date, std::uintptr_t& clock) {
    unsigned current{};
    int player{};
    unsigned char paused{};
    return date && read(owner.state+0x468,current) && current==date
        && read(owner.state+0x520,player) && player==owner.index
        && read(image+0x33ddb10,clock) && typed(image,clock,0x29e58d8)
        && read(clock+0x6c1,paused) && paused==1;
}

struct Building {
    std::uintptr_t pointer{};
    unsigned id{};
    int category{};
    std::string key;
};

bool building_key(std::uintptr_t address, std::string& key) {
    std::uint64_t length{}, capacity{};
    if (!read(address+0x10,length) || !read(address+0x18,capacity)
        || !length || length>128 || capacity<length) return false;
    if (capacity>15 && !read(address,address)) return false;
    key.resize(length);
    for (std::size_t i=0;i<key.size();++i) {
        char c{};
        if (!read(address+i,c) || !((c>='a'&&c<='z') || (c>='A'&&c<='Z')
            || (c>='0'&&c<='9') || c=='_')) return false;
        key[i]=c;
    }
    return true;
}

bool catalogue(std::uintptr_t image, std::vector<Building>& offered) {
    std::uintptr_t database{};
    int count{};
    if (!read(image+0x33dd268,database) || !typed(image,database,0x28618b8)
        || !read(database+0x4c,count) || count<1 || count>4096) return false;
    using Lookup = std::uintptr_t (__fastcall*)(std::uintptr_t,int);
    using Available = bool (__fastcall*)(std::uintptr_t);
    const auto lookup=reinterpret_cast<Lookup>(image+0x6cad60);
    const auto available=reinterpret_cast<Available>(image+0x1555860);
    for (int index=1;index<count;++index) {
        Building building;
        building.pointer=lookup(database,index);
        std::int64_t cost{};
        if (!typed(image,building.pointer,0x2861988) || !read(building.pointer+0x348,cost)) return false;
        if (cost<=0) continue;
        if (!read(building.pointer+0x2e4,building.category)) return false;
        // The original panel evaluates the allowed script only for new icon groups.
        const auto same_icon=[&](const Building& b){ return b.category==building.category; };
        if (std::none_of(offered.begin(),offered.end(),same_icon) && !available(building.pointer)) continue;
        if (!read(building.pointer+8,building.id) || !building_key(building.pointer+0x270,building.key)
            || std::any_of(offered.begin(),offered.end(),[&](const Building& b){
                return b.id==building.id || b.key==building.key;
            })) return false;
        offered.push_back(std::move(building));
    }
    return true;
}

struct PriorityWing {
    Wing wing;
    std::vector<unsigned> priorities;
    unsigned mission{};
    bool capable{};
};

bool inventory(std::uintptr_t image, const Country& owner, std::vector<PriorityWing>& result) {
    using Capable = bool (__fastcall*)(std::uintptr_t);
    using Priorities = std::uintptr_t (__fastcall*)(std::uintptr_t);
    const auto capable=reinterpret_cast<Capable>(image+0xfe12c0);
    const auto priorities=reinterpret_cast<Priorities>(image+0x1003220);
    std::vector<Wing> aircraft;
    if (!wings(image,owner,aircraft)) return false;
    for (const auto& wing:aircraft) {
        const auto mission=wing.pointer+0x90;
        PriorityWing row;
        row.wing=wing;
        row.capable=capable(wing.pointer);
        std::vector<std::uintptr_t> entries;
        if (!typed(image,mission,0x29f9040) || !read(mission+0x10,row.mission)
            || !array(priorities(mission),entries)) return false;
        for (auto pointer:entries) {
            unsigned id{};
            if (!typed(image,pointer,0x2861988) || !read(pointer+8,id)
                || std::find(row.priorities.begin(),row.priorities.end(),id)!=row.priorities.end()) return false;
            row.priorities.push_back(id);
        }
        result.push_back(std::move(row));
    }
    return true;
}

void ids(std::ostream& out, const std::vector<unsigned>& values) {
    out << '[';
    for (std::size_t i=0;i<values.size();++i) {
        if (i) out << ',';
        out << values[i];
    }
    out << ']';
}

void wing_json(std::ostream& out, const PriorityWing& row) {
    out << "{\"wing_handle\":\"0x" << std::hex << row.wing.handle << "\",\"base_handle\":\"0x" << row.wing.base
        << "\",\"destination_handle\":\"0x" << row.wing.destination << std::dec << "\",\"aircraft_count\":"
        << row.wing.count << ",\"mission_mask\":" << row.mission << ",\"capable\":" << row.capable
        << ",\"priority_ids\":";
    ids(out,row.priorities);
    out << '}';
}

bool expected_ids(std::string_view wire, std::vector<unsigned>& result) {
    if (wire=="-") return true;
    while (!wire.empty()) {
        const auto delimiter=wire.find(',');
        unsigned id{};
        if (!number(wire.substr(0,delimiter),id) || result.size()>=256) return false;
        result.push_back(id);
        if (delimiter==wire.npos) return true;
        wire.remove_prefix(delimiter+1);
    }
    return false;
}

std::string request(std::uintptr_t image, const char* wire) {
    const auto args=words(wire);
    if (args.size()==1 && args[0]=="status") {
        const bool entitled=reinterpret_cast<bool (__fastcall*)(unsigned)>(image+0x1b7950)(0x0e);
        std::ostringstream out;
        out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation
            << "\",\"ready\":true,\"normal_command_queue\":true,\"strategic_bombing_priorities\":" << entitled << '}';
        return out.str();
    }
    const bool list=args.size()==2 && args[0]=="list";
    const bool build=args.size()==7 && args[0]=="build";
    const bool post=args.size()==7 && args[0]=="normalPost";
    if (!list && !build && !post) return error("expected list TAG or build/normalPost TAG date wing category expected_ids enabled");
    Country owner;
    unsigned date{};
    std::uintptr_t clock{};
    if (!country(image,args[1],owner) || !read(owner.state+0x468,date) || !paused_at(image,owner,date,clock))
        return error("requires the current paused country");
    if (!reinterpret_cast<bool (__fastcall*)(unsigned)>(image+0x1b7950)(0x0e))
        return error("original strategic bombing priority feature is unavailable in this session");

    std::vector<Building> buildings;
    std::vector<PriorityWing> state;
    if (!catalogue(image,buildings) || !inventory(image,owner,state))
        return error("original bombing priority catalogue or wing inventory unavailable");
    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"buildings\":[";
        for (std::size_t i=0;i<buildings.size();++i) {
            if (i) out << ',';
            const auto& b=buildings[i];
            out << "{\"id\":" << b.id << ",\"building\":\"" << b.key << "\",\"display_category_raw\":" << b.category << '}';
        }
        out << "],\"wings\":[";
        for (std::size_t i=0;i<state.size();++i) {
            if (i) out << ',';
            wing_json(out,state[i]);
        }
        if (!paused_at(image,owner,date,clock)) return error("current country or date changed");
        return out.str()+"]}";
    }

    std::uint64_t wing_handle{};
    unsigned expected_date{}, category_id{}, enabled{};
    std::vector<unsigned> prior;
    if (!number(args[2],expected_date) || expected_date!=date || !handle(args[3],wing_handle)
        || !number(args[4],category_id) || category_id>0x7fffffff || !expected_ids(args[5],prior)
        || !number(args[6],enabled) || enabled>1) return error("invalid bombing priority selection");
    const auto selected=std::find_if(state.begin(),state.end(),[&](const PriorityWing& w){return w.wing.handle==wing_handle;});
    if (selected==state.end() || !selected->capable || selected->priorities!=prior)
        return error("select an eligible own wing with its current priorities");
    std::vector<const Building*> changes;
    std::vector<unsigned> target=prior;
    for (const auto& building:buildings) {
        if (building.category!=static_cast<int>(category_id)) continue;
        const auto current=std::find(target.begin(),target.end(),building.id);
        if ((current!=target.end())==(enabled!=0)) continue;
        changes.push_back(&building);
        if (enabled) target.push_back(building.id);
        else target.erase(current);
    }
    if (changes.empty()) return error("select an available category in a different state");


    using Queue = void* (__fastcall*)(std::uintptr_t);
    using Allocate = void* (__fastcall*)(std::size_t);
    using Construct = void* (__fastcall*)(void*,std::uintptr_t,std::uintptr_t);
    using Destroy = void (__fastcall*)(void*,unsigned);
    using Can = bool (__fastcall*)(void*);
    using Post = bool (__fastcall*)(void*,void*,unsigned char);
    std::uintptr_t clock_table{}, queue_method{};
    if (!read(clock,clock_table) || !read(clock_table+0x88,queue_method)
        || queue_method<image || queue_method>=image+0x2700000) return error("normal bombing command queue unavailable");
    auto* const queue=reinterpret_cast<Queue>(queue_method)(clock);
    if (!queue) return error("normal bombing command queue unavailable");
    const auto drop=reinterpret_cast<Destroy>(image+0xe220f0);
    const auto allocate=reinterpret_cast<Allocate>(image+0x25a01dc);
    const auto construct=reinterpret_cast<Construct>(image+0x19cce00);
    const auto can_execute=reinterpret_cast<Can>(image+0x19d4da0);
    std::vector<void*> commands;
    bool can=true;
    // One original command per definition, exactly as the stock category button does.
    // Construct and validate every command before giving the queue any of them.
    for (const auto* building:changes) {
        auto* const cmd=allocate(0x38);
        if (!cmd) {
            for (auto* constructed:commands) drop(constructed,1);
            return error("bombing priority allocation failed");
        }
        commands.push_back(cmd);
        const auto built=construct(cmd,selected->wing.pointer,building->pointer);
        const auto command=reinterpret_cast<std::uintptr_t>(built);
        std::uintptr_t built_building{};
        std::uint64_t built_wing{};
        if (built!=cmd || !typed(image,command,0x2a978a8) || !read(command+0x28,built_wing) || built_wing!=wing_handle
            || !read(command+0x30,built_building) || built_building!=building->pointer) {
            for (auto* constructed:commands) drop(constructed,1);
            return error("original bombing priority command fields changed");
        }
        if (!can_execute(cmd)) can=false;
    }
    if (!paused_at(image,owner,date,clock)) {
        for (auto* constructed:commands) drop(constructed,1);
        return error("original bombing priority context changed");
    }
    std::size_t posted=0, accepted=0;
    if (post && can) {
        const auto submit=reinterpret_cast<Post>(image+0x22c4250);
        for (auto* command:commands) {
            ++posted;  // Queue owns commands once handed off, even when it declines them.
            if (!submit(queue,command,0)) break;
            ++accepted;
        }
    }
    for (std::size_t i=posted;i<commands.size();++i) drop(commands[i],1);
    out << ",\"before\":";
    wing_json(out,*selected);
    out << ",\"category_id\":" << category_id << ",\"enabled\":" << (enabled!=0) << ",\"target_priority_ids\":";
    ids(out,target);
    out << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"posted\":" << (posted>0)
        << ",\"queue_accepted\":" << (accepted==commands.size()) << ",\"commands_expected\":" << commands.size()
        << ",\"commands_posted\":" << posted << ",\"commands_accepted\":" << accepted << ",\"priority_effect\":null}";
    return out.str();
}


const char* __cdecl callback(std::uintptr_t image,const char* wire) {
    static thread_local std::string out;
    out=image==registered_image ? request(image,wire) : error("image base mismatch");
    return out.c_str();
}

DWORD WINAPI initialize(void*) {
    registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t executable[32768]{};
    if (!GetModuleFileNameW(nullptr,executable,32768)
        || iron::game_build::identify(iron::sidecar::hash_file(executable))!=&iron::game_build::v1_19_5_0) return 12;
    using iron::sidecar::pin;
    const auto image=registered_image;
    if (!pin(image,0x1b7950,"4883ec3883f93a0f874f0100004863c1")
        || !pin(image,0xfe12c0,"40534883ec20488bd9b90e000000e87d")
        || !pin(image,0x6cad60,"48895c2408574883ec30803da048fc02")
        || !pin(image,0x1555860,"40534881ecd0000000488bd9488d4c24")
        || !pin(image,0x1d79f2f,"4883b848030000000f8e9f010000498b")
        || !pin(image,0x1003220,"488d8180000000c3cccccccccccccccc")
        || !pin(image,0x19cce00,"48895c241048894c2408574883ec2049")
        || !pin(image,0x1655682,"e879773700904533c0488bd0488bcde8")
        || !pin(image,0x19d4da0,"40534883ec20488bd9b90e000000e89d")
        || !pin(image,0x19d22b0,"40534883ec20488bd94883c128833900")
        || !pin(image,0xe220f0,"40534883ec20488d05a3d39701488bd9")
        || !pin(image,0x25a01dc,"40534883ec20488bd9eb0f488bcbe89d")
        || !pin(image,0x22c4250,"48895c2408555657488dac2470ffffff")) return 13;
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
