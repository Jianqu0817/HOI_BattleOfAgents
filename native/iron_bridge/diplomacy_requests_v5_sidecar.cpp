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
#include <sstream>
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

bool read_typed_inbox(void* opaque, std::string_view recipient_tag,
                      iron::diplomacy_requests::InboxSnapshot& out, Address expected_vtable, int expected_token) {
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
        if (action_vtable != runtime.image + expected_vtable ||
            !read(action + 8, token) || token != expected_token) {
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

bool read_inbox(void* opaque, std::string_view recipient_tag,
                iron::diplomacy_requests::InboxSnapshot& out) {
    return read_typed_inbox(opaque, recipient_tag, out, kMilitaryAccessActionVtable, kAskMilitaryAccess);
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

#ifdef IRON_GARRISON_SUPPORT_PROBE
constexpr Address kGarrisonRequestVtable = 0x2a0b1c0;
constexpr int kGarrisonRequest = 0x4abf;
#ifdef IRON_GARRISON_SUPPORT_SEND
constexpr auto kGarrisonOperation = "native_garrison_support_v1";
#else
constexpr auto kGarrisonOperation = "native_garrison_support_exp_v2";
#endif

#ifdef IRON_GARRISON_SUPPORT_SEND
int garrison_amendment_max(Address recipient_country) {
    using AvailableManpower=int (__fastcall*)(const void*);
    const int manpower=reinterpret_cast<AvailableManpower>(runtime.image+0xd5dae0)(
        reinterpret_cast<const void*>(recipient_country+0x328));
    // CForeignManpowerDiplomacyPopup configures [0, rounded-down manpower] in 1,000-person steps.
    return manpower>0 ? manpower/1000*1000 : 0;
}
#endif

std::string garrison_inbox(int date, const std::string& recipient) {
    iron::diplomacy_requests::InboxSnapshot inbox{};
    if (!read_typed_inbox(&runtime,recipient,inbox,kGarrisonRequestVtable,kGarrisonRequest) ||
            !inbox.paused || inbox.date_raw!=date)
        return "{\"ok\":false,\"error\":\"garrison inbox is private to the paused recipient\"}";
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"garrison_support_inbox\",\"date_raw\":" << date
        << ",\"recipient_index\":" << inbox.recipient;
#ifdef IRON_GARRISON_SUPPORT_SEND
    int index{};
    Address country{};
    if (!lookup_country(recipient,index,country) || index!=inbox.recipient)
        return "{\"ok\":false,\"error\":\"missing own garrison manpower limits\"}";
    out << ",\"amendment_max\":" << garrison_amendment_max(country) << ",\"amendment_step\":1000";
#endif
    out << ",\"requests\":[";
    bool first=true;
    for (const auto& row:inbox.requests) {
        int status{}, amount{};
        Address key{};
        if (!read(row.action_handle+0x68,status) || !read(row.action_handle+0x78,amount) ||
                !read(row.incoming_handle+8,key) || !key || row.actor_tag.empty() || row.recipient_tag!=recipient)
            return "{\"ok\":false,\"error\":\"incomplete native garrison request identity\"}";
        if (status!=0 || amount<=0) continue;
        if (!first) out << ',';
        first=false;
        out << "{\"sender\":\"" << row.actor_tag << "\",\"sender_index\":" << row.actor
            << ",\"action_date_raw\":" << row.action_date_raw << ",\"manpower\":" << amount
            << ",\"request_key\":\"" << std::hex << key << std::dec << "\"}";
    }
    out << "]}";
    return out.str();
}

#ifdef IRON_GARRISON_SUPPORT_SEND
bool garrison_amount(Address receiving_country, Address donor_tag, int& amount) {
    Address occupation{};
    if (!read(receiving_country+0xfd0,occupation) || !occupation ||
            !pointer_is(occupation,runtime.image+0x2a00e18)) return false;
    struct TagKey { int tag; int lookup; } key{};
    if (!read(donor_tag,key.tag) || key.tag<=0) return false;
    using TagLookup=int (__fastcall*)(const void*);
    using AmountLookup=int (__fastcall*)(const void*,const TagKey*);
    key.lookup=reinterpret_cast<TagLookup>(runtime.image+0xc08790)(reinterpret_cast<const void*>(donor_tag));
    amount=reinterpret_cast<AmountLookup>(runtime.image+0xcc66b0)(
        reinterpret_cast<const void*>(occupation+0x90),&key);
    return amount>=0;
}

std::string garrison_contract(std::istringstream& input, const std::string& verb,
                              int date, const std::string& actor) {
    constexpr auto rejected="{\"ok\":false,\"posted\":false,\"error\":\"garrison contract is stale or outside the participating controller\"}";
    const bool quote=verb=="preview_cancel", submit=verb=="cancel";
    std::string peer, extra;
    int expected{};
    iron::diplomacy_requests::PairSnapshot pair{};
    if (!(input>>peer) || actor==peer || ((quote || submit) && (!(input>>expected) || expected<=0)) ||
            (input>>extra) || !read_pair(&runtime,actor,peer,pair) ||
            !pair.paused || pair.date_raw!=date || pair.played!=pair.actor) return rejected;
    int receiving{}, providing{};
    if (!garrison_amount(runtime.actor_country,runtime.recipient_country+8,receiving) ||
            !garrison_amount(runtime.recipient_country,runtime.actor_country+8,providing)) return rejected;
    if (!quote && !submit) {
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"garrison_support_contract\",\"date_raw\":" << date
            << ",\"own_index\":" << pair.actor << ",\"peer_index\":" << pair.recipient
            << ",\"receiving_manpower\":" << receiving << ",\"providing_manpower\":" << providing << "}";
        return out.str();
    }
    // The normal cancel action cancels manpower the actor provides to its target.
    constexpr int cancel_type=0x4ac0;
    if (providing!=expected) return rejected;
    using Allocate=void* (__fastcall*)(std::size_t);
    using ActionCtor=void* (__fastcall*)(void*,const void*,const void*,ActionDate*);
    using CommandCtor=void* (__fastcall*)(void*,void*);
    using Selectable=bool (__fastcall*)(void*,void*,void*);
    using Can=bool (__fastcall*)(void*,void*);
    using Post=bool (__fastcall*)(void*,void*,unsigned char);
    using Destroy=void (__fastcall*)(void*,unsigned);
    auto allocate=reinterpret_cast<Allocate>(runtime.image+0x25a01dc);
    auto destroy_action=reinterpret_cast<Destroy>(runtime.image+0xb028b0);
    auto* action=allocate(0x80);
    if (!action) return rejected;
    ActionDate when{runtime.image+0x27963d0,date,0,runtime.image+0x2796400};
    reinterpret_cast<ActionCtor>(runtime.image+0x1180910)(action,
        reinterpret_cast<void*>(runtime.actor_country+8),reinterpret_cast<void*>(runtime.recipient_country+8),&when);
    const auto a=reinterpret_cast<Address>(action);
    int token{}, from{}, to{}, built_date{};
    if (!pointer_is(a,runtime.image+0x2a0b3f8) || !read(a+8,token) || token!=cancel_type ||
            !read(a+0x14,from) || from!=pair.actor || !read(a+0x1c,to) || to!=pair.recipient ||
            !read(a+0x30,built_date) || built_date!=date) {
        destroy_action(action,1);
        return rejected;
    }
    const bool selectable=reinterpret_cast<Selectable>(runtime.image+0x11b97c0)(action,nullptr,nullptr);
    auto* command=allocate(0x30);
    if (!command) { destroy_action(action,1); return rejected; }
    reinterpret_cast<CommandCtor>(runtime.image+0x1180ee0)(command,action);
    const auto c=reinterpret_cast<Address>(command);
    Address attached{};
    const bool built=pointer_is(c,runtime.image+kDiplomaticActionCommandVtable) &&
        read(c+0x28,attached) && attached==a;
    const bool can=built && selectable && reinterpret_cast<Can>(runtime.image+0x11c2420)(command,nullptr);
    bool posted=false, accepted=false;
    if (submit && can) {
        posted=attempts.remember({5,date,pair.actor,pair.recipient,cancel_type,0});
        if (posted) accepted=reinterpret_cast<Post>(runtime.image+0x22c4250)(
            reinterpret_cast<void*>(runtime.queue),command,0);
    }
    if (!posted) reinterpret_cast<Destroy>(runtime.image+0x1183a40)(command,1);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"garrison_support_cancel\",\"date_raw\":" << date
        << ",\"own_index\":" << pair.actor << ",\"peer_index\":" << pair.recipient
        << ",\"original_manpower\":" << expected << ",\"constructed\":" << (built?"true":"false")
        << ",\"can_execute\":" << (can?"true":"false") << ",\"posted\":" << (posted?"true":"false")
        << ",\"queue_accepted\":" << (accepted?"true":"false") << "}";
    return out.str();
}

std::string garrison_respond(std::istringstream& input, const std::string& verb,
                             int date, const std::string& recipient) {
    constexpr auto rejected="{\"ok\":false,\"posted\":false,\"error\":\"stale or invalid recipient garrison request\"}";
    const bool amend=verb=="amend" || verb=="preview_amend";
    const bool submit=verb=="reply" || verb=="amend";
    Address key{};
    std::string sender, decision, extra;
    int original_date{}, expected{}, amount{};
    if (!(input>>std::hex>>key>>std::dec>>sender>>original_date>>expected) || !key ||
            original_date<=0 || expected<=0 ||
            (amend ? (!(input>>amount) || amount<=0 || amount==expected || amount%1000!=0)
                   : (!(input>>decision) || (decision!="accept" && decision!="reject"))) || (input>>extra))
        return rejected;
    iron::diplomacy_requests::InboxSnapshot inbox{};
    if (!read_typed_inbox(&runtime,recipient,inbox,kGarrisonRequestVtable,kGarrisonRequest) ||
            !inbox.paused || inbox.date_raw!=date) return rejected;
    if (amend) {
        int index{};
        Address country{};
        if (!lookup_country(recipient,index,country) || index!=inbox.recipient ||
                amount>garrison_amendment_max(country)) return rejected;
    }
    const auto key_matches=[&](const auto& row) {
        Address actual{};
        return row.actor_tag==sender && row.recipient_tag==recipient && row.action_date_raw==original_date &&
            read(row.incoming_handle+8,actual) && actual==key;
    };
    const auto pending=std::find_if(inbox.requests.begin(),inbox.requests.end(),key_matches);
    if (pending==inbox.requests.end() || std::count_if(inbox.requests.begin(),inbox.requests.end(),key_matches)!=1)
        return rejected;
    auto* wrapper=reinterpret_cast<void*>(pending->incoming_handle);
    auto* action=reinterpret_cast<void*>(pending->action_handle);
    int status{}, live_amount{};
    using ActionEligible=bool (__fastcall*)(void*);
    if (!read(pending->action_handle+0x68,status) || status!=0 ||
            !read(pending->action_handle+0x78,live_amount) || expected!=live_amount ||
            !reinterpret_cast<ActionEligible>(runtime.image+0x11c22b0)(action)) return rejected;
    using Allocate=void* (__fastcall*)(std::size_t);
    using AmendCtor=void* (__fastcall*)(void*,const int*,void*,int);
    using ReplyFactory=void** (__fastcall*)(void**,void*,int);
    using Can=bool (__fastcall*)(void*,void*);
    using Post=bool (__fastcall*)(void*,void*,unsigned char);
    using Destroy=void (__fastcall*)(void*,unsigned);
    const int recipient_index=inbox.recipient;
    const int response=decision=="accept"?2:1;
    void* command=nullptr;
    if (amend) {
        command=reinterpret_cast<Allocate>(runtime.image+0x25a01dc)(0x38);
        if (command) reinterpret_cast<AmendCtor>(runtime.image+0x11cd5a0)(command,&recipient_index,wrapper,amount);
    } else {
        // Same factory and queue flag as the foreign manpower popup (0x17e9c30).
        reinterpret_cast<ReplyFactory>(runtime.image+0x1b3b400)(&command,wrapper,response);
    }
    if (!command) return rejected;
    const auto c=reinterpret_cast<Address>(command);
    Address built_key{};
    int built_recipient{}, built_value{};
    unsigned char mode{};
    const bool constructed=pointer_is(c,runtime.image+(amend?0x2a13758:kIncomingActionCommandVtable)) &&
        read(c+0x28,built_recipient) && built_recipient==recipient_index &&
        read(c+0x2c,built_key) && built_key==key &&
        read(c+0x34,built_value) && built_value==(amend?amount:response) &&
        (amend || (read(c+0x38,mode) && mode==0));
    const bool can=constructed && reinterpret_cast<Can>(runtime.image+(amend?0x11edd80:0x11f08a0))(command,nullptr);
    bool posted=false, accepted=false;
    if (submit && can) {
        // Amount changes use the old amount in the guarded request; terminal replies
        // share a key regardless of the choice of accept or reject.
        posted=attempts.remember({static_cast<unsigned char>(amend?4:2),date,pending->actor,
                                  recipient_index,amend?expected:kGarrisonRequest,key});
        if (posted) accepted=reinterpret_cast<Post>(runtime.image+0x22c4250)(
            reinterpret_cast<void*>(runtime.queue),command,0);
    }
    if (!posted) reinterpret_cast<Destroy>(runtime.image+(amend?0xe220f0:0xe22190))(command,1);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"" << (amend?"garrison_support_amend":"garrison_support_reply")
        << "\",\"date_raw\":" << date << ",\"actor_index\":" << pending->actor
        << ",\"donor_index\":" << recipient_index << ",\"request_key\":\"" << std::hex << key << std::dec
        << "\",\"original_manpower\":" << expected;
    if (amend) out << ",\"approved_manpower\":" << amount;
    else out << ",\"decision\":\"" << decision << '"';
    out << ",\"constructed\":" << (constructed?"true":"false") << ",\"can_execute\":" << (can?"true":"false")
        << ",\"posted\":" << (posted?"true":"false") << ",\"queue_accepted\":" << (accepted?"true":"false") << "}";
    return out.str();
}
#endif

std::string probe_garrison(std::string_view payload) {
    constexpr auto rejected = "{\"ok\":false,\"posted\":false,\"error\":\"garrison quote requires the current paused requester and exact donor\"}";
    if (payload == "status")
        return std::string("{\"ok\":true,\"operation\":\"")+kGarrisonOperation+
#ifdef IRON_GARRISON_SUPPORT_SEND
            "\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,"
            "\"normal_quote\":true,\"recipient_inbox\":true,\"post\":true,\"reply\":true,\"amend\":true,\"contract\":true,\"cancel\":true}";
#else
            "\",\"ready\":false,\"normal_quote\":true,\"recipient_inbox\":true,\"post\":false}";
#endif
    std::istringstream input{std::string(payload)};
    std::string verb, actor, donor, extra;
    int date{}, sealed_amount{};
    if (!(input>>verb>>date>>actor) || date<=0) return rejected;
    if (verb=="inbox") return (input>>extra) ? rejected : garrison_inbox(date,actor);
#ifdef IRON_GARRISON_SUPPORT_SEND
    if (verb=="contract" || verb=="preview_cancel" || verb=="cancel")
        return garrison_contract(input,verb,date,actor);
    if (verb=="preview_amend" || verb=="amend" || verb=="preview_reply" || verb=="reply")
        return garrison_respond(input,verb,date,actor);
    const bool submit=verb=="send";
#else
    const bool submit=false;
#endif
    iron::diplomacy_requests::PairSnapshot pair{};
    const bool witness=verb=="read_submission";
    if (!(input>>donor) || (submit && (!(input>>sealed_amount) || sealed_amount<=0)) ||
            (input>>extra) || (!submit && !witness && verb!="quote") || actor==donor ||
            !read_pair(&runtime,actor,donor,pair) || pair.date_raw!=date || !pair.paused || pair.played!=pair.actor)
        return rejected;
    if (witness) {
#ifdef IRON_GARRISON_SUPPORT_SEND
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"garrison_support_submission\",\"date_raw\":" << date
            << ",\"actor_index\":" << pair.actor << ",\"donor_index\":" << pair.recipient
            << ",\"local_post_date_raw\":" << attempts.last_sent_date(pair.actor,pair.recipient,kGarrisonRequest)
            << ",\"delivery_status\":\"unknown\",\"recipient_decision\":\"unknown\"}";
        return out.str();
#else
        return rejected;
#endif
    }
    using Allocate=void* (__fastcall*)(std::size_t);
    using ActionCtor=void* (__fastcall*)(void*,const void*,const void*,ActionDate*);
    using CommandCtor=void* (__fastcall*)(void*,void*);
    using Amount=int (__fastcall*)(void*,void*);
    using SetAmount=void (__fastcall*)(void*,int);
    using Gate=bool (__fastcall*)(void*);
    using SupportPair=bool (__fastcall*)(const int*,const int*);
    using Selectable=bool (__fastcall*)(void*,void*,void*);
    using Can=bool (__fastcall*)(void*,void*);
    using Destroy=void (__fastcall*)(void*,unsigned);
    auto allocate=reinterpret_cast<Allocate>(runtime.image+0x25a01dc);
    auto* action=allocate(0x80);
    if (!action) return rejected;
    ActionDate when{runtime.image+0x27963d0,date,0,runtime.image+0x2796400};
    reinterpret_cast<ActionCtor>(runtime.image+0x11821f0)(action,
        reinterpret_cast<void*>(runtime.actor_country+8),reinterpret_cast<void*>(runtime.recipient_country+8),&when);
    const auto addr=reinterpret_cast<Address>(action);
    int action_type{}, from{}, to{}, action_date{}, amount{};
    auto destroy_action=reinterpret_cast<Destroy>(runtime.image+0xb028b0);
    if (!pointer_is(addr,runtime.image+kGarrisonRequestVtable) || !read(addr+8,action_type) || action_type!=kGarrisonRequest ||
            !read(addr+0x14,from) || from!=pair.actor || !read(addr+0x1c,to) || to!=pair.recipient ||
            !read(addr+0x30,action_date) || action_date!=date) {
        destroy_action(action,1);
        return rejected;
    }
    const bool generic_ui=reinterpret_cast<Gate>(runtime.image+0x11c35c0)(action);
    // The normal foreign-manpower selector calls this same-faction/own-subject check.
    // The generic button rule can be false precisely when this action is available.
    const bool support_pair=!pair.at_war && reinterpret_cast<SupportPair>(runtime.image+0x11c9390)(&from,&to);
    const int suggested=support_pair ? reinterpret_cast<Amount>(runtime.image+0x11b23f0)(action,nullptr) : 0;
    if (submit && (suggested!=sealed_amount || !support_pair ||
            attempts.has_outgoing(pair.actor,pair.recipient,kGarrisonRequest) ||
            attempts.last_sent_date(pair.actor,pair.recipient,kGarrisonRequest)==date)) {
        destroy_action(action,1);
        return "{\"ok\":false,\"posted\":false,\"error\":\"stale quote or outstanding garrison request\"}";
    }
    bool selectable=false, can=false, posted=false, accepted=false;
    if (support_pair && suggested>0) {
        reinterpret_cast<SetAmount>(runtime.image+0x11c9930)(action,suggested);
        if (!read(addr+0x78,amount) || amount!=suggested) {
            destroy_action(action,1);
            return rejected;
        }
        selectable=reinterpret_cast<Selectable>(runtime.image+0x11be950)(action,nullptr,nullptr);
        void* command=allocate(0x30);
        if (!command) {
            destroy_action(action,1);
            return rejected;
        }
        reinterpret_cast<CommandCtor>(runtime.image+0x1180ee0)(command,action);
        const Address c=reinterpret_cast<Address>(command);
        Address attached{};
        can=pointer_is(c,runtime.image+kDiplomaticActionCommandVtable) && read(c+0x28,attached) && attached==addr &&
            reinterpret_cast<Can>(runtime.image+0x11c2420)(command,nullptr);
#ifdef IRON_GARRISON_SUPPORT_SEND
        if (submit && can && selectable) {
            using Post=bool (__fastcall*)(void*,void*,unsigned char);
            posted = attempts.remember({1,date,pair.actor,pair.recipient,kGarrisonRequest,0});
            if (posted) {
                accepted=reinterpret_cast<Post>(runtime.image+0x22c4250)(
                    reinterpret_cast<void*>(runtime.queue),command,0);
                if (accepted) {
                    attempts.remember_sent(date,pair.actor,pair.recipient,kGarrisonRequest);
                    // The normal selectable/can gates enforce the game's own cooldown.
                    // Retain unconfirmed attempts; never allow a second local Post in the same date.
                    attempts.release_outgoing(pair.actor,pair.recipient,kGarrisonRequest);
                }
            }
        }
#endif
        if (!posted) reinterpret_cast<Destroy>(runtime.image+0x1183a40)(command,1);
    } else {
        destroy_action(action,1);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"" << (submit?"garrison_support_send":"garrison_support_quote") << "\",\"date_raw\":" << date
        << ",\"actor_index\":" << pair.actor << ",\"donor_index\":" << pair.recipient
        << ",\"suggested_manpower\":" << suggested << ",\"generic_diplomacy_gate\":" << (generic_ui?"true":"false")
        << ",\"support_pair_gate\":" << (support_pair?"true":"false")
        << ",\"normal_support_selectable\":" << (selectable?"true":"false")
        << ",\"can_execute\":" << (can?"true":"false") << ",\"posted\":" << (posted?"true":"false")
        << ",\"queue_accepted\":" << (accepted?"true":"false") << "}";
    return out.str();
}

const char* __cdecl garrison_probe_callback(std::uintptr_t image, const char* payload) {
    static thread_local std::string result;
    result= image==runtime.image ? probe_garrison(payload ? payload : "") : "{\"ok\":false}";
    return result.c_str();
}
#endif

#ifdef IRON_CONDITIONAL_PEACE_PROBE
#ifdef IRON_CONDITIONAL_PEACE_SEND
constexpr auto kConditionalPeace = "native_conditional_peace_v1";
#else
constexpr auto kConditionalPeace = "native_conditional_peace_exp_v1";
#endif
constexpr int kConditionalPeaceType = 0x30ba;
constexpr Address kConditionalPeaceVtable = 0x2a07bf0;

struct ConditionalHead { Address identity{}; bool done{}; };

bool conditional_head(ConditionalHead& result) {
    const Address manager=runtime.state+0x4e0;
    if (!pointer_is(manager,runtime.image+0x279ee58)) return false;
    PointerVector list{};
    if (!pointer_vector(manager,8,list) || list.count>1024) return false;
    using QueueHead=Address (__fastcall*)();
    const Address object=reinterpret_cast<QueueHead>(runtime.image+0x1ed1ee0)();
    if (!list.count) return !object;
    Address first{};
    unsigned char done{};
    if (!object || !read(list.data,first) || first!=object ||
            !pointer_is(object,runtime.image+0x29cda28) || !read(object+8,result.identity) ||
            !(result.identity>>32) || !(result.identity&0xffffffff) || !read(object+0xdd,done) || done>1)
        return false;
    result.done=done!=0;
    return true;
}

bool conditional_fraction(const std::string& sender, int sender_index, int recipient_index, int& fraction) {
    Address country{}, manager{};
    int index{};
    if (!lookup_country(sender,index,country) || index!=sender_index || !diplomacy(country,manager))
        return false;
    struct WarSide { void* data{}; int capacity{}, count{}; void* allocator{}; };
    std::array<WarSide,2> sides{};
    using Init=void* (__fastcall*)(void*);
    using Gather=void (__fastcall*)(const void*,int,WarSide*);
    using Calc=std::int64_t* (__fastcall*)(std::int64_t*,const WarSide*,unsigned char);
    using Free=void (__fastcall*)(void*,void*);
    for (auto& side:sides) reinterpret_cast<Init>(runtime.image+0x11f6f0)(&side);
    // Exact normal confirmation and acceptance calculation, used by 0x11a9960/0x118ef80.
    reinterpret_cast<Gather>(runtime.image+0xd9c970)(reinterpret_cast<const void*>(manager),recipient_index,sides.data());
    const auto sane=[](const WarSide& side) {
        return side.count>=0 && side.count<=10000 && side.capacity>=side.count && (!side.count || side.data);
    };
    bool valid=sane(sides[0]) && sane(sides[1]) && sides[0].count>0;
    std::int64_t progress{};
    if (valid) {
        auto* result=reinterpret_cast<Calc>(runtime.image+0x1a1a8d0)(&progress,sides.data(),1);
        valid=result==&progress && progress>=0 && progress<=100000;
    }
    for (auto& side:sides) {
        if (!side.data) continue;
        Address table{}, fn{};
        if (!read(reinterpret_cast<Address>(side.allocator),table) || !read(table+0x10,fn) || !fn) {
            valid=false;
            continue;
        }
        reinterpret_cast<Free>(fn)(side.allocator,side.data);
    }
    if (valid) fraction=static_cast<int>(100000-progress);
    return valid;
}

#ifdef IRON_CONDITIONAL_PEACE_SEND
std::string reply_conditional_peace(std::istringstream& input, int date, const std::string& recipient, bool submit) {
    constexpr auto rejected="{\"ok\":false,\"posted\":false,\"error\":\"stale or invalid conditional peace proposal\"}";
    Address key{};
    std::string sender, decision, extra;
    int issue_date{}, expected_fraction{};
    if (!(input>>std::hex>>key>>std::dec>>sender>>issue_date>>expected_fraction>>decision) ||
            expected_fraction<=0 || expected_fraction>100000 || !key || issue_date<=0 ||
            (decision!="accept" && decision!="reject") || issue_date>date || (input>>extra)) return rejected;
    iron::diplomacy_requests::InboxSnapshot inbox{};
    if (!read_typed_inbox(&runtime,recipient,inbox,kConditionalPeaceVtable,kConditionalPeaceType) ||
            !inbox.paused || inbox.date_raw!=date) return rejected;
    const auto matches=[&](const auto& row) {
        Address actual{};
        return row.actor_tag==sender && row.recipient_tag==recipient && row.action_date_raw==issue_date &&
               read(row.incoming_handle+8,actual) && actual==key;
    };
    const auto row=std::find_if(inbox.requests.begin(),inbox.requests.end(),matches);
    if (row==inbox.requests.end() || std::count_if(inbox.requests.begin(),inbox.requests.end(),matches)!=1) return rejected;
    int status{}, fraction{};
    if (!read(row->action_handle+0x68,status) || status!=0 ||
            !conditional_fraction(sender,row->actor,inbox.recipient,fraction) || fraction!=expected_fraction) return rejected;
    Address own{}, manager{};
    int tag_index{}, matches_access{}, matches_war{};
    ConditionalHead head{};
    if (!lookup_country(recipient,tag_index,own) || tag_index!=inbox.recipient || !diplomacy(own,manager) ||
            !count_relations(manager,inbox.recipient,row->actor,matches_access,matches_war) || matches_war!=1 ||
            !conditional_head(head) || (head.identity && !head.done)) return rejected;
    const int response=decision=="accept"?2:1;
    using Factory=void** (__fastcall*)(void**,void*,int);
    using Can=bool (__fastcall*)(void*,void*);
    using Post=bool (__fastcall*)(void*,void*,unsigned char);
    using Destroy=void (__fastcall*)(void*,unsigned);
    void* command=nullptr;
    reinterpret_cast<Factory>(runtime.image+0x1b3b400)(&command,reinterpret_cast<void*>(row->incoming_handle),response);
    if (!command) return rejected;
    const auto c=reinterpret_cast<Address>(command);
    Address built_key{};
    int owner{}, result{};
    unsigned char mode{};
    const bool built=pointer_is(c,runtime.image+kIncomingActionCommandVtable) &&
        read(c+0x28,owner) && owner==inbox.recipient && read(c+0x2c,built_key) && built_key==key &&
        read(c+0x34,result) && result==response && read(c+0x38,mode) && mode==0;
    const bool can=built && reinterpret_cast<Can>(runtime.image+0x11f08a0)(command,nullptr);
    bool posted=false, accepted=false;
    if (submit && can) {
        posted=attempts.remember({2,issue_date,row->actor,inbox.recipient,kConditionalPeaceType,key});
        if (posted) accepted=reinterpret_cast<Post>(runtime.image+0x22c4250)(reinterpret_cast<void*>(runtime.queue),command,0);
    }
    if (!posted) reinterpret_cast<Destroy>(runtime.image+0xe22190)(command,1);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"conditional_peace_reply\",\"date_raw\":" << date
        << ",\"sender_index\":" << row->actor << ",\"recipient_index\":" << inbox.recipient
        << ",\"issue_date_raw\":" << issue_date << ",\"recipient_fraction_raw\":" << fraction
        << ",\"request_key\":\"" << std::hex << key << std::dec
        << "\",\"decision\":\"" << decision << "\",\"constructed\":" << (built?"true":"false")
        << ",\"can_execute\":" << (can?"true":"false") << ",\"posted\":" << (posted?"true":"false")
        << ",\"queue_accepted\":" << (accepted?"true":"false") << '}';
    return out.str();
}
#endif

std::string probe_conditional_peace(std::string_view payload) {
    if (payload=="status") return std::string("{\"ok\":true,\"operation\":\"")+kConditionalPeace+
#ifdef IRON_CONDITIONAL_PEACE_SEND
        "\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,"
        "\"recipient_inbox\":true,\"post\":true,\"reply\":true,\"queue_head\":true,\"local_submission\":true}";
#else
        "\",\"ready\":false,\"preview_only\":true,\"recipient_inbox\":true,\"post\":false}";
#endif
    constexpr auto rejected="{\"ok\":false,\"error\":\"conditional peace requires the current paused participant and exact date\"}";
    std::istringstream input{std::string(payload)};
    std::string verb, actor, peer, extra;
    int date{};
    if (!(input>>verb>>date>>actor) || date<=0) return rejected;
    if (verb=="read_head") {
        Address country{};
        int index{};
        ConditionalHead head{};
        if ((input>>extra) || !capture_global_context() || !runtime.paused || runtime.date_raw!=date ||
                !lookup_country(actor,index,country) || index!=runtime.played || !conditional_head(head)) return rejected;
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"conditional_peace_queue_head\",\"date_raw\":" << date
            << ",\"actor_index\":" << index << ",\"queue_head\":";
        if (head.identity)
            out << "{\"id\":" << (head.identity>>32) << ",\"type\":" << (head.identity&0xffffffff)
                << ",\"completed\":" << (head.done?"true":"false") << '}';
        else out << "null";
        out << '}';
        return out.str();
    }
    if (verb=="inbox") {
        iron::diplomacy_requests::InboxSnapshot inbox{};
        if ((input>>extra) || !read_typed_inbox(&runtime,actor,inbox,kConditionalPeaceVtable,kConditionalPeaceType) ||
                !inbox.paused || inbox.date_raw!=date) return rejected;
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"conditional_peace_inbox\",\"date_raw\":" << date
            << ",\"recipient_index\":" << inbox.recipient << ",\"requests\":[";
        bool first=true;
        for (const auto& row:inbox.requests) {
            Address key{};
            int status{};
            if (!read(row.incoming_handle+8,key) || !key || !read(row.action_handle+0x68,status) ||
                    row.actor_tag.empty() || row.recipient_tag!=actor) return rejected;
            if (status!=0) continue;
            int fraction{};
            const bool quoted=conditional_fraction(row.actor_tag,row.actor,inbox.recipient,fraction);
            if (!first) out << ',';
            first=false;
            out << "{\"request_key\":\"" << std::hex << key << std::dec << "\",\"sender\":\"" << row.actor_tag
                << "\",\"sender_index\":" << row.actor << ",\"action_date_raw\":" << row.action_date_raw
                << ",\"recipient_fraction_raw\":" << (quoted?std::to_string(fraction):"null") << '}';
        }
        out << "]}";
        return out.str();
    }
#ifdef IRON_CONDITIONAL_PEACE_SEND
    if (verb=="reply" || verb=="preview_reply") return reply_conditional_peace(input,date,actor,verb=="reply");
    const bool submit=verb=="send";
#else
    constexpr bool submit=false;
#endif
    iron::diplomacy_requests::PairSnapshot pair{};
    const bool submission=verb=="read_submission", war=verb=="read_war";
    int expected_fraction{};
    if ((!submit && !submission && !war && verb!="quote") || !(input>>peer) ||
            (submit && (!(input>>expected_fraction) || expected_fraction<=0 || expected_fraction>100000)) ||
            (input>>extra) || actor==peer ||
            !read_sender_pair(&runtime,actor,peer,pair) || !pair.paused || pair.date_raw!=date) return rejected;
    if (submission) {
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"conditional_peace_submission\",\"date_raw\":" << date
            << ",\"actor_index\":" << pair.actor << ",\"peer_index\":" << pair.recipient
            << ",\"local_post_date_raw\":" << attempts.last_sent_date(pair.actor,pair.recipient,kConditionalPeaceType)
            << ",\"delivery_status\":\"unknown\",\"recipient_decision\":\"unknown\"}";
        return out.str();
    }
    Address own_manager{};
    int access_matches{}, war_matches{};
    if (!diplomacy(runtime.actor_country,own_manager) ||
            !count_relations(own_manager,pair.actor,pair.recipient,access_matches,war_matches)) return rejected;
    if (war) {
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"conditional_peace_war\",\"date_raw\":" << date
            << ",\"actor_index\":" << pair.actor << ",\"peer_index\":" << pair.recipient
            << ",\"war_matches\":" << war_matches << '}';
        return out.str();
    }
    bool typed=false, normal_state=false, ui=false, command_verified=false, can=false, posted=false, accepted=false, quoted=false;
    int fraction{};
    if (war_matches==1) {
        using Allocate=void* (__fastcall*)(std::size_t);
        using ActionCtor=void* (__fastcall*)(void*);
        using SetCountry=void (__fastcall*)(void*,const int*);
        using CommandFactory=void** (__fastcall*)(void**,void**);
        using Gate=bool (__fastcall*)(void*);
        using Can=bool (__fastcall*)(void*,void*);
        using Destroy=void (__fastcall*)(void*,unsigned);
        auto allocate=reinterpret_cast<Allocate>(runtime.image+0x25a01dc);
        auto destroy_action=reinterpret_cast<Destroy>(runtime.image+0x31b760);
        auto* action=static_cast<unsigned char*>(allocate(0x78));
        if (!action) return rejected;
        reinterpret_cast<ActionCtor>(runtime.image+0x1181eb0)(action);
        const auto a=reinterpret_cast<Address>(action);
        int token{}, from{}, from_original{}, to{}, to_original{};
        if (!pointer_is(a,runtime.image+kConditionalPeaceVtable) || !read(a+8,token) || token!=kConditionalPeaceType ||
                !read(a+0x14,from) || from!=0 || !read(a+0x18,from_original) || from_original!=0 ||
                !read(a+0x1c,to) || to!=0 || !read(a+0x20,to_original) || to_original!=0) {
            destroy_action(action,1);
            return rejected;
        }
        // Populate only this freshly allocated action, as the ordinary diplomacy list does.
        // 0x1686dcf sets the original sender; 0x11c95e0 assigns the active sender.
        // Active/original peer and the first date use the base-action constructor's layout (0x1180db0).
        std::memcpy(action+0x18,&pair.actor,sizeof(int));
        reinterpret_cast<SetCountry>(runtime.image+0x11c95e0)(action,&pair.actor);
        std::memcpy(action+0x1c,&pair.recipient,sizeof(int));
        std::memcpy(action+0x20,&pair.recipient,sizeof(int));
        std::memcpy(action+0x30,&date,sizeof(int));
        typed=read(a+0x14,from) && from==pair.actor && read(a+0x18,from_original) && from_original==pair.actor &&
            read(a+0x1c,to) && to==pair.recipient && read(a+0x20,to_original) && to_original==pair.recipient;
        normal_state=typed && reinterpret_cast<Gate>(runtime.image+0x11c3860)(action);
        ui=typed && reinterpret_cast<Gate>(runtime.image+0x11c35c0)(action);
        quoted=normal_state && conditional_fraction(actor,pair.actor,pair.recipient,fraction);
        void* owned=action;
        void* command=nullptr;
        if (typed) reinterpret_cast<CommandFactory>(runtime.image+0x11891a0)(&command,&owned);
        const auto c=reinterpret_cast<Address>(command);
        Address attached{};
        int created_date{}, submission_date{};
        command_verified=command && !owned && pointer_is(c,runtime.image+kDiplomaticActionCommandVtable) &&
            read(c+0x28,attached) && attached==a && read(a+0x30,created_date) && created_date==date &&
            read(a+0x48,submission_date) && submission_date==date;
        can=command_verified && reinterpret_cast<Can>(runtime.image+0x11c2420)(command,nullptr);
#ifdef IRON_CONDITIONAL_PEACE_SEND
        ConditionalHead head{};
        if (submit && normal_state && ui && can && quoted && fraction==expected_fraction &&
                conditional_head(head) && (!head.identity || head.done) &&
                !attempts.has_outgoing(pair.actor,pair.recipient,kConditionalPeaceType) &&
                attempts.last_sent_date(pair.actor,pair.recipient,kConditionalPeaceType)!=date) {
            using Post=bool (__fastcall*)(void*,void*,unsigned char);
            posted=attempts.remember({1,date,pair.actor,pair.recipient,kConditionalPeaceType,0});
            if (posted) {
                accepted=reinterpret_cast<Post>(runtime.image+0x22c4250)(
                    reinterpret_cast<void*>(runtime.queue),command,0);
                if (accepted) {
                    attempts.remember_sent(date,pair.actor,pair.recipient,kConditionalPeaceType);
                    attempts.release_outgoing(pair.actor,pair.recipient,kConditionalPeaceType);
                }
            }
        }
#endif
        if (command && !posted) reinterpret_cast<Destroy>(runtime.image+0x1183a40)(command,1);
        if (owned) destroy_action(owned,1);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"conditional_peace_" << (submit?"send":"quote") << "\",\"date_raw\":" << date
        << ",\"actor_index\":" << pair.actor << ",\"peer_index\":" << pair.recipient
        << ",\"at_war\":" << (pair.at_war?"true":"false") << ",\"war_matches\":" << war_matches
        << ",\"typed_action\":" << (typed?"true":"false")
        << ",\"normal_war_relation\":" << (normal_state?"true":"false")
        << ",\"generic_diplomacy_gate\":" << (ui?"true":"false") << ",\"constructed\":" << (command_verified?"true":"false")
        << ",\"recipient_fraction_raw\":" << (quoted?std::to_string(fraction):"null")
        << ",\"can_execute\":" << (can?"true":"false") << ",\"posted\":" << (posted?"true":"false")
        << ",\"queue_accepted\":" << (accepted?"true":"false") << '}';
    return out.str();
}

const char* __cdecl conditional_peace_callback(std::uintptr_t image, const char* payload) {
    static thread_local std::string result;
    result=image==runtime.image ? probe_conditional_peace(payload ? payload : "") : "{\"ok\":false}";
    return result.c_str();
}
#endif

[[maybe_unused]] const char* __cdecl callback(std::uintptr_t image, const char* payload) {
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
#ifdef IRON_GARRISON_SUPPORT_PROBE
    if (!pin(0x11821f0,"48895c24104c894c242048894c2408574883ec60498bf948") ||
        !pin(0x11b23f0,"40555357415441554157488d6c24d14881ecb80000008b3d") ||
        !pin(0x11c9930,"895178c3") ||
        !pin(0x11c9390,"48895c24084889742410574883ec20488bfa488bf1") ||
        !pin(0x11be950,"48895c24084889742410574883ec40498bf8488bda488bf1") ||
        !pin(0xb028b0,"40534883ec20488d058b46cc01488bd9488901488d050e39")) return 14;
#ifdef IRON_GARRISON_SUPPORT_SEND
    if (!pin(0x1b3b400,"48895c241048896c241848894c2408565741564883ec4045") ||
        !pin(0x11cd5a0,"48895c241048894c2408574883ec30418bf9488bd9c64108") ||
        !pin(0x11edd80,"48895c241048896c24184889742420574883ec3083792800") ||
        !pin(0xe220f0,"40534883ec20488d05a3d39701488bd9488901f6c201740a") ||
        !pin(0xd5dae0,"48895c24084889742410574883ec20488bf133db4883c108") ||
        !pin(0x17ea04f,"488d4d30e898db41ff488d8828030000e87c3a57ff8bc8") ||
        !pin(0xcc66b0,"48895c24084889742410574883ec20488b5908488bfa4863") ||
        !pin(0x1180910,"48895c24104c894c242048894c2408574883ec60498bf948") ||
        !pin(0x11b97c0,"48895c2408574883ec20488bf9e88e0b0000488bcf0fb6d8")) return 15;
#endif
    return add(kGarrisonOperation,garrison_probe_callback);
#elif defined(IRON_CONDITIONAL_PEACE_PROBE)
    if (!pin(0x1181eb0,"4c8bdc49894b0853574883ec68488bf9498d43c849894320") ||
        !pin(0x11c95e0,"40534883ec308b02488bd94883c1148901") ||
        !pin(0x11891a0,"48895c2408488954241055565741564157488bec4883ec60") ||
        !pin(0x11bdd60,"48895c2408488974241048897c2418554154415541564157") ||
        !pin(0x11c3860,"48895c2408574883ec20488bd94883c114e87a43a4ff837b") ||
        !pin(0x11f6f0,"40534883ec208b159c43570333c0488901488bd948894108") ||
        !pin(0xd9c970,"488b89d00200008b4908e9c1d2c700") ||
        !pin(0x1a1a8d0,"48895c24185741544155415641574883ec3033db488d4218") ||
        !pin(0x1ed1ee0,"40534883ec30803d24d77b01000f84dd000000803d36b250") ||
        !pin(0x31b760,"40534883ec20488d05dbb74a02488bd9488901488d055eaa")) return 16;
#ifdef IRON_CONDITIONAL_PEACE_SEND
    if (!pin(0x1b3b400,"48895c241048896c241848894c2408565741564883ec4045")) return 17;
#endif
    return add(kConditionalPeace,conditional_peace_callback);
#else
    return add(IRON_DIPLOMACY_REQUESTS_OPERATION, callback);
#endif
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
