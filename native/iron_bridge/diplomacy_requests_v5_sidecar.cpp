#define IRON_DIPLOMACY_REQUESTS_VERSION 5
#define IRON_DIPLOMACY_REQUESTS_OPERATION "native_diplomacy_requests_v5"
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
#include "bridge_api.h"
#include "command_diplomacy_requests.hpp"
#include "sidecar_pins.hpp"

#ifndef IRON_DIPLOMACY_REQUESTS_OPERATION
#define IRON_DIPLOMACY_REQUESTS_OPERATION "native_diplomacy_requests_exp_v1"
#endif

namespace {
using Address = std::uintptr_t;
constexpr char hash_pin[] = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
constexpr Address kCountryVtable = 0x2864730;
constexpr Address kDiplomacyVtable = 0x29de5e8;
constexpr Address kWarRelationVtable = 0x29dcc08;
constexpr Address kMilitaryAccessRelationVtable = 0x29dcd88;
constexpr Address kIncomingManagerVtable = 0x2a4c108;
constexpr Address kIncomingRequestVtable = 0x2aaf838;
constexpr Address kMilitaryAccessActionVtable = 0x2a08060;
constexpr Address kDiplomaticActionCommandVtable = 0x2a073c8;
constexpr Address kIncomingActionCommandVtable = 0x2a135d8;
constexpr Address kIdlerVtable = 0x29e58d8;
constexpr int kAskMilitaryAccess = iron::diplomacy_requests::kAskMilitaryAccess;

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

iron::diplomacy_requests::AttemptGate attempts;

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

bool count_relations(Address diplomacy_object, int actor, int recipient,
                     int& access_matches, int& war_matches) {
    PointerVector vector{};
    std::vector<Address> entries;
    if (!pointer_vector(diplomacy_object, 0x20, vector) || !pointer_entries(vector, entries)) return false;
    for (const Address relation : entries) {
        Address vtable{};
        if (!read(relation, vtable)) return false;
        if (vtable != runtime.image + kMilitaryAccessRelationVtable &&
            vtable != runtime.image + kWarRelationVtable) continue;
        int first{}, second{};
        if (!read(relation + 0x10, first) || !read(relation + 0x14, second)) return false;
        if (!((first == actor && second == recipient) || (first == recipient && second == actor))) continue;
        if (vtable == runtime.image + kMilitaryAccessRelationVtable &&
            first == actor && second == recipient) ++access_matches;
        if (vtable == runtime.image + kWarRelationVtable) ++war_matches;
    }
    return true;
}

bool read_pair(void* opaque, std::string_view actor_tag, std::string_view recipient_tag,
               iron::diplomacy_requests::PairSnapshot& out) {
    if (opaque != &runtime) return false;
    out = {};
    runtime.actor_country = runtime.recipient_country = 0;
    runtime.actor = runtime.recipient = 0;
    Address actor_diplomacy{}, recipient_diplomacy{};
    if (!capture_global_context() || !lookup_country(actor_tag, runtime.actor, runtime.actor_country) ||
        !lookup_country(recipient_tag, runtime.recipient, runtime.recipient_country) ||
        !diplomacy(runtime.actor_country, actor_diplomacy) ||
        !diplomacy(runtime.recipient_country, recipient_diplomacy)) return false;
    int actor_war{}, recipient_war{};
    if (!count_relations(actor_diplomacy, runtime.actor, runtime.recipient,
                         out.actor_relation_matches, actor_war) ||
        !count_relations(recipient_diplomacy, runtime.recipient, runtime.actor,
                         out.recipient_relation_matches, recipient_war)) return false;
    out.paused = runtime.paused != 0;
    out.date_raw = runtime.date_raw;
    out.played = runtime.played;
    out.actor = runtime.actor;
    out.recipient = runtime.recipient;
    out.at_war = actor_war != 0 || recipient_war != 0;
    out.active_military_access = out.actor_relation_matches == 1;
    return true;
}

// Sender-result inspection never resolves the recipient's diplomacy manager or inbox.
bool read_sender_pair(void* opaque, std::string_view actor_tag, std::string_view recipient_tag,
                      iron::diplomacy_requests::PairSnapshot& out) {
    if (opaque != &runtime) return false;
    out = {};
    Address own_diplomacy{};
    if (!capture_global_context() || !lookup_country(actor_tag, runtime.actor, runtime.actor_country) ||
        runtime.played != runtime.actor ||
        !lookup_country(recipient_tag, runtime.recipient, runtime.recipient_country) ||
        !diplomacy(runtime.actor_country, own_diplomacy)) return false;
    int war{};
    if (!count_relations(own_diplomacy, runtime.actor, runtime.recipient, out.actor_relation_matches, war))
        return false;
    out.paused = runtime.paused != 0;
    out.date_raw = runtime.date_raw;
    out.played = runtime.played;
    out.actor = runtime.actor;
    out.recipient = runtime.recipient;
    out.at_war = war != 0;
    out.active_military_access = out.actor_relation_matches == 1;
    return true;
}

bool country_tag_for_index(int index, std::string& tag) {
    tag.clear();
    Address database{}, strings{};
    int count{};
    NativeString literal{};
    // CTag::literal accessor c084f0 -> 763f30, not CCountry's localized display name.
    if (index <= 0 || !read(runtime.image + 0x33df288, database) || !database ||
        !read(database, strings) || !strings || !read(database + 0xc, count) ||
        index >= count || count > 10000 ||
        !read(strings + static_cast<Address>(index) * 0x20, literal) ||
        literal.size != 3 || literal.capacity != 15) return false;
    const std::string candidate(literal.inline_data, 3);
    if (candidate.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") != candidate.npos) return false;
    int roundtrip{};
    Address verified{};
    if (!lookup_country(candidate, roundtrip, verified) || roundtrip != index) return false;
    tag = candidate;
    return true;
}

bool country_identity(void* opaque, std::string_view requested,
                      iron::diplomacy_requests::CountryIdentity& out) {
    if (opaque != &runtime || !capture_global_context()) return false;
    Address country{};
    out = {};
    if (!lookup_country(requested, out.index, country)) return false;
    out.paused = runtime.paused != 0;
    out.date_raw = runtime.date_raw;
    country_tag_for_index(out.index, out.tag);
    return true;
}

bool read_inbox(void* opaque, std::string_view recipient_tag,
                iron::diplomacy_requests::InboxSnapshot& out) {
    if (opaque != &runtime) return false;
    runtime.recipient_country = runtime.incoming_manager = 0;
    runtime.recipient = 0;
    if (!capture_global_context() || !lookup_country(recipient_tag, runtime.recipient,
                                                      runtime.recipient_country)) return false;
    Address manager_vtable{};
    int manager_owner{};
    if (!read(runtime.recipient_country + 0xff8, runtime.incoming_manager) ||
        !runtime.incoming_manager || !read(runtime.incoming_manager, manager_vtable) ||
        manager_vtable != runtime.image + kIncomingManagerVtable ||
        !read(runtime.incoming_manager + 0x20, manager_owner) || manager_owner != runtime.recipient ||
        runtime.played != runtime.recipient) return false;
    PointerVector vector{};
    std::vector<Address> wrappers;
    if (!pointer_vector(runtime.incoming_manager, 8, vector) || !pointer_entries(vector, wrappers)) return false;

    out = {};
    out.paused = runtime.paused != 0;
    out.date_raw = runtime.date_raw;
    out.played = runtime.played;
    out.recipient = runtime.recipient;
    out.native_count = vector.count;
    for (std::size_t i = 0; i < wrappers.size(); ++i) {
        const Address wrapper = wrappers[i];
        if (!wrapper || std::find(wrappers.begin(), wrappers.begin() + static_cast<std::ptrdiff_t>(i), wrapper) !=
                            wrappers.begin() + static_cast<std::ptrdiff_t>(i)) return false;
        Address wrapper_vtable{}, action{}, action_vtable{}, handle_key{};
        if (!read(wrapper, wrapper_vtable) || wrapper_vtable != runtime.image + kIncomingRequestVtable ||
            !read(wrapper + 8, handle_key) || !handle_key || !read(wrapper + 0x18, action) || !action)
            return false;
        if (!read(action, action_vtable)) return false;
        int token{};
        if (action_vtable != runtime.image + kMilitaryAccessActionVtable ||
            !read(action + 8, token) || token != kAskMilitaryAccess) {
            ++out.unqualified_count;
            continue;
        }
        int actor{}, recipient{}, action_date{};
        if (!read(action + 0x14, actor) || !read(action + 0x1c, recipient) ||
            !read(action + 0x30, action_date)) return false;
        if (actor <= 0 || recipient != runtime.recipient) {
            ++out.unqualified_count;
            continue;
        }
        out.requests.push_back({static_cast<std::uint64_t>(wrapper),
                                static_cast<std::uint64_t>(action), actor, recipient,
                                token, action_date, {}, {}});
        auto& row = out.requests.back();
        country_tag_for_index(actor, row.actor_tag);
        country_tag_for_index(recipient, row.recipient_tag);
    }
    return true;
}

bool same_pair(const iron::diplomacy_requests::PairSnapshot& a,
               const iron::diplomacy_requests::PairSnapshot& b) {
    return a.paused && b.paused && a.date_raw == b.date_raw && a.played == b.played &&
        a.actor == b.actor && a.recipient == b.recipient && !b.at_war &&
        !b.active_military_access && b.actor_relation_matches == 0;
}

bool incoming_ui_path(Address action, bool accept, unsigned char& response_mode) {
    Address vtable{};
    int handled_status{};
    if (!read(action, vtable) || vtable != runtime.image + kMilitaryAccessActionVtable ||
        !read(action + 0x68, handled_status) || handled_status != 0) return false;
    using ActionCheck = bool (__fastcall*)(void*);
    const bool displayable = reinterpret_cast<ActionCheck>(runtime.image + 0x11c92f0)(
        reinterpret_cast<void*>(action));
    if (!displayable) return false;
    const bool class_forces_reject = reinterpret_cast<ActionCheck>(runtime.image + 0x11d530)(
        reinterpret_cast<void*>(action));
    const bool context_forces_reject = !class_forces_reject &&
        reinterpret_cast<ActionCheck>(runtime.image + 0xb8a120)(reinterpret_cast<void*>(action));
    response_mode = context_forces_reject ? 1 : 0;
    const bool ordinary_action_eligible = reinterpret_cast<ActionCheck>(runtime.image + 0x11c22b0)(
        reinterpret_cast<void*>(action));
    return ordinary_action_eligible && (class_forces_reject || context_forces_reject ? !accept : true);
}

bool access_action(void* opaque, std::string_view actor_tag, std::string_view recipient_tag, bool post,
                   iron::diplomacy_requests::ActionResult& result) {
    iron::diplomacy_requests::PairSnapshot before{};
    if (opaque != &runtime || !read_pair(opaque, actor_tag, recipient_tag, before) ||
        !before.paused || before.played != before.actor ||
        before.at_war || before.active_military_access || before.actor_relation_matches != 0) return false;

    using Allocate = void* (__fastcall*)(std::size_t);
    using ActionCtor = void* (__fastcall*)(void*, const void*, const void*, const ActionDate*);
    using CommandCtor = void* (__fastcall*)(void*, void*);
    using CanExecute = bool (__fastcall*)(void*, void*);
    using ActionEligible = bool (__fastcall*)(void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    using Destroy = void* (__fastcall*)(void*, unsigned int);
    const auto allocate = reinterpret_cast<Allocate>(runtime.image + 0x25a01dc);
    const auto destroy_action = reinterpret_cast<Destroy>(runtime.image + 0x1183a00);
    const auto destroy_command = reinterpret_cast<Destroy>(runtime.image + 0x1183a40);

    ActionDate date{runtime.image + 0x27963d0, before.date_raw, 0, runtime.image + 0x2796400};
    const Address original_actor_country = runtime.actor_country;
    const Address original_recipient_country = runtime.recipient_country;
    auto action = allocate(0x78);
    if (!action) return false;
    reinterpret_cast<ActionCtor>(runtime.image + 0x1181a30)(action,
        reinterpret_cast<void*>(runtime.actor_country + 8),
        reinterpret_cast<void*>(runtime.recipient_country + 8), &date);
    result.action_verified = pointer_is(reinterpret_cast<Address>(action),
        runtime.image + kMilitaryAccessActionVtable);
    int token{}, from{}, from_copy{}, to{}, to_copy{}, action_date{};
    result.action_verified = result.action_verified &&
        read(reinterpret_cast<Address>(action) + 8, token) && token == kAskMilitaryAccess &&
        read(reinterpret_cast<Address>(action) + 0x14, from) && from == before.actor &&
        read(reinterpret_cast<Address>(action) + 0x18, from_copy) && from_copy == before.actor &&
        read(reinterpret_cast<Address>(action) + 0x1c, to) && to == before.recipient &&
        read(reinterpret_cast<Address>(action) + 0x20, to_copy) && to_copy == before.recipient &&
        read(reinterpret_cast<Address>(action) + 0x30, action_date) && action_date == before.date_raw;
    if (!result.action_verified) { destroy_action(action, 1); return false; }
    result.normal_ui_available = reinterpret_cast<ActionEligible>(runtime.image + 0x11c35c0)(action);

    auto command = allocate(0x30);
    if (!command) { destroy_action(action, 1); return false; }
    reinterpret_cast<CommandCtor>(runtime.image + 0x1180ee0)(command, action);
    Address attached{};
    result.command_constructed = pointer_is(reinterpret_cast<Address>(command),
        runtime.image + kDiplomaticActionCommandVtable) &&
        read(reinterpret_cast<Address>(command) + 0x28, attached) &&
        attached == reinterpret_cast<Address>(action);
    if (!result.command_constructed) { destroy_command(command, 1); return false; }
    result.can_execute = reinterpret_cast<CanExecute>(runtime.image + 0x11c2420)(command, nullptr);

    if (!post) { destroy_command(command, 1); return true; }
    iron::diplomacy_requests::PairSnapshot fresh{};
    if (!read_pair(opaque, actor_tag, recipient_tag, fresh) || !same_pair(before, fresh) ||
        runtime.actor_country != original_actor_country ||
        runtime.recipient_country != original_recipient_country) {
        destroy_command(command, 1);
        result.normal_ui_available = false;
        result.can_execute = false;
        return true;
    }
    result.normal_ui_available = result.normal_ui_available &&
        reinterpret_cast<ActionEligible>(runtime.image + 0x11c35c0)(action);
    result.can_execute = result.can_execute &&
        reinterpret_cast<CanExecute>(runtime.image + 0x11c2420)(command, nullptr);
    if (!result.normal_ui_available || !result.can_execute) {
        destroy_command(command, 1);
        return true;
    }
    const auto post_native = reinterpret_cast<Post>(runtime.image + 0x22c4250);
    result.accepted = post_native(reinterpret_cast<void*>(runtime.queue), command, 0);
    return true;
}

// Only a freshly constructed action is assigned the accepted status. The real
// inbox action is never changed or attached to an owned probe command.
bool followup_preflight(const iron::diplomacy_requests::IncomingRequest& expected,
                        iron::diplomacy_requests::ActionResult& result) {
    result.followup_checked = true;
    Address table{}, actor_country{}, recipient_country{};
    int count{}, actor_index{}, recipient_index{};
    if (!read(runtime.state + 0x310, table) || !table ||
        !read(runtime.state + 0x31c, count) || count <= expected.actor ||
        count <= expected.recipient || count > 10000 ||
        !read(table + static_cast<Address>(expected.actor) * 8, actor_country) ||
        !read(table + static_cast<Address>(expected.recipient) * 8, recipient_country) ||
        !pointer_is(actor_country, runtime.image + kCountryVtable) ||
        !pointer_is(recipient_country, runtime.image + kCountryVtable) ||
        !read(actor_country + 8, actor_index) || actor_index != expected.actor ||
        !read(recipient_country + 8, recipient_index) || recipient_index != expected.recipient)
        return false;
    using Allocate = void* (__fastcall*)(std::size_t);
    using ActionCtor = void* (__fastcall*)(void*, const void*, const void*, ActionDate*);
    using CommandCtor = void* (__fastcall*)(void*, void*);
    using CanExecute = bool (__fastcall*)(void*, void*);
    using Eligible = bool (__fastcall*)(void*);
    using Destroy = void* (__fastcall*)(void*, unsigned int);
    const auto allocate = reinterpret_cast<Allocate>(runtime.image + 0x25a01dc);
    const auto destroy_action = reinterpret_cast<Destroy>(runtime.image + 0x1183a00);
    const auto destroy_command = reinterpret_cast<Destroy>(runtime.image + 0x1183a40);
    auto candidate = allocate(0x78);
    if (!candidate) return false;
    ActionDate date{runtime.image + 0x27963d0, expected.action_date_raw, 0,
                    runtime.image + 0x2796400};
    reinterpret_cast<ActionCtor>(runtime.image + 0x1181a30)(candidate,
        reinterpret_cast<void*>(actor_country + 8), reinterpret_cast<void*>(recipient_country + 8), &date);
    const Address action = reinterpret_cast<Address>(candidate);
    int type{}, from{}, from_copy{}, to{}, to_copy{}, raw_date{}, status{};
    unsigned char normal{};
    result.followup_action_verified = pointer_is(action, runtime.image + kMilitaryAccessActionVtable) &&
        read(action + 8, type) && type == expected.action_type &&
        read(action + 0x14, from) && from == expected.actor &&
        read(action + 0x18, from_copy) && from_copy == expected.actor &&
        read(action + 0x1c, to) && to == expected.recipient &&
        read(action + 0x20, to_copy) && to_copy == expected.recipient &&
        read(action + 0x30, raw_date) && raw_date == expected.action_date_raw &&
        read(action + 0x68, status) && status == 0 &&
        read(action + 0x72, normal) && normal == 1;
    if (!result.followup_action_verified) { destroy_action(candidate, 1); return false; }
    // 0x15afc45 writes 2 for acceptance; 0x1189a89 enables the effect branch.
    const int accepted_status = 2;
    std::memcpy(reinterpret_cast<void*>(action + 0x68), &accepted_status, sizeof(accepted_status));
    result.followup_action_eligible = reinterpret_cast<Eligible>(runtime.image + 0x11c22b0)(candidate);
    auto command = allocate(0x30);
    if (!command) { destroy_action(candidate, 1); return false; }
    reinterpret_cast<CommandCtor>(runtime.image + 0x1180ee0)(command, candidate);
    Address attached{};
    result.followup_command_constructed = pointer_is(reinterpret_cast<Address>(command),
        runtime.image + kDiplomaticActionCommandVtable) &&
        read(reinterpret_cast<Address>(command) + 0x28, attached) && attached == action;
    if (result.followup_command_constructed)
        result.followup_can_execute = reinterpret_cast<CanExecute>(runtime.image + 0x11c2420)(command, nullptr);
    // This command owns only our new candidate. Its normal destructor frees both.
    destroy_command(command, 1);
    return result.followup_command_constructed;
}

bool answer_request(void* opaque, std::string_view recipient_tag,
                    const iron::diplomacy_requests::IncomingRequest& expected,
                    bool accept, bool post,
                    iron::diplomacy_requests::ActionResult& result) {
    iron::diplomacy_requests::InboxSnapshot current{};
    if (opaque != &runtime || !read_inbox(opaque, recipient_tag, current) ||
        !current.paused || current.played != current.recipient)
        return false;
    const auto match = std::find_if(current.requests.begin(), current.requests.end(), [&](const auto& row) {
        return row.incoming_handle == expected.incoming_handle && row.action_handle == expected.action_handle &&
            row.actor == expected.actor && row.recipient == expected.recipient &&
            row.action_type == expected.action_type;
    });
    if (match == current.requests.end() ||
        std::count_if(current.requests.begin(), current.requests.end(), [&](const auto& row) {
            return row.incoming_handle == expected.incoming_handle;
        }) != 1) return false;
    const Address wrapper = static_cast<Address>(match->incoming_handle);
    const Address action = static_cast<Address>(match->action_handle);
    Address handle_key{};
    if (!read(wrapper + 8, handle_key) || !handle_key ||
        !pointer_is(action, runtime.image + kMilitaryAccessActionVtable)) return false;

    using ActionEligible = bool (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using CommandCtor = void* (__fastcall*)(void*, const int*, void*, int, unsigned char);
    using CanExecute = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    using Destroy = void* (__fastcall*)(void*, unsigned int);
    result.action_verified = true;
    if (!read(action + 0x68, result.incoming_status) ||
        !read(action + 0x72, result.incoming_normal)) return false;
    if (accept) followup_preflight(*match, result);
    result.normal_ui_available = incoming_ui_path(action, accept, result.response_mode);

    const auto allocate = reinterpret_cast<Allocate>(runtime.image + 0x25a01dc);
    const auto destroy = reinterpret_cast<Destroy>(runtime.image + 0xe22190);
    auto command = allocate(0x40);
    if (!command) return false;
    const int recipient_index = current.recipient;
    const int status_code = accept ? 2 : 1;
    // The normal UI passes false for this access-action response. Other action classes
    // may select true and remain outside this one-family experiment.
    reinterpret_cast<CommandCtor>(runtime.image + 0x11cf240)(command, &recipient_index,
        reinterpret_cast<void*>(wrapper), status_code, result.response_mode);
    Address key_copy{};
    int command_recipient{}, command_status{};
    unsigned char command_mode{};
    result.command_constructed = pointer_is(reinterpret_cast<Address>(command),
        runtime.image + kIncomingActionCommandVtable) &&
        read(reinterpret_cast<Address>(command) + 0x28, command_recipient) &&
        command_recipient == current.recipient &&
        read(reinterpret_cast<Address>(command) + 0x2c, key_copy) && key_copy == handle_key &&
        read(reinterpret_cast<Address>(command) + 0x34, command_status) && command_status == status_code &&
        read(reinterpret_cast<Address>(command) + 0x38, command_mode) &&
        command_mode == result.response_mode;
    if (!result.command_constructed) { destroy(command, 1); return false; }
    const auto can_execute = reinterpret_cast<CanExecute>(runtime.image + 0x11f08a0);
    result.can_execute = can_execute(command, nullptr);
    if (!post) { destroy(command, 1); return true; }

    iron::diplomacy_requests::InboxSnapshot fresh{};
    Address fresh_handle_key{};
    if (!read_inbox(opaque, recipient_tag, fresh) || fresh.date_raw != current.date_raw ||
        fresh.played != current.recipient || fresh.recipient != current.recipient ||
        !read(wrapper + 8, fresh_handle_key) || fresh_handle_key != handle_key ||
        std::count_if(fresh.requests.begin(), fresh.requests.end(), [&](const auto& row) {
            return row.incoming_handle == expected.incoming_handle &&
                row.action_handle == expected.action_handle && row.actor == expected.actor &&
                row.recipient == expected.recipient && row.action_type == expected.action_type;
        }) != 1) {
        destroy(command, 1);
        result.normal_ui_available = false;
        result.can_execute = false;
        return true;
    }
    unsigned char fresh_response_mode{};
    result.normal_ui_available = result.normal_ui_available &&
        incoming_ui_path(action, accept, fresh_response_mode) &&
        fresh_response_mode == result.response_mode;
    result.can_execute = result.can_execute && can_execute(command, nullptr);
    if (!result.normal_ui_available || !result.can_execute ||
        (accept && (!result.followup_action_verified || !result.followup_command_constructed ||
                    !result.followup_can_execute))) {
        destroy(command, 1);
        return true;
    }
    // The ordinary GUI dispatcher posts this command with its normal-action flag set.
    result.accepted = reinterpret_cast<Post>(runtime.image + 0x22c4250)(
        reinterpret_cast<void*>(runtime.queue), command, 1);
    return true;
}

const char* __cdecl callback(std::uintptr_t image, const char* payload) {
    static thread_local std::string result;
    if (image != runtime.image) {
        result = "{\"ok\":false,\"error\":\"image base mismatch\"}";
        return result.c_str();
    }
    const iron::diplomacy_requests::Api api{
        &runtime, &attempts, read_pair, read_inbox, access_action, answer_request, read_sender_pair, country_identity};
    result = iron::diplomacy_requests::command(api, payload ? payload : "");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    runtime.image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != hash_pin) return 12;
    const auto pin = [](Address rva, std::string_view bytes) {
        return iron::sidecar::pin(runtime.image, rva, bytes);
    };
    if (!pin(0xc084f0,"488bd1488b49084885c9740b8b8908010000e9") ||
        !pin(0x763f30,"40534883ec30488bd985d278153b510c7d104863c248c1e005480301") ||
        !pin(0x1181a30,"48895c24104c894c242048894c2408574883ec60498bf948") ||
        !pin(0x11c35c0,"48895c240848896c2410488974241848897c242041564883") ||
        !pin(0x1180ee0,"48894c2408534883ec30488bd9c6410800c7410cffffffff") ||
        !pin(0x11c2420,"48895c2410488974241848897c242055488bec4883ec7048") ||
        !pin(0x1183a00,"40534883ec20488d053b356401488bd9488901488d05be27") ||
        !pin(0x1183a40,"48895c2408574883ec20488d0577398801488bd94889018b") ||
        !pin(0xe22190,"40534883ec20488d0503d39701488bd9488901f6c201740a") ||
        !pin(0x11cf240,"48895c241048894c2408574883ec30418bf9488bd9c64108") ||
        !pin(0x11f08a0,"48895c2410574883ec3083792800488bda488bf90f8f8700") ||
        !pin(0x11c22b0,"40534881ec90010000488bd94883c1148b018b531c3bc274") ||
        !pin(0x11c92f0,"0fb64172c3cccccccccccccccccccccc83b9840000000074") ||
        !pin(0x11d530,"32c0c3cccccccccccccccccccccccccc4883ec28488bcae8") ||
        !pin(0xb8a120,"48895c240848896c2410488974241857415641574883ec40") ||
        !pin(0x1168ae0,"40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24") ||
        !pin(0xc07690,"48895c2410574883ec30803d707fa80200488bd90f84dd00") ||
        !pin(0xb8e400,"488b8930050000488b0148ffa088000000cccccccccccccc") ||
        !pin(0x25a01dc,"40534883ec20488bd9eb0f488bcbe89dea040085c0741348") ||
        !pin(0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048")) return 13;
    return add(IRON_DIPLOMACY_REQUESTS_OPERATION, callback);
}
}

#ifndef IRON_DIPLOMACY_REQUESTS_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
#endif
