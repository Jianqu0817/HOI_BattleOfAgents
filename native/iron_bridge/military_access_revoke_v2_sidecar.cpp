#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>
#include <sstream>
#include <charconv>
#include "bridge_api.h"
#include "military_access_revoke.hpp"
#include "sidecar_pins.hpp"

#ifdef IRON_MILITARY_ACCESS_GRANTED_REVOKE
#define IRON_MILITARY_ACCESS_REVOKE_OPERATION "native_military_access_granted_revoke_v2"
#else
#define IRON_MILITARY_ACCESS_REVOKE_OPERATION "native_military_access_revoke_v2"
#endif

namespace {
using Address = std::uintptr_t;
constexpr char hash_pin[] = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
constexpr Address kCountryVtable = 0x2864730;
constexpr Address kDiplomacyVtable = 0x29de5e8;
constexpr Address kWarRelationVtable = 0x29dcc08;
constexpr Address kMilitaryAccessRelationVtable = 0x29dcd88;
constexpr Address kMilitaryAccessActionVtable = 0x2a08060;
constexpr Address kOfferAccessRelationVtable = 0x29dce48;
constexpr Address kOfferAccessActionVtable = 0x2a08298;
constexpr Address kCountryRelationVtable = 0x29dd490;
constexpr Address kDiplomaticActionCommandVtable = 0x2a073c8;
constexpr Address kIdlerVtable = 0x29e58d8;
constexpr int kAskMilitaryAccess = 0x2934;
constexpr int kOfferMilitaryAccess = 0x2fc8;
#ifdef IRON_MILITARY_ACCESS_GRANTED_REVOKE
constexpr bool revokes_granted_access = true;
constexpr char action_name[] = "revoke_granted_military_access";
constexpr char read_kind[] = "native_military_access_granted_revoke_read";
constexpr char attempt_kind[] = "native_military_access_granted_revoke_attempt";
#else
constexpr bool revokes_granted_access = false;
constexpr char action_name[] = "renounce_own_military_access";
constexpr char read_kind[] = "native_military_access_revoke_read";
constexpr char attempt_kind[] = "native_military_access_revoke_attempt";
#endif
constexpr Address action_vtable = revokes_granted_access ? kOfferAccessActionVtable : kMilitaryAccessActionVtable;
constexpr int default_token = revokes_granted_access ? kOfferMilitaryAccess : kAskMilitaryAccess;

struct NativeString {
    char inline_data[16]{};
    std::uint64_t size{};
    std::uint64_t capacity{15};
};

struct ActionDate {
    Address first{};
    int date_raw{};
    unsigned int padding{};
    Address second{};
};

struct PointerVector {
    Address data{};
    int capacity{};
    int count{};
};

struct Runtime {
    Address image{}, state{}, idler{}, queue{};
    Address actor_country{}, recipient_country{}, incoming_manager{};
    int date_raw{}, played{}, actor{}, recipient{};
    unsigned char paused{};
} runtime;

std::vector<iron::military_access_revoke::Relation> attempted_relations;

template<class T>
bool read(Address address, T& value) {
    if (!address) return false;
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             &value, sizeof(value), &received) && received == sizeof(value);
}

bool pointer_is(Address address, Address expected) {
    Address actual{};
    return read(address, actual) && actual == expected;
}

bool pointer_vector(Address object, Address offset, PointerVector& out) {
    return read(object + offset, out.data) && read(object + offset + 8, out.capacity) &&
        read(object + offset + 12, out.count) && out.count >= 0 && out.count <= 100000 &&
        out.capacity >= out.count && out.capacity <= 100000 && (!out.count || out.data);
}

bool pointer_entries(const PointerVector& vector, std::vector<Address>& entries) {
    entries.clear();
    entries.resize(static_cast<std::size_t>(vector.count));
    if (!vector.count) return true;
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(vector.data),
        entries.data(), entries.size() * sizeof(Address), &received) &&
        received == entries.size() * sizeof(Address);
}

bool capture_global_context() {
    Address idler_vtable{};
    if (!read(runtime.image + 0x33dd6b0, runtime.state) || !runtime.state ||
        !read(runtime.image + 0x33ddb10, runtime.idler) || !runtime.idler ||
        !read(runtime.idler, idler_vtable) || idler_vtable != runtime.image + kIdlerVtable ||
        !read(runtime.idler + 0x6c1, runtime.paused) || runtime.paused > 1 ||
        !read(runtime.state + 0x520, runtime.played) ||
        !read(runtime.state + 0x468, runtime.date_raw)) return false;
    using GetQueue = void* (__fastcall*)(void*);
    runtime.queue = reinterpret_cast<Address>(reinterpret_cast<GetQueue>(runtime.image + 0xb8e400)(
        reinterpret_cast<void*>(runtime.idler)));
    return runtime.queue != 0;
}

