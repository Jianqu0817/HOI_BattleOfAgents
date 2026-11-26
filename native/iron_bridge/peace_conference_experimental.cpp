// Normal commands for the current peace conference. Python supplies the
// campaign scope and separately witnesses the current participant and effects.
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include <algorithm>
#include <cstdint>
#include <set>
#include <sstream>
#include <string>
#include <tuple>
#include <vector>
#include <windows.h>

namespace {
using U = std::uintptr_t;
using iron::sidecar::pin;
constexpr auto game_hash = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
U image{};
std::set<std::tuple<U, std::uint64_t, int, unsigned>> attempted;
#if defined(IRON_PEACE_PLAYER_ROUNDS)
constexpr auto operation = "native_peace_conference_v1";
#elif defined(IRON_PEACE_STATE_FORFEIT)
constexpr auto operation = "native_peace_conference_exp_v3";
#elif defined(IRON_PEACE_STATE_DEMAND)
constexpr auto operation = "native_peace_conference_exp_v2";
#else
constexpr auto operation = "native_peace_conference_exp_v1";
#endif

template <class T> bool read(U addr, T& value) {
    SIZE_T got{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(addr),
                             &value, sizeof(value), &got) && got == sizeof(value);
}

template <class F> F fn(U rva) { return reinterpret_cast<F>(image + rva); }

struct Context { U state{}, idler{}, conference{}; int date{}, played{}; std::uint64_t handle{}; };

bool context(Context& c) {
    constexpr U game_state = 0x33dd6b0, game_idler = 0x33ddb10, manager = 0x4e0;
    U vtable{}, items{};
    int count{}, capacity{};
    unsigned char paused{};
    return read(image + game_state, c.state) && c.state &&
        read(image + game_idler, c.idler) && c.idler &&
        read(c.idler, vtable) && vtable == image + 0x29e58d8 &&
        read(c.idler + 0x6c1, paused) && paused == 1 &&
        read(c.state + 0x468, c.date) && read(c.state + 0x520, c.played) && c.played > 0 &&
        read(c.state + manager, vtable) && vtable == image + 0x279ee58 &&
        read(c.state + manager + 8, items) && items &&
        read(c.state + manager + 0x10, capacity) && read(c.state + manager + 0x14, count) &&
#ifdef IRON_PEACE_PLAYER_ROUNDS
        count > 0 && count <= capacity && count <= 1024 &&
#else
        count == 1 && count <= capacity &&
#endif
        read(items, c.conference) && c.conference &&
        read(c.conference, vtable) && vtable == image + 0x29cda28 &&
        read(c.conference + 8, c.handle)
#ifdef IRON_PEACE_PLAYER_ROUNDS
        // EndTurn/Done/Pass resolve this exact object, not the first matching actor in the manager.
        && fn<U (__fastcall*)()>(0x1ed1ee0)() == c.conference
#endif
        ;
}

std::string error(const char* message) {
    return std::string("{\"ok\":false,\"posted\":false,\"error\":\"") + message + "\"}";
}

#ifdef IRON_PEACE_STATE_DEMAND
// CGameState country table and the loser's normal owned-state directory.
U find_country(const Context& c, int index) {
    U table{}, country{}, vt{};
    int count{}, identity{};
    if (index<=0 || !read(c.state + 0x310, table) || !table || !read(c.state + 0x31c, count) ||
            count<=index || count>4096 || !read(table + 8 * static_cast<U>(index), country) || !country ||
            !read(country, vt) || vt != image + 0x2864730 || !read(country + 8, identity) || identity!=index)
        return 0;
    return country;
}

U owned_state(const Context& c, int loser, int state_id) {
    const U country=find_country(c,loser);
    U states{}, address{}, found{}, vt{};
    int count{}, owner{}, identity{};
    if (!country || !read(country + 0x478, states) || !states || !read(country + 0x484, count) ||
            count <= 0 || count > 4096) return 0;
    for (int i = 0; i < count; ++i) {
        if (!read(states + 8 * static_cast<U>(i), address) || !address ||
                !read(address, vt) || vt != image + 0x29b4d58 || !read(address + 0x58, identity)) return 0;
        if (identity != state_id) continue;
        if (found || !read(address + 0xc8, owner) || owner != loser) return 0;
        found = address;
    }
    return found;
}

struct ActionSet { void** items; int capacity, count; U allocator; };
static_assert(sizeof(ActionSet) == 24);

#ifdef IRON_PEACE_STATE_FORFEIT
// The UI populates Contested Demands via this same country-scoped selector,
// then calls the per-action Forfeit routine only on selected items.
bool awaiting_round(U conference, int played, bool& pending) {
    U head{}, count{}, node{};
    unsigned char nil{};
    if (!read(conference + 0x1e8, head) || !head || !read(conference + 0x1f0, count) ||
            count > 4096 || !read(head+0x19, nil) || nil != 1 || !read(head+8, node))
        return false;
    int lower = 0, upper = INT32_MAX;
    for (U step = 0; node != head && step < count; ++step) {
        int actor{};
        if (!node || !read(node+0x19, nil) || nil != 0 || !read(node+0x20, actor) ||
                actor <= lower || actor >= upper) return false;
        if (actor == played) {
            pending = true;
            return true;
        }
        if (actor < played) {
            lower = actor;
            if (!read(node+0x10, node)) return false;
        } else {
            upper = actor;
            if (!read(node, node)) return false;
        }
    }
    pending = false;
    return node == head;
}

#ifdef IRON_PEACE_PLAYER_ROUNDS
bool actor_tree(U tree, int actor, U key_offset, U& found) {
    U head{}, count{}, node{};
    unsigned char nil{};
    if (!read(tree,head) || !head || !read(tree+8,count) || count>4096 ||
            !read(head+0x19,nil) || nil!=1 || !read(head+8,node)) return false;
    int low=0, high=INT32_MAX;
    for (U i=0; node!=head && i<count; ++i) {
        int key{};
        if (!node || !read(node+0x19,nil) || nil || !read(node+key_offset,key) || key<=low || key>=high)
            return false;
        if (key==actor) {
            found=node;
            return true;
        }
        if (key<actor) {
            low=key;
            if (!read(node+0x10,node)) return false;
        } else {
            high=key;
            if (!read(node,node)) return false;
        }
    }
    found=0;
    return node==head;
}

struct PlayerRound { int archived{}, score{}; bool winner{}, pending{}, done{}, completed{}; };
bool player_round(const Context& c, PlayerRound& row) {
    unsigned char completed{};
    if (!read(c.conference+0xdd,completed) || completed>1) return false;
    row.completed=completed!=0;
    const U member=fn<U (__fastcall*)(void*,const int*)>(0xea7850)(reinterpret_cast<void*>(c.conference),&c.played);
    if (!member) return true;
    int identity{};
    U vt{}, archive{}, done{};
    if (!read(member,vt) || vt!=image+0x2a3c848 || !read(member+8,identity) || identity!=c.played ||
            !read(member+0x4c,row.score) || row.score<0 ||
            !actor_tree(c.conference+0x1f8,c.played,0x20,archive) ||
            !actor_tree(c.conference+0x1d8,c.played,0x1c,done) ||
            !awaiting_round(c.conference,c.played,row.pending)) return false;
    // The normal save writer at 0xec1970 serializes each actor's bids from this vector.
    if (archive) {
        U items{};
        int cap{};
        if (!read(archive+0x28,items) || !read(archive+0x30,cap) || !read(archive+0x34,row.archived) ||
                row.archived<0 || row.archived>cap || row.archived>8192 || (row.archived && !items))
            return false;
    }
    row.winner=true;
    row.done=done!=0;
    return true;
}

bool open_turn(const Context& c, int archived, PlayerRound& row) {
    return player_round(c,row) && row.winner && !row.done && !row.pending && !row.completed && row.archived==archived;
}

std::string read_round(std::istringstream& input) {
    std::uint32_t id{}, type{};
    int date{}, played{};
    std::string extra;
    Context c;
    PlayerRound row;
    if (!(input>>date>>played>>id>>type) || (input>>extra) || !id || !type || !context(c) ||
            c.date!=date || c.played!=played || c.handle!=(static_cast<U>(id)<<32 | type) || !player_round(c,row))
        return error("native peace queue head or player round is unavailable");
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"peace_round\",\"date_raw\":" << date << ",\"played_index\":" << played
        << ",\"conference_id\":" << id << ",\"conference_type\":" << type
        << ",\"completed\":" << (row.completed?"true":"false") << ",\"winner\":" << (row.winner?"true":"false");
    if (row.winner)
        out << ",\"archived_turns\":" << row.archived << ",\"score\":" << row.score << ",\"done\":"
            << (row.done?"true":"false") << ",\"pending\":" << (row.pending?"true":"false");
    out << '}';
    return out.str();
}
#endif

std::string contested_state(std::istringstream& input, bool apply) {
    int date{}, played{}, giver{}, state_id{};
    std::uint32_t id{}, kind{};
    std::string extra;
#ifdef IRON_PEACE_PLAYER_ROUNDS
    int archived{};
#endif
    if (!(input >> date >> played >> id >> kind >> giver >> state_id) ||
#ifdef IRON_PEACE_PLAYER_ROUNDS
            !(input >> archived) || archived<0 ||
#endif
            (input >> extra) ||
            date <= 0 || played <= 0 || !id || !kind || giver <= 0 || giver == played || state_id <= 0)
        return error("invalid contested state identity");
    const auto handle = (static_cast<std::uint64_t>(id) << 32) | kind;
    Context c;
    unsigned char completed{};
    bool pending{};
    if (!context(c) || c.date != date || c.played != played || c.handle != handle ||
            !read(c.conference+0xdd, completed) || completed != 0 ||
            !awaiting_round(c.conference, played, pending) || pending)
        return error("paused controller, active phase or pending own turn differs");
#ifdef IRON_PEACE_PLAYER_ROUNDS
    PlayerRound round;
    if (!open_turn(c,archived,round)) return error("quoted own peace round is no longer open");
#endif
    using Side = U (__fastcall*)(void*, const int*);
    auto* conference = reinterpret_cast<void*>(c.conference);
    const U winner = fn<Side>(0xea7850)(conference, &played);
    int actor{};
    if (!winner || !read(winner+8, actor) || actor != played || !fn<Side>(0xeb6470)(conference, &giver) ||
            !owned_state(c, giver, state_id))
        return error("actor or state is not a qualified member of this conference");
    ActionSet selected{};
    U allocator_vt{}, release{};
    if (!read(c.conference+0x1b0, selected.allocator) || !selected.allocator ||
            !read(selected.allocator, allocator_vt) || allocator_vt != image+0x2794550 ||
            !read(allocator_vt+0x10, release) || !release)
        return error("normal contested action allocator not available");
    using Select = void (__fastcall*)(void*, const int*, ActionSet*);
    using Release = void (__fastcall*)(void*, void*);
    fn<Select>(0xea76a0)(conference, &played, &selected);
    U match{};
    bool valid = selected.count >= 0 && selected.count <= selected.capacity && selected.capacity <= 4096 &&
        (!selected.count || selected.items);
    for (int i=0; valid && i < selected.count; ++i) {
        U action{}, vt{};
        const auto slot = reinterpret_cast<U>(selected.items)+sizeof(void*)*static_cast<U>(i);
        if (!read(slot, action) || !action || !read(action, vt)) {
            valid = false;
            break;
        }
        if (vt != image+0x2a4c7b0) continue;
        int bidder{}, granting{}, beneficiary{}, status{}, state{};
        valid = read(action+0x30, bidder) && read(action+0x34, granting) &&
                read(action+0x38, beneficiary) && read(action+0x3c, status) && read(action+0x48, state);
        if (!valid || bidder != played || granting != giver || beneficiary != played || state != state_id ||
                status != 3) continue;
        if (match) valid = false;
        else match = action;
    }
    if (selected.items) reinterpret_cast<Release>(release)(reinterpret_cast<void*>(selected.allocator), selected.items);
    if (!valid || !match) return error("no unique matching contested TakeState demand for this player");
    int status = 3;
    if (apply) {
        using Forfeit = void (__fastcall*)(void*);
        fn<Forfeit>(0x15bb170)(reinterpret_cast<void*>(match));
        if (!read(match+0x3c, status)) status = -1;
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"peace_forfeit_state\",\"date_raw\":" << date << ",\"played_index\":" << played
        << ",\"conference_id\":" << id << ",\"conference_type\":" << kind << ",\"loser_index\":" << giver
        << ",\"state_id\":" << state_id
#ifdef IRON_PEACE_PLAYER_ROUNDS
        << ",\"archived_before\":" << archived
#endif
        << ",\"native_before_status\":3,\"native_after_status\":" << status
        << ",\"called\":" << (apply ? "true" : "false") << ",\"posted\":false,\"effect_verified\":"
        << (apply && status == 4 ? "true" : "false") << "}";
    return out.str();
}
#endif

enum class StateBid { take, bundle, puppet, liberate, government, navy, mixed };
struct StateDemand {
    int loser{}, state{}, cost{}, expected{}, recipient{};
    StateBid kind{StateBid::take};
    unsigned ship_id{}, ship_type{};
    U ship{};
    std::int64_t naval_share{};
};

U destroy_rva(StateBid kind) {
    return kind==StateBid::puppet ? 0x15b48d0U :
        (kind==StateBid::liberate || kind==StateBid::government || kind==StateBid::navy) ? 0x15b4850U : 0x15b4910U;
}

const char* demand_name(StateBid kind) {
    return kind==StateBid::puppet ? "puppet" : kind==StateBid::liberate ? "liberate" :
           kind==StateBid::government ? "government" : "take";
}
using ConferenceSide=U (__fastcall*)(void*,const int*);

bool liberation_eligible(const Context& c, const StateDemand& demand, U state) {
    U country=find_country(c,demand.recipient);
    int owned_count{};
    if (!country || demand.recipient==demand.loser || demand.recipient==c.played ||
            !read(country+0x484,owned_count) || owned_count!=0)
        return false;
    auto* conference=reinterpret_cast<void*>(c.conference);
    return !fn<ConferenceSide>(0xea7850)(conference,&demand.recipient) &&
           !fn<ConferenceSide>(0xeb6470)(conference,&demand.recipient) &&
           !fn<bool (__fastcall*)(void*)>(0xa26120)(reinterpret_cast<void*>(state)) &&
           fn<bool (__fastcall*)(const void*,const int*)>(0x1bd5a0)(
               reinterpret_cast<const void*>(state+0xb0),&demand.recipient);
}

#ifdef IRON_PEACE_LIBERATE_DEMAND
std::string tag_name(int index) {
    using Name=U (__fastcall*)(const int*);
    U addr=fn<Name>(0xc08170)(&index);
    std::size_t len{}, cap{};
    char text[4]{};
    if (!addr || !read(addr+0x10,len) || len!=3 || !read(addr+0x18,cap) ||
            (cap>15 && (!read(addr,addr) || !addr)) || !read(addr,text) || text[3] ||
            text[0]<'A' || text[0]>'Z') return {};
    for (int i=1; i<3; ++i)
        if ((text[i]<'A' || text[i]>'Z') && (text[i]<'0' || text[i]>'9')) return {};
    return text;
}

std::string liberation_targets(std::istringstream& input) {
    int date{}, actor{}, ordinal{};
    std::uint32_t id{}, type{};
    std::string extra;
    Context c;
    PlayerRound round;
    int count{};
    if (!(input>>date>>actor>>id>>type>>ordinal) || (input>>extra) || ordinal<0 || !id || !type ||
            !context(c) || c.date!=date || c.played!=actor || c.handle!=((static_cast<std::uint64_t>(id)<<32)|type) ||
            !open_turn(c,ordinal,round) || !read(c.state+0x31c,count) || count<1 || count>4096)
        return error("liberation candidates need an open own bidding turn");
    auto* conference=reinterpret_cast<void*>(c.conference);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"peace_liberation_targets\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"conference_id\":" << id << ",\"conference_type\":" << type
        << ",\"archived_before\":" << ordinal << ",\"targets\":[";
    bool first=true;
    for (int loser=1; loser<count; ++loser) {
        if (!fn<ConferenceSide>(0xeb6470)(conference,&loser)) continue;
        const auto country=find_country(c,loser);
        U states{};
        int n{};
        if (!country || !read(country+0x484,n) || n<0 || n>4096 ||
                (n && (!read(country+0x478,states) || !states)))
            return error("loser owned-state directory is unavailable");
        const auto giver=tag_name(loser);
        if (giver.empty()) return error("loser tag identity is unavailable");
        for (int i=0; i<n; ++i) {
            U state{}, vt{}, cores{};
            int sid{}, owner{}, core_count{};
            if (!read(states+8*static_cast<U>(i),state) || !state ||
                    !read(state,vt) || vt!=image+0x29b4d58 || !read(state+0x58,sid) || sid<=0 ||
                    !read(state+0xc8,owner) || !read(state+0xbc,core_count) || core_count<0 || core_count>4096 ||
                    (core_count && (!read(state+0xb0,cores) || !cores)))
                return error("state core directory is unavailable");
            if (owner!=loser) continue;
            for (int j=0; j<core_count; ++j) {
                StateDemand d{loser,sid};
                if (!read(cores+4*static_cast<U>(j),d.recipient)) return error("state core country is unavailable");
                if (!liberation_eligible(c,d,state)) continue;
                const auto recipient=tag_name(d.recipient);
                if (recipient.empty()) return error("liberation target tag identity is unavailable");
                if (!first) out << ',';
                first=false;
                out << "{\"giver\":\"" << giver << "\",\"state_id\":" << sid
                    << ",\"recipient\":\"" << recipient << "\"}";
            }
        }
    }
    out << "]}";
    return out.str();
}
#endif
#ifdef IRON_PEACE_NAVY_DEMAND
struct NavyCandidate { U address{}; unsigned id{}, type{}; std::int64_t share{}; };

bool navy_candidates(const Context& c, int loser, std::vector<NavyCandidate>& result) {
    const U country=find_country(c,loser);
    if (!country || !fn<ConferenceSide>(0xeb6470)(reinterpret_cast<void*>(c.conference),&loser)) return false;
    // 0x14f3560 enumerates this loser's ships via CCountry and the engine's
    // normal pointer collection, then offers capital ships or one fleet share.
    ActionSet fleet{};
    fleet.allocator=image+0x30fd000;
    U allocator_vt{}, release{};
    if (!read(fleet.allocator,allocator_vt) || allocator_vt!=image+0x2794550 ||
            !read(allocator_vt+0x10,release) || !release) return false;
    using Collect=void (__fastcall*)(void*,ActionSet*);
    fn<Collect>(0x733400)(reinterpret_cast<void*>(country),&fleet);
    bool valid=fleet.count>=0 && fleet.count<=fleet.capacity && fleet.capacity<=32768 &&
        (!fleet.count || fleet.items);
    bool fallback=false;
    std::set<std::pair<unsigned,unsigned>> keys;
    for (int i=0;valid && i<fleet.count;++i) {
        U ship{}, vt{};
        unsigned id{}, type{};
        std::uint16_t flags{};
        auto slot=reinterpret_cast<U>(fleet.items)+sizeof(U)*static_cast<U>(i);
        valid=read(slot,ship) && ship && read(ship,vt) && vt==image+0x29d4888 &&
            read(ship+8,type) && type==51 && read(ship+0xc,id) && id &&
            keys.emplace(id,type).second;
        if (!valid) break;
        U definition=fn<U (__fastcall*)(void*)>(0x1095dc0)(reinterpret_cast<void*>(ship+0x40));
        valid=definition && read(definition+0x408,flags);
        if (!valid) break;
        if (flags&0x40) result.push_back({ship,id,type,0});
        fallback=fallback || (flags&0x180);
    }
    if (fleet.items)
        reinterpret_cast<void (__fastcall*)(void*,void*)>(release)(reinterpret_cast<void*>(fleet.allocator),fleet.items);
    if (!valid) return false;
    if (!result.empty()) {
        const std::int64_t raw=100000/static_cast<std::int64_t>(result.size());
        std::int64_t share{};
        using Quantize=std::int64_t* (__fastcall*)(const std::int64_t*,std::int64_t*,int);
        fn<Quantize>(0x2572f40)(&raw,&share,2);
        if (share<=0 || share>100000) return false;
        for (auto& row:result) row.share=share;
    } else if (fallback) {
        result.push_back({0,0,0,100000});
    }
    return true;
}

bool navy_feature_active() {
    // The same native feature gate called by the normal CTakeNavy qualifier.
    return fn<bool (__fastcall*)(int)>(0x1b7950)(0x29);
}

std::string navy_targets(std::istringstream& input) {
    int date{}, actor{}, ordinal{}, loser{};
    std::uint32_t id{}, type{};
    std::string extra;
    Context c;
    PlayerRound round;
    std::vector<NavyCandidate> rows;
    if (!(input>>date>>actor>>id>>type>>ordinal>>loser) || (input>>extra) || ordinal<0 ||
            !context(c) || c.date!=date || c.played!=actor || c.handle!=((static_cast<U>(id)<<32)|type) ||
            !open_turn(c,ordinal,round) || !find_country(c,loser) ||
            !fn<ConferenceSide>(0xeb6470)(reinterpret_cast<void*>(c.conference),&loser))
        return error("naval candidates need a current losing party and an open own bidding turn");
    const bool active=navy_feature_active();
    if (active && !navy_candidates(c,loser,rows)) return error("losing fleet directory is unavailable");
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"peace_navy_targets\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"conference_id\":" << id << ",\"conference_type\":" << type
        << ",\"archived_before\":" << ordinal << ",\"loser_index\":" << loser
        << ",\"native_feature_active\":" << (active?"true":"false") << ",\"targets\":[";
    for (std::size_t i=0;i<rows.size();++i) {
        if (i) out << ',';
        out << "{\"ship_id\":" << rows[i].id << ",\"ship_type\":" << rows[i].type
            << ",\"share_raw\":" << rows[i].share << '}';
    }
    out << "]}";
    return out.str();
}
#endif

bool state_demand_matches(U action, const StateDemand& demand, int actor) {
    if (demand.kind==StateBid::navy) {
        U vt{}, ship{};
        int category{}, bidder{}, giver{}, beneficiary{};
        std::int64_t share{};
        return read(action,vt) && vt==image+0x2a4cc30 && read(action+8,category) && category==0x30ee &&
            read(action+0x30,bidder) && bidder==actor && read(action+0x34,giver) && giver==demand.loser &&
            read(action+0x38,beneficiary) && beneficiary==actor && read(action+0x48,ship) && ship==demand.ship &&
            read(action+0x50,share) && share==demand.naval_share;
    }
    const bool puppet=demand.kind==StateBid::puppet, liberate=demand.kind==StateBid::liberate;
    const bool government=demand.kind==StateBid::government;
    U vt{};
    int category{}, bidder{}, beneficiary{}, giver{}, state{}, recipient{};
    return read(action,vt) && vt==image+(puppet?0x2a4c9f0:liberate?0x2a4c8d0:government?0x2a4cb10:0x2a4c7b0) &&
        read(action+8,category) && category==(puppet?0x30d1:liberate?0x30d0:government?0x30d2:0x30cf) &&
        read(action+0x30,bidder) && bidder==actor && read(action+0x34,giver) && giver==demand.loser &&
        read(action+0x38,beneficiary) && beneficiary==actor && read(action+0x48,state) && state==demand.state &&
        (!(puppet || liberate || government) || (read(action+0x50,recipient) && recipient==demand.recipient));
}

std::string state_demand(std::istringstream& input, bool post, StateBid mode=StateBid::take) {
    const bool mixed=mode==StateBid::mixed, multi=mixed || mode==StateBid::bundle, navy=mode==StateBid::navy;
    int date{}, played{}, expected_score{}, expected_cost{};
    std::uint32_t id{}, kind{};
    std::string extra;
    int archived{};
    std::vector<StateDemand> bids;
    if (!(input >> date >> played >> id >> kind) || date<=0 || played<=0 || !id || !kind)
        return error("invalid bidding turn identity");
    if (multi) {
        int count{};
        if (!(input >> archived >> count) || count<2 || count>24) return error("expected a 2..24 state bid bundle");
        bids.resize(static_cast<std::size_t>(count));
        std::set<int> states;
        for (auto& bid : bids) {
            if (mixed) {
                std::string type;
                if (!(input >> type)) return error("missing bundle demand type");
                if (type=="puppet") bid.kind=StateBid::puppet;
                else if (type=="liberate") bid.kind=StateBid::liberate;
#ifdef IRON_PEACE_GOVERNMENT_DEMAND
                else if (type=="government") bid.kind=StateBid::government;
#endif
                else if (type!="take") return error("unsupported bundle demand type");
            }
            if (!(input >> bid.loser >> bid.state) ||
                    (bid.kind==StateBid::liberate && !(input >> bid.recipient)) ||
                    (post && !(input >> bid.expected)) || bid.expected<0 || !states.insert(bid.state).second)
                return error("invalid or duplicate bundle state or price");
            if (bid.kind==StateBid::puppet || bid.kind==StateBid::government) bid.recipient=bid.loser;
        }
        if (post && !(input >> expected_score >> expected_cost)) return error("bundle requires a sealed price");
    } else {
        bids.resize(1);
        auto& bid=bids[0];
        bid.kind=mode;
        if (!(input >> bid.loser) || (navy ? !(input >> bid.ship_id >> bid.ship_type) : !(input >> bid.state)) ||
                (navy && post && !(input >> bid.naval_share)) ||
                (mode==StateBid::liberate && !(input >> bid.recipient)) ||
                (post && !(input >> expected_score >> expected_cost)))
            return error("invalid single-state bid payload");
        if (mode==StateBid::puppet || mode==StateBid::government) bid.recipient=bid.loser;
#ifdef IRON_PEACE_PLAYER_ROUNDS
        if (!(input >> archived)) return error("bid requires an archived round ordinal");
#endif
    }
    if (archived<0 || (input >> extra) || (post && (expected_score<0 || expected_cost<=0)) ||
            std::any_of(bids.begin(),bids.end(),[&](const auto& bid) {
                return bid.loser<=0 || bid.loser==played || (bid.kind==StateBid::navy ?
                    ((bid.ship_id==0)!=(bid.ship_type==0) || (post && (bid.naval_share<=0 || bid.naval_share>100000))) :
                    bid.state<=0);
            })) return error("invalid bid roster, price or trailing arguments");
    const auto handle = (static_cast<std::uint64_t>(id)<<32) | kind;
    Context c;
    unsigned char completed{};
    if (!context(c) || c.date!=date || c.played!=played || c.handle!=handle ||
            !read(c.conference+0xdd,completed) || completed!=0)
        return error("paused controller or active conference differs");
#ifdef IRON_PEACE_STATE_FORFEIT
    bool pending{};
    if (!awaiting_round(c.conference,played,pending) || pending)
        return error("Own submitted turn is already waiting for the conference");
#endif
#ifdef IRON_PEACE_PLAYER_ROUNDS
    PlayerRound round;
    if (!open_turn(c,archived,round)) return error("quoted own peace round is no longer open");
    const auto key=std::tuple{c.state,handle,played,static_cast<unsigned>(archived)};
#else
    const auto key=std::tuple{c.state,handle,played,2U};
#endif
    if (post && attempted.contains(key)) return error("An order was already attempted for this bidding turn");
    auto* conference=reinterpret_cast<void*>(c.conference);
    const U winner=fn<ConferenceSide>(0xea7850)(conference,&played);
    int winner_actor{}, score{};
    if (!winner || !read(winner+8,winner_actor) || winner_actor!=played ||
            !read(winner+0x4c,score) || score<0 || (post && expected_score!=score))
        return error("actor or price is not valid for this conference");
    struct Collection { U items; int capacity, count; U allocator; } owned_draft{};
    U withdrawals{}, withdrawal_parent{};
    if (!read(c.conference+0x1a0,owned_draft) || owned_draft.count!=0 || !owned_draft.allocator ||
            !read(c.conference+0x1b8,withdrawals) || !withdrawals ||
            !read(withdrawals+8,withdrawal_parent) || withdrawal_parent!=withdrawals)
        return error("candidate needs an empty engine draft and withdrawals");

    using Allocate=void* (__fastcall*)(std::size_t);
    using ConstructAction=void* (__fastcall*)(void*,const int*,const int*,void*);
    using ConstructRecipient=void* (__fastcall*)(void*,const int*,const int*,const int*,int);
    using ConstructTurn=void* (__fastcall*)(void*,const int*,const ActionSet*,void*);
    using Destroy=void (__fastcall*)(void*,unsigned);
    using Qualify=bool (__fastcall*)(void*,void*);
    using Reprice=void (__fastcall*)(void*,void*);
    using Cost=int (__fastcall*)(const ActionSet*,void*);
    using Queue=void* (__fastcall*)(void*);
    using Post=bool (__fastcall*)(void*,void*,unsigned char);
    struct Draft {
        const std::vector<StateDemand>& bids;
        std::vector<void*> actions;
        ~Draft() {
            for (std::size_t i=0;i<actions.size();++i)
                if (actions[i]) fn<Destroy>(destroy_rva(bids[i].kind))(actions[i],1);
        }
    } draft{bids,{}};
    draft.actions.reserve(bids.size());
    for (auto& bid: bids) {
        const bool puppet=bid.kind==StateBid::puppet, liberate=bid.kind==StateBid::liberate;
        const bool government=bid.kind==StateBid::government;
#ifdef IRON_PEACE_NAVY_DEMAND
        if (navy) {
            if (!navy_feature_active()) return error("the game's naval peace demand feature is not enabled in this session");
            std::vector<NavyCandidate> candidates;
            if (!navy_candidates(c,bid.loser,candidates)) return error("losing fleet directory is unavailable");
            const auto it=std::find_if(candidates.begin(),candidates.end(),[&](const auto& candidate) {
                return candidate.id==bid.ship_id && candidate.type==bid.ship_type;
            });
            if (it==candidates.end() || (post && bid.naval_share!=it->share))
                return error("original naval target or sealed fleet share changed");
            bid.ship=it->address;
            bid.naval_share=it->share;
            auto* action=fn<Allocate>(0x25a01dc)(0x58);
            if (!action) return error("naval demand allocation failed");
            draft.actions.push_back(action);
            using ConstructNavy=void* (__fastcall*)(void*,const int*,const int*,void*,std::int64_t);
            using ActorQualify=bool (__fastcall*)(void*,void*,const int*);
            fn<ConstructNavy>(0x15b4600)(action,&played,&bid.loser,reinterpret_cast<void*>(bid.ship),bid.naval_share);
            const auto address=reinterpret_cast<U>(action);
            if (!state_demand_matches(address,bid,played)) return error("native naval demand identity differs");
            if (!fn<ActorQualify>(0x15ba5d0)(action,conference,&played))
                return error("normal naval demand rejected by the conference");
            fn<Reprice>(0x15bb1b0)(action,conference);
            if (!read(address+0x40,bid.cost) || bid.cost<0) return error("naval demand price unavailable");
            continue;
        }
#endif
        const auto selected=owned_state(c,bid.loser,bid.state);
        if (!selected || !fn<ConferenceSide>(0xeb6470)(conference,&bid.loser))
            return error("bid must reference a real state owned by its losing participant");
        if (liberate && !liberation_eligible(c,bid,selected))
            return error("liberation requires the core of an eligible unrepresented country");
        if (puppet) {
            // Original same-country puppet candidate branch 0x14f3070.
            const U country=find_country(c,bid.loser);
            U diplomacy{};
            if (!country || !read(country+0xf88,diplomacy) || !diplomacy ||
                    fn<bool (__fastcall*)(void*)>(0xda4cd0)(reinterpret_cast<void*>(diplomacy)) ||
                    fn<bool (__fastcall*)(void*)>(0xa26120)(reinterpret_cast<void*>(selected)))
                return error("normal candidate does not allow the losing country and state for a puppet");
        }
        auto* action=fn<Allocate>(0x25a01dc)(puppet?0x60:(liberate || government)?0x58:0x50);
        if (!action) return error("state demand allocation failed");
        draft.actions.push_back(action);
        if (puppet || liberate || government)
            fn<ConstructRecipient>(puppet?0x15b4530:liberate?0x15b43a0:0x15b4350)(action,&played,&bid.loser,&bid.recipient,bid.state);
        else
            fn<ConstructAction>(0x15b46d0)(action,&played,&bid.loser,reinterpret_cast<void*>(selected));
        auto address=reinterpret_cast<U>(action);
        if (!state_demand_matches(address,bid,played))
            return error("native state demand identity differs");
        // Government template sets the losing/affected nation to the same tag
        // (normal candidate 0x14f276f). Its native qualifier also needs the winner.
        using ActorQualify=bool (__fastcall*)(void*,void*,const int*);
        const bool qualified=government ? fn<ActorQualify>(0x15ba130)(action,conference,&played) :
                                         fn<Qualify>(0x15ba680)(action,conference);
        if (!qualified) return error("normal state demand rejected by loser-state eligibility");
        fn<Reprice>(0x15bb1b0)(action,conference);
        if (!read(address+0x40,bid.cost) || bid.cost<0 || (multi && post && bid.expected!=bid.cost))
            return error("a confirmed individual price changed");
    }
    const auto count=static_cast<int>(draft.actions.size());
    ActionSet proposal{draft.actions.data(),count,count,owned_draft.allocator};
    const int cost=fn<Cost>(0x1a8d6d0)(&proposal,conference);
    if (cost<=0 || (post && cost!=expected_cost)) return error("positive price unavailable or confirmed quote changed");
    void* command=fn<Allocate>(0x25a01dc)(0x38);
    if (!command) return error("EndTurn command allocation failed");
    fn<ConstructTurn>(0x1ed1da0)(command,&played,&proposal,reinterpret_cast<void*>(c.conference+0x1b8));
    const U adr=reinterpret_cast<U>(command);
    U vt{}, turn{}, clone_list{};
    int copied{}, command_actor{};
    bool bound=read(adr,vt) && vt==image+0x2afc8c0 && read(adr+0x28,command_actor) && command_actor==played &&
        read(adr+0x30,turn) && turn && read(turn,vt) && vt==image+0x29eaec0 &&
        read(turn+0x1c,copied) && copied==count && read(turn+0x10,clone_list) && clone_list;
    if (bound) {
        for (std::size_t i=0; i<bids.size(); ++i) {
            U clone{};
            int price{};
            if (!read(clone_list+sizeof(U)*i,clone) || !clone) {
                bound=false;
                break;
            }
            auto original=std::find(draft.actions.begin(),draft.actions.end(),reinterpret_cast<void*>(clone));
            if (original!=draft.actions.end()) {
                *original=nullptr;  // The command owns this pointer even on a rejected binding.
                bound=false;
            }
            if (!state_demand_matches(clone,bids[i],played) || !read(clone+0x40,price) || price!=bids[i].cost)
                bound=false;
        }
    }
    if (!bound) {
        fn<Destroy>(0x1ed1e80)(command,1);
        return error("normal EndTurn did not bind the quoted state demands");
    }
    const bool can=fn<Qualify>(0x1ed2590)(command,nullptr);
    bool posted=false, accepted=false;
    if (post && can && cost<=score) {
        Context now;
#ifdef IRON_PEACE_PLAYER_ROUNDS
        PlayerRound fresh;
#endif
        if (context(now) && now.date==date && now.played==played && now.handle==handle &&
                now.conference==c.conference && read(now.conference+0xdd,completed) && completed==0
#ifdef IRON_PEACE_PLAYER_ROUNDS
                && open_turn(now,archived,fresh) && fresh.score==expected_score
#endif
                ) {
            const auto queue=fn<Queue>(0xb8e400)(reinterpret_cast<void*>(now.idler));
            if (queue) {
                attempted.insert(key);
                posted=true;
                accepted=fn<Post>(0x22c4250)(queue,command,0);
            }
        }
    }
    if (!posted) fn<Destroy>(0x1ed1e80)(command,1);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\""
        << (mixed?"peace_mixed_bundle":multi?"peace_state_bundle":mode==StateBid::puppet?"peace_puppet_state":
           mode==StateBid::liberate?"peace_liberate_state":mode==StateBid::government?"peace_government":
           navy?"peace_navy_demand":"peace_state_demand")
        << "\",\"date_raw\":" << date << ",\"played_index\":" << played
        << ",\"conference_id\":" << id << ",\"conference_type\":" << kind << ",\"score\":" << score;
    if (multi) {
        out << ",\"demands\":[";
        for (std::size_t i=0; i<bids.size(); ++i) {
            if (i) out << ',';
            const auto& bid=bids[i];
            out << "{\"loser_index\":" << bid.loser << ",\"state_id\":" << bid.state << ",\"cost\":" << bid.cost;
            if (mixed) {
                out << ",\"kind\":\"" << demand_name(bid.kind) << '"';
                if (bid.kind!=StateBid::take) out << ",\"recipient_index\":" << bid.recipient;
            }
            out << '}';
        }
        out << ']';
    } else if (navy) {
        out << ",\"loser_index\":" << bids[0].loser << ",\"ship_id\":" << bids[0].ship_id
            << ",\"ship_type\":" << bids[0].ship_type << ",\"share_raw\":" << bids[0].naval_share;
    } else {
        out << ",\"loser_index\":" << bids[0].loser << ",\"state_id\":" << bids[0].state;
        if (mode==StateBid::puppet) out << ",\"subject_index\":" << bids[0].recipient;
        if (mode==StateBid::liberate || mode==StateBid::government) out << ",\"recipient_index\":" << bids[0].recipient;
    }
#ifdef IRON_PEACE_PLAYER_ROUNDS
    out << ",\"archived_before\":" << archived;
#endif
    out << ",\"cost\":" << cost << ",\"can_execute\":" << (can?"true":"false")
        << ",\"posted\":" << (posted?"true":"false") << ",\"queue_accepted\":"
        << (accepted?"true":"false") << ",\"effect_verified\":false}";
    return out.str();
}
#endif

std::string execute(std::string_view payload) {
    if (payload == "status")
        return std::string("{\"ok\":true,\"operation\":\"") + operation + "\",\"abi_ready\":true,"
#ifdef IRON_PEACE_PLAYER_ROUNDS
               "\"ready\":false,\"normal_done_command\":true,\"normal_pass_command\":true,\"player_round_guard\":true,\"bundled_state_demand\":true"
#ifdef IRON_PEACE_PUPPET_DEMAND
               ",\"puppet_state_demand\":true"
#endif
#ifdef IRON_PEACE_LIBERATE_DEMAND
               ",\"liberate_state_demand\":true"
#endif
#ifdef IRON_PEACE_GOVERNMENT_DEMAND
               ",\"force_government_demand\":true"
#endif
#ifdef IRON_PEACE_NAVY_DEMAND
               ",\"navy_demand_probe\":true"
#endif
#if defined(IRON_PEACE_PUPPET_DEMAND) && defined(IRON_PEACE_LIBERATE_DEMAND)
               ",\"mixed_state_demands\":true"
#endif
               "}";
#else
               "\"ready\":false,\"normal_done_command\":true,\"normal_pass_command\":true,\"requires_single_conference\":true}";
#endif
    std::istringstream input{std::string(payload)};
    std::string action, extra;
    input >> action;
#ifdef IRON_PEACE_PLAYER_ROUNDS
    if (action == "round_view") return read_round(input);
    if (action == "quote_states" || action == "bid_states")
        return state_demand(input,action=="bid_states",StateBid::bundle);
#if defined(IRON_PEACE_PUPPET_DEMAND) && defined(IRON_PEACE_LIBERATE_DEMAND)
    if (action == "quote_demands" || action == "bid_demands")
        return state_demand(input,action=="bid_demands",StateBid::mixed);
#endif
#ifdef IRON_PEACE_PUPPET_DEMAND
    if (action == "quote_puppet_state" || action == "bid_puppet_state")
        return state_demand(input,action=="bid_puppet_state",StateBid::puppet);
#endif
#ifdef IRON_PEACE_LIBERATE_DEMAND
    if (action == "liberation_targets") return liberation_targets(input);
    if (action == "quote_liberate_state" || action == "bid_liberate_state")
        return state_demand(input,action=="bid_liberate_state",StateBid::liberate);
#endif
#ifdef IRON_PEACE_GOVERNMENT_DEMAND
    if (action == "quote_government" || action == "bid_government")
        return state_demand(input,action=="bid_government",StateBid::government);
#endif
#ifdef IRON_PEACE_NAVY_DEMAND
    if (action == "navy_targets") return navy_targets(input);
    if (action == "quote_navy" || action == "bid_navy")
        return state_demand(input,action=="bid_navy",StateBid::navy);
#endif
#endif
#ifdef IRON_PEACE_STATE_FORFEIT
    if (action == "probe_forfeit_state" || action == "forfeit_state")
        return contested_state(input, action == "forfeit_state");
#endif
#ifdef IRON_PEACE_STATE_DEMAND
    if (action == "quote_state" || action == "bid_state")
        return state_demand(input, action == "bid_state");
#endif
    int date{}, played{};
    std::uint32_t id{}, kind{};
#ifdef IRON_PEACE_PLAYER_ROUNDS
    int archived{};
#endif
    if (!(input >> date >> played >> id >> kind) ||
#ifdef IRON_PEACE_PLAYER_ROUNDS
            !(input >> archived) || archived<0 ||
#endif
            (input >> extra) ||
            (action != "build_done" && action != "done" && action != "build_pass" && action != "pass") ||
            date <= 0 || played <= 0 || !id || !kind)
        return error("expected build_done/done/build_pass/pass DATE PLAYED_INDEX CONFERENCE_ID CONFERENCE_TYPE");
    const auto handle = (static_cast<std::uint64_t>(id) << 32) | kind;
    Context c;
    if (!context(c) || c.date != date || c.played != played || c.handle != handle)
        return error("paused controller or single active conference differs");
    const bool done = action == "done" || action == "build_done";
#ifdef IRON_PEACE_PLAYER_ROUNDS
    PlayerRound round;
    if (!open_turn(c,archived,round)) return error("quoted own peace round is no longer open");
    const auto key = std::tuple{c.state, handle, played, static_cast<unsigned>(archived)};
#else
    const auto key = std::tuple{c.state, handle, played, done ? 1U : 0U};
#endif
    const bool post = action == "done" || action == "pass";
    if (post && attempted.contains(key))
        return error("An order was already attempted for this bidding turn");

    using Allocate = void* (__fastcall*)(std::size_t);
    using Construct = void* (__fastcall*)(void*, const int*);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Queue = void* (__fastcall*)(void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    void* cmd = fn<Allocate>(0x25a01dc)(0x30);
    if (!cmd) return error("normal command allocation failed");
    fn<Construct>(done ? 0x1ed1d70 : 0x1ed1e50)(cmd, &played);
    auto address = reinterpret_cast<U>(cmd);
    U vt{};
    int actor{};
    if (!read(address, vt) || vt != image + (done ? 0x2afc800 : 0x2afc740) ||
            !read(address + 0x28, actor) || actor != played) {
        fn<Destroy>(0x244930)(cmd, 1);
        return error("normal peace command construction failed validation");
    }
    const bool can = fn<Can>(done ? 0x1ed23a0 : 0x1ed2a00)(cmd, nullptr);
    bool accepted = false;
    if (post && can) {
        Context fresh;
#ifdef IRON_PEACE_PLAYER_ROUNDS
        PlayerRound checked;
#endif
        if (!context(fresh) || fresh.conference != c.conference || fresh.handle != handle ||
                fresh.played != played || fresh.date != date
#ifdef IRON_PEACE_PLAYER_ROUNDS
                || !open_turn(fresh,archived,checked) || checked.score!=round.score
#endif
                ) {
            fn<Destroy>(0x244930)(cmd, 1);
            return error("conference changed before Post");
        }
        const auto queue = fn<Queue>(0xb8e400)(reinterpret_cast<void*>(fresh.idler));
        if (!queue) {
            fn<Destroy>(0x244930)(cmd, 1);
            return error("normal command queue is unavailable");
        }
        attempted.insert(key);
        // The normal queue owns the command on success and rejection.
        accepted = fn<Post>(0x22c4250)(queue, cmd, 0);
    } else {
        fn<Destroy>(0x244930)(cmd, 1);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"peace_" << (done ? "done" : "pass") << "_command\",\"date_raw\":" << date
        << ",\"played_index\":" << played << ",\"conference_id\":" << id << ",\"conference_type\":" << kind
#ifdef IRON_PEACE_PLAYER_ROUNDS
        << ",\"archived_before\":" << archived << ",\"score\":" << round.score
#endif
        << ",\"constructed\":true,\"can_execute\":" << (can ? "true" : "false")
        << ",\"posted\":" << (post && can ? "true" : "false") << ",\"queue_accepted\":"
        << (accepted ? "true" : "false") << ",\"effect_verified\":false}";
    return out.str();
}

const char* __cdecl callback(U base, const char* payload) {
    static thread_local std::string result;
    result = base == image ? execute(payload) : error("image base mismatch");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<U>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != game_hash) return 12;
    if (!pin(image, 0x1ed1e50, "488d05e9a8c200c64108004533c0c7410cffffffff4c8941") ||
        !pin(image, 0x1ed2a00, "48895c2408574883ec30488bda488bf9e8cbf4ffff4885c0") ||
        !pin(image, 0x1ed1d70, "488d0589aac200c64108004533c0c7410cffffffff4c8941") ||
        !pin(image, 0x1ed23a0, "48895c2408574883ec30488bda488bf9e82bfbffff4885c0") ||
        !pin(image, 0x1ed1ee0, "40534883ec30803d24d77b01000f84dd000000803d36b250") ||
        !pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9488901f6c201740a") ||
        !pin(image, 0x1e05f0, "488d81e0040000c3cccccccccccccccc48895c2410488974") ||
        !pin(image, 0xc128a0, "837914000f95c0c3cccccccccccccccc40534883ec208379") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccccccccccc") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
        !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348")) return 13;
    #ifdef IRON_PEACE_STATE_DEMAND
    if (!pin(image, 0xea7850, "48895c240848896c24104889742418574883ec20488bb9f8") ||
        !pin(image, 0xeb6470, "e90b0fffffcccccccccccccccccccccc8b81c00100000381") ||
        !pin(image, 0x15b46d0, "48895c2408574883ec20418b5958488bf94d8bc84c8bc2ba") ||
        !pin(image, 0x15ba680, "48895c2410574883ec30488bc2488bf9488d5134488bc8e8") ||
        !pin(image, 0x15bb1b0, "48895c24104889742420574883ec30488b01488bfa488bf1") ||
        !pin(image, 0x1a8d6d0, "4053554154415641574883ec30488b194533e44863410c4c") ||
        !pin(image, 0x15b4910, "48895c2408574883ec208bda488bf9e86c2bd9fef6c30174") ||
        !pin(image, 0x1ed1da0, "48895c241848896c242048894c2408565741564883ec2049") ||
        !pin(image, 0x1ed1e80, "48895c2408574883ec20488d052faac200488bd94889018b") ||
        !pin(image, 0x1ed2590, "48895c240848897424105557415441564157488bec4883ec")) return 14;
#endif
#ifdef IRON_PEACE_STATE_FORFEIT
    if (!pin(image, 0xea76a0, "48895c240848896c24104889742418574154415541564157") ||
        !pin(image, 0x15bb170, "c7413c04000000c3")) return 15;
#endif
#ifdef IRON_PEACE_PLAYER_ROUNDS
    if (!pin(image,0xec1970,"48895c24105556574154415541564157488bec4883ec404c")) return 16;
#endif
#ifdef IRON_PEACE_PUPPET_DEMAND
    if (!pin(image,0xda4cd0,"48895c241848894c240855565741544155415641574883ec") ||
        !pin(image,0x15b4530,"48895c2408574883ec20498bd9488bf94d8bc84c8bc2bad1") ||
        !pin(image,0x15b48d0,"48895c2408574883ec208bda488bf9e8ac2bd9fef6c30174") ||
        !pin(image,0xa26120,"488b41300fb6805c010000c3")) return 17;
#endif
#ifdef IRON_PEACE_LIBERATE_DEMAND
    if (!pin(image,0x15b43a0,"48895c2408574883ec20498bf9488bd94d8bc84c8bc2bad0") ||
        !pin(image,0x15b4850,"48895c2408574883ec208bda488bf9e82c2cd9fef6c30174") ||
        !pin(image,0xa26120,"488b41300fb6805c010000c3") ||
        !pin(image,0xc08170,"40534883ec3048833d32557d0200488bd9") ||
        !pin(image,0x1bd5a0,"48895c2408488974241048897c241841564883ec2033db4c")) return 18;
#endif
#ifdef IRON_PEACE_GOVERNMENT_DEMAND
    if (!pin(image,0x15b4350,"48895c2408574883ec20498bf9488bd94d8bc84c8bc2ba") ||
        !pin(image,0x15ba130,"48895c240848896c2410565741564883ec30488bd94d8b") ||
        !pin(image,0x15b4850,"48895c2408574883ec208bda488bf9e82c2cd9fef6c30174")) return 19;
#endif
#ifdef IRON_PEACE_NAVY_DEMAND
    if (!pin(image,0x733400,"488974241848897c242041564883ec20488bb978020000") ||
        !pin(image,0x1095dc0,"4863512c85d27435488b49204c8bc2488b41084c8b097e") ||
        !pin(image,0x2572f40,"4c8b094c8bd24183f805770ab905000000412bc87507b8") ||
        !pin(image,0x15b4600,"48895c241048894c2408574883ec40498bd9488bf94d8b") ||
        !pin(image,0x15ba5d0,"48895c24084889742410574883ec20488bca498bf0498b") ||
        !pin(image,0x1b7950,"4883ec3883f93a0f874f0100004863c1488d159986e4ff") ||
        !pin(image,0x15b4850,"48895c2408574883ec208bda488bf9e82c2cd9fef6c30174")) return 20;
#endif
    return add(operation, callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