bool lookup_country(std::string_view tag, int& index, Address& pointer) {
    if (tag.size() != 3) return false;
    NativeString name{};
    std::memcpy(name.inline_data, tag.data(), tag.size());
    name.size = tag.size();
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    using Lookup = void* (__fastcall*)(const void*);
    reinterpret_cast<Parse>(runtime.image + 0x1168ae0)(native_tag.data(), &name);
    std::memcpy(&index, native_tag.data(), sizeof(index));
    if (index <= 0) return false;
    pointer = reinterpret_cast<Address>(reinterpret_cast<Lookup>(runtime.image + 0xc07690)(native_tag.data()));
    Address table{}, expected{};
    int count{}, own_index{};
    return pointer && pointer_is(pointer, runtime.image + kCountryVtable) &&
        read(pointer + 8, own_index) && own_index == index &&
        read(runtime.state + 0x310, table) && table &&
        read(runtime.state + 0x31c, count) && index < count && count <= 10000 &&
        read(table + static_cast<Address>(index) * sizeof(Address), expected) && expected == pointer;
}

bool diplomacy(Address country, Address& value) {
    return read(country + 0xf88, value) && value && pointer_is(value, runtime.image + kDiplomacyVtable);
}

bool collect_relations(Address object, int owner, int actor, int recipient,
                       std::vector<iron::military_access_revoke::Relation>& rows) {
    PointerVector vector{}; std::vector<Address> entries;
    if (!pointer_vector(object, 0x20, vector) || !pointer_entries(vector, entries)) return false;
    for (auto address : entries) {
        Address vt{}; int first{}, second{}, start{};
        if (!read(address, vt) || vt < runtime.image || vt >= runtime.image + 0x3400000 ||
            !read(address + 0x10, first) || !read(address + 0x14, second)) return false;
        if (!((first == actor && second == recipient) || (first == recipient && second == actor))) continue;
        if (!read(address + 0x20, start)) return false;
        rows.push_back({address, vt - runtime.image, owner, first, second, start});
    }
    return true;
}

bool read_pair(void* opaque, std::string_view actor_tag, std::string_view recipient_tag,
               iron::military_access_revoke::PairSnapshot& out) {
    if (opaque != &runtime) return false;
    out = {};
    runtime.actor_country = runtime.recipient_country = 0;
    runtime.actor = runtime.recipient = 0;
    Address actor_diplomacy{}, recipient_diplomacy{};
    if (!capture_global_context() || !lookup_country(actor_tag, runtime.actor, runtime.actor_country) ||
        !lookup_country(recipient_tag, runtime.recipient, runtime.recipient_country) ||
        !diplomacy(runtime.actor_country, actor_diplomacy) ||
        !diplomacy(runtime.recipient_country, recipient_diplomacy)) return false;
    if (!collect_relations(actor_diplomacy, runtime.actor, runtime.actor, runtime.recipient, out.rows) ||
        !collect_relations(recipient_diplomacy, runtime.recipient, runtime.actor, runtime.recipient, out.rows)) return false;
    out.paused = runtime.paused != 0; out.date_raw = runtime.date_raw;
    out.played = runtime.played; out.actor = runtime.actor; out.recipient = runtime.recipient;
    return true;
}


const iron::military_access_revoke::Relation* exact(const iron::military_access_revoke::PairSnapshot& pair) {
    const iron::military_access_revoke::Relation* selected = nullptr;
    for (const auto& row : pair.rows) {
        // The two action types record grants with opposite first/second senses.
        const bool actor_asks =
            row.vtable_rva == kMilitaryAccessRelationVtable && row.owner == pair.actor &&
            row.first == pair.actor && row.second == pair.recipient;
        const bool peer_asks =
            row.vtable_rva == kMilitaryAccessRelationVtable && row.owner == pair.recipient &&
            row.first == pair.recipient && row.second == pair.actor;
        const bool actor_offers =
            row.vtable_rva == kOfferAccessRelationVtable && row.owner == pair.actor &&
            row.first == pair.actor && row.second == pair.recipient;
        if (!(revokes_granted_access ? peer_asks || actor_offers : actor_asks)) continue;
        if (selected) return nullptr;
        selected = &row;
    }
    if (revokes_granted_access && selected && selected->vtable_rva != kMilitaryAccessRelationVtable) {
        // Only peer-request-backed grants are accepted by the validated variant.
        return nullptr;
    }
    return selected;
}

bool normal_grant_selector(void* action, const iron::military_access_revoke::Relation& relation) {
    Address actor_diplomacy{}, pair_index{};
    PointerVector peers{};
    if (!diplomacy(runtime.actor_country, actor_diplomacy) ||
        !pointer_vector(actor_diplomacy, 8, peers) || runtime.recipient >= peers.count ||
        !read(peers.data + static_cast<Address>(runtime.recipient) * sizeof(Address), pair_index) ||
        !pointer_is(pair_index, runtime.image + kCountryRelationVtable)) return false;
    using Refresh = void (__fastcall*)(void*);
    using Find = void* (__fastcall*)(void*, int);
    // Offer UI locates an existing peer request (or our own offer). This stock
    // action refresh sets its token and scripted conditions for that identity.
    reinterpret_cast<Refresh>(runtime.image + 0x11cadd0)(action);
    int token{};
    if (!read(reinterpret_cast<Address>(action) + 8, token) || token != kAskMilitaryAccess) return false;
    const auto resolved = reinterpret_cast<Find>(runtime.image + 0xd7aac0)(reinterpret_cast<void*>(pair_index), token);
    return reinterpret_cast<Address>(resolved) == relation.handle;
}

std::string json_pair(const iron::military_access_revoke::PairSnapshot& s) {
    std::ostringstream o;
    o<<"{\"date_raw\":"<<s.date_raw<<",\"paused\":"<<(s.paused?"true":"false")
     <<",\"played_index\":"<<s.played<<",\"actor_index\":"<<s.actor
     <<",\"recipient_index\":"<<s.recipient<<",\"bilateral_inventory_complete\":true,\"relations\":[";
    bool comma=false;
    for(const auto&r:s.rows){if(comma)o<<',';comma=true;
        o<<"{\"handle\":\"0x"<<std::hex<<r.handle<<"\",\"vtable_rva\":\"0x"<<r.vtable_rva<<std::dec
         <<"\",\"owner_index\":"<<r.owner<<",\"first_index\":"<<r.first<<",\"second_index\":"<<r.second
         <<",\"start_date_raw\":"<<r.start_date_raw<<'}';}
    o<<"]}";return o.str();
}
bool tag_valid(std::string_view s){return s.size()==3 && s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")==s.npos;}
bool native_action(const iron::military_access_revoke::PairSnapshot& before, std::string_view actor,
                   std::string_view target, bool post, bool& ui, bool& can, bool& submitted) {
    const auto relation = exact(before);
    if (!relation) return false;
    using Allocate=void*(__fastcall*)(std::size_t);
    using ActionCtor=void*(__fastcall*)(void*,const void*,const void*,const ActionDate*);
    using CommandCtor=void*(__fastcall*)(void*,void*);
    using Destroy=void*(__fastcall*)(void*,unsigned);
    using Eligible=bool(__fastcall*)(void*);
    using Gate=bool(__fastcall*)(void*,void*,void*);
    using Can=bool(__fastcall*)(void*,void*);
    using Post=bool(__fastcall*)(void*,void*,unsigned char);
    auto alloc=reinterpret_cast<Allocate>(runtime.image+0x25a01dc);
    const auto destroy_action = reinterpret_cast<Destroy>(runtime.image +
        (revokes_granted_access ? 0x31b760 : 0x1183a00));
    auto destroy_command=reinterpret_cast<Destroy>(runtime.image+0x1183a40);
    auto a=alloc(0x78);if(!a)return false;
    ActionDate date{runtime.image+0x27963d0,before.date_raw,0,runtime.image+0x2796400};
    reinterpret_cast<ActionCtor>(runtime.image + (revokes_granted_access ? 0x1181d30 : 0x1181a30))(a,reinterpret_cast<void*>(runtime.actor_country+8),
        reinterpret_cast<void*>(runtime.recipient_country+8),&date);
    Address address=reinterpret_cast<Address>(a);int type{},from{},from2{},to{},to2{},raw{},status{},direction{};unsigned char normal{};
    bool verified=pointer_is(address,runtime.image + action_vtable) &&
        read(address+8,type)&&type==default_token&&read(address+0x14,from)&&from==before.actor&&
        read(address+0x18,from2)&&from2==from&&read(address+0x1c,to)&&to==before.recipient&&
        read(address+0x20,to2)&&to2==to&&read(address+0x30,raw)&&raw==before.date_raw&&
        read(address+0x68,status)&&status==0&&read(address+0x10,direction)&&direction==0&&
        read(address+0x72,normal)&&normal==1;
    if(!verified){destroy_action(a,1);return false;}
    // CDiplomacyActionItem uses +0x72 = 0 for the normal cancellation action.
    // Only the constructed temporary action is changed, never the relation.
    *reinterpret_cast<unsigned char*>(address+0x72)=0;
    if constexpr (revokes_granted_access) {
        if (!normal_grant_selector(a, *relation)) {
            destroy_action(a, 1);
            return false;
        }
    }
    auto eligible=reinterpret_cast<Eligible>(runtime.image+0x11c22b0);
    const auto gate = reinterpret_cast<Gate>(runtime.image + (revokes_granted_access ? 0x11bdc60 : 0x11bd630));
    ui=eligible(a)&&gate(a,nullptr,nullptr);
    auto c=alloc(0x30);if(!c){destroy_action(a,1);return false;}
    reinterpret_cast<CommandCtor>(runtime.image+0x1180ee0)(c,a);
    Address attached{};
    if(!pointer_is(reinterpret_cast<Address>(c),runtime.image+kDiplomaticActionCommandVtable)||
       !read(reinterpret_cast<Address>(c)+0x28,attached)||attached!=address){destroy_command(c,1);return false;}
    auto can_fn=reinterpret_cast<Can>(runtime.image+0x11c2420);can=can_fn(c,nullptr);
    if(!post){destroy_command(c,1);return true;}
    iron::military_access_revoke::PairSnapshot fresh{};
    if(!read_pair(&runtime,actor,target,fresh)||fresh!=before){ui=false;can=false;destroy_command(c,1);return true;}
    ui=ui&&eligible(a)&&gate(a,nullptr,nullptr);can=can&&can_fn(c,nullptr);
    if(!ui||!can){destroy_command(c,1);return true;}
    if constexpr (revokes_granted_access) {
        if (!normal_grant_selector(a, *relation)) {
            ui = can = false;
            destroy_command(c, 1);
            return true;
        }
    }
    // Mark before Post: false/timeout/unknown can never authorize an automatic retry.
    attempted_relations.push_back(*relation);
    submitted=reinterpret_cast<Post>(runtime.image+0x22c4250)(reinterpret_cast<void*>(runtime.queue),c,0);
    return true;
}
std::string error(std::string_view s){return "{\"ok\":false,\"error\":\""+std::string(s)+"\"}";}
std::string execute(std::string_view payload){
    if (payload == "status" && revokes_granted_access) {
        return R"({"ok":true,"kind":"native_military_access_granted_revoke_status","operation":"native_military_access_granted_revoke_v2","ready":true,"abi_ready":true,"live_effect_verified":true,"experimental":false,"live_validated":true,"normal_command_queue":true,"supported_actions":["revoke_granted_military_access"],"action":"revoke_granted_military_access","relation_direction":"recipient_enters_actor","relation_support":"peer_request_backed_grant","cost_raw":null,"cooldown_raw":null,"units":{"date_raw":"native_packed_hour","start_date_raw":"native_packed_hour","handle":"process_local_address"}})";
    }
    if(payload=="status")return R"({"ok":true,"kind":"native_military_access_revoke_status","operation":"native_military_access_revoke_v2","ready":true,"abi_ready":true,"live_effect_verified":true,"experimental":false,"live_validated":true,"normal_command_queue":true,"supported_actions":["renounce_own_military_access"],"action":"renounce_own_military_access","relation_direction":"actor_enters_recipient","cost_raw":null,"cooldown_raw":null,"units":{"date_raw":"native_packed_hour","start_date_raw":"native_packed_hour","handle":"process_local_address"}})";
    std::istringstream in{std::string(payload)};std::string verb,actor,target,hs,extra;int date{},start{};
    if(!(in>>verb>>date>>actor>>target)||date<=0||!tag_valid(actor)||!tag_valid(target)||actor==target)return error("invalid typed pair/date");
    bool post=verb=="post_revoke",probe=verb=="probe_revoke";
    std::uint64_t expected{};
    if(post||probe){if(!(in>>hs>>start)||!hs.starts_with("0x")||start<=0)return error("expected relation handle/start date required");
        auto [end,ec]=std::from_chars(hs.data()+2,hs.data()+hs.size(),expected,16);
        if(ec!=std::errc{}||end!=hs.data()+hs.size()||!expected)return error("invalid relation handle");}
    else if(verb!="read_access")return error("unsupported verb");
    if(in>>extra)return error("unexpected field");
    iron::military_access_revoke::PairSnapshot s{};
    if(!read_pair(&runtime,actor,target,s))return error("pair unavailable");
    if(!s.paused||s.date_raw!=date)return error("stale date or unpaused");
    if(s.played!=s.actor && (verb!="read_access"||s.played!=s.recipient))return error("actor ownership required");
    if (verb == "read_access") {
        return std::string("{\"ok\":true,\"kind\":\"") + read_kind + "\",\"snapshot\":" + json_pair(s) + "}";
    }
    const auto r=exact(s);
    if (!r || r->handle != expected || r->start_date_raw != start) {
        return error(revokes_granted_access ? "exact granted-direction access mismatch" : "exact actor-owned access mismatch");
    }
    const bool attempted = std::any_of(attempted_relations.begin(), attempted_relations.end(), [r](const auto& prior) {
        return revokes_granted_access ? prior == *r : prior.handle == r->handle;
    });
    if (attempted) return error("Post already attempted; reconcile independently, do not resend");
    bool ui=false,can=false,submitted=false;
    if(!native_action(s,actor,target,post,ui,can,submitted))return error("normal action construction failed");
    std::ostringstream o;
    o<<"{\"ok\":true,\"kind\":\""<<attempt_kind<<"\",\"action\":\""<<action_name<<"\",\"normal_ui_available\":"<<(ui?"true":"false")
      <<",\"can_execute\":"<<(can?"true":"false")<<",\"post_attempted\":"<<((post&&ui&&can)?"true":"false")
      <<",\"queue_accepted\":"<<(submitted?"true":"false")<<",\"effect_verified\":false,\"cost_raw\":null,\"cooldown_raw\":null,\"before\":"<<json_pair(s)<<'}';return o.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload){
    static thread_local std::string result;result=image==runtime.image?execute(payload?payload:""):error("image base mismatch");return result.c_str();
}
DWORD WINAPI initialize(void*){
    runtime.image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;
    if(!add)return 11;
    wchar_t path[32768]{};
    if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!=hash_pin)return 12;
    const auto pin=[](Address rva,std::string_view bytes){return iron::sidecar::pin(runtime.image,rva,bytes);};
    if(!pin(0x1168ae0,"40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24") ||
       !pin(0xc07690,"48895c2410574883ec30803d707fa80200488bd90f84dd00") ||
       !pin(0xb8e400,"488b8930050000488b0148ffa088000000cccccccccccccc") ||
       !pin(0x25a01dc,"40534883ec20488bd9eb0f488bcbe89dea040085c0741348") ||
       !pin(0x1181a30,"48895c24104c894c242048894c2408574883ec60498bf948") ||
       !pin(0x1183a00,"40534883ec20488d053b356401488bd9488901488d05be27") ||
       !pin(0x1183a40,"48895c2408574883ec20488d0577398801488bd94889018b") ||
       !pin(0x11c22b0,"40534881ec90010000488bd94883c1148b018b531c3bc274") ||
       !pin(0x11bd630,"48895c240848896c2410565741564883ec40498bf8488bda") ||
       !pin(0x1180ee0,"48894c2408534883ec30488bd9c6410800c7410cffffffff") ||
       !pin(0x11c2420,"48895c2410488974241848897c242055488bec4883ec7048") ||
       !pin(0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048") ||
       !pin(0x1d13dc7,"4983c01cbac82f0000488bcfe8082407ff4c8b86b0050000") ||
       !pin(0x1d13e39,"488b86b005000040886872e993010000488bcfe87f2107ff") ||
       !pin(0x1189f65,"3846720f846e030000488b0e4c8b8188010000488d95c801") ||
       !pin(0x118a2dc,"498bce807e1000744be806d9a7ff488b98880f0000833f00"))return 13;
    if constexpr (revokes_granted_access) {
        if (!pin(0x1181d30,"48895c24104c894c242048894c2408574883ec60498bf948") ||
            !pin(0x31b760,"40534883ec20488d05dbb74a02488bd9488901488d055e") ||
            !pin(0x11bdc60,"48895c240848896c2410565741564883ec40498bd8488bea") ||
            !pin(0x11cadd0,"48895c24084889742410574883ec20488bd94883c114e8") ||
            !pin(0x1d13e13,"4983c014bac82f0000488bcfe8bc2307ff4c8b86b00500") ||
            !pin(0xd7aac0,"486381dc0000004533c985c07e294c8b99d00000004c8b") ||
            !pin(0x118a371,"e84a07bfff4885c07408488bc8e87d77bfff4584ff0f84")) return 13;
    }
    return add(IRON_MILITARY_ACCESS_REVOKE_OPERATION,callback);
}
}
#ifndef IRON_MILITARY_ACCESS_REVOKE_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE m,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(m);auto t=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
