#include "command_diplomacy_requests.hpp"

#include <algorithm>
#include <charconv>
#include <sstream>

#ifndef IRON_DIPLOMACY_REQUESTS_OPERATION
#define IRON_DIPLOMACY_REQUESTS_OPERATION "native_diplomacy_requests_exp_v1"
#endif
#ifndef IRON_DIPLOMACY_REQUESTS_VERSION
#define IRON_DIPLOMACY_REQUESTS_VERSION 1
#endif

namespace iron::diplomacy_requests {
namespace {

std::vector<std::string_view> split(std::string_view text) {
    std::vector<std::string_view> out;
    while (!text.empty()) {
        const auto begin = text.find_first_not_of(" \t\r\n");
        if (begin == text.npos) break;
        text.remove_prefix(begin);
        const auto end = text.find_first_of(" \t\r\n");
        out.push_back(text.substr(0, end));
        if (end == text.npos) break;
        text.remove_prefix(end);
    }
    return out;
}

std::string error(std::string_view message) {
    return "{\"ok\":false,\"error\":\"" + std::string(message) + "\"}";
}

bool tag(std::string_view value) {
    return value.size() == 3 &&
        value.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") == value.npos;
}

bool positive_int(std::string_view value, int& out) {
    const auto parsed = std::from_chars(value.data(), value.data() + value.size(), out);
    return !value.empty() && parsed.ec == std::errc{} && parsed.ptr == value.data() + value.size() && out > 0;
}

bool handle(std::string_view value, std::uint64_t& out) {
    if (value.starts_with("0x")) value.remove_prefix(2);
    const auto parsed = std::from_chars(value.data(), value.data() + value.size(), out, 16);
    return !value.empty() && parsed.ec == std::errc{} && parsed.ptr == value.data() + value.size() && out != 0;
}

std::string hex(std::uint64_t value) {
    std::ostringstream out;
    out << "0x" << std::hex << value;
    return out.str();
}

const char* decision_name(bool accept) { return accept ? "accept" : "reject"; }

const IncomingRequest* find_request(const InboxSnapshot& inbox, std::uint64_t handle_value,
                                    int expected_actor, std::uint64_t expected_action,
                                    std::string_view action_key) {
    if (action_key != kAskMilitaryAccessKey) return nullptr;
    const IncomingRequest* result{};
    for (const auto& request : inbox.requests) {
        if (request.incoming_handle != handle_value) continue;
        if (result) return nullptr;
        result = &request;
    }
    return result && result->actor == expected_actor && result->recipient == inbox.recipient &&
        result->action_type == kAskMilitaryAccess && result->action_handle == expected_action
        ? result : nullptr;
}

std::string action_receipt(std::string_view operation, std::string_view actor,
                           std::string_view recipient, int date_raw,
                           const ActionResult& result, bool post) {
    std::ostringstream out;
    out << "{\"ok\":" << ((!post || (result.action_verified && result.command_constructed &&
                                         result.normal_ui_available && result.can_execute && result.accepted))
                                  ? "true" : "false")
        << ",\"kind\":\"native_diplomacy_request\",\"operation\":\"" << operation
        << "\",\"action_type\":\"ask_military_access\",\"actor\":\"" << actor
        << "\",\"recipient\":\"" << recipient << "\",\"date_raw\":" << date_raw
        << ",\"action_constructed\":" << (result.action_verified ? "true" : "false")
        << ",\"normal_ui_available\":" << (result.normal_ui_available ? "true" : "false")
        << ",\"command_constructed\":" << (result.command_constructed ? "true" : "false")
        << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
        << ",\"posted\":" << (post && result.command_constructed && result.normal_ui_available &&
                                       result.can_execute ? "true" : "false")
        << ",\"queue_accepted\":" << (result.accepted ? "true" : "false")
        << ",\"cost_raw\":null,\"cost_semantics\":\"unknown\""
        << ",\"cooldown_raw\":null,\"cooldown_semantics\":\"unknown\""
        << ",\"recipient_request_readback\":\"not_checked\",\"access_effect_verified\":false}"
        ;
    return out.str();
}

std::string inbox_json(const InboxSnapshot& inbox) {
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"recipient_private_diplomacy_inbox\","
        << "\"recipient_index\":" << inbox.recipient << ",\"played_index\":" << inbox.played
        << ",\"date_raw\":" << inbox.date_raw << ",\"paused\":"
        << (inbox.paused ? "true" : "false") << ",\"native_count\":" << inbox.native_count
        << ",\"unqualified_count\":" << inbox.unqualified_count
        << ",\"capture_complete\":false,\"requests\":[";
    for (std::size_t i = 0; i < inbox.requests.size(); ++i) {
        if (i) out << ',';
        const auto& request = inbox.requests[i];
        out << "{\"incoming_handle\":\"" << hex(request.incoming_handle)
            << "\",\"action_handle\":\"" << hex(request.action_handle)
            << "\",\"action_type\":\"ask_military_access\",\"from_index\":" << request.actor
            << ",\"to_index\":" << request.recipient << ",\"action_date_raw\":"
            << request.action_date_raw << ",\"action_date_semantics\":\"unknown\","
            << "\"private_terms_scope\":\"recipient_only\""
#if IRON_DIPLOMACY_REQUESTS_VERSION >= 5
            << ",\"from_tag\":" << (request.actor_tag.empty() ? "null" : "\"" + request.actor_tag + "\"")
            << ",\"to_tag\":" << (request.recipient_tag.empty() ? "null" : "\"" + request.recipient_tag + "\"")
            << ",\"from_tag_known\":" << (request.actor_tag.empty() ? "false" : "true")
            << ",\"to_tag_known\":" << (request.recipient_tag.empty() ? "false" : "true")
#elif IRON_DIPLOMACY_REQUESTS_VERSION >= 4
            << ",\"from_tag\":\"" << request.actor_tag << "\",\"to_tag\":\"" << request.recipient_tag << "\""
#endif
            << '}';
    }
    out << "],\"supported_action_types\":[\"ask_military_access\"],"
        << "\"all_diplomatic_inbox_complete\":false}";
    return out.str();
}

} // namespace

bool AttemptGate::contains(const AttemptKey& key) const {
    return std::find(keys_.begin(), keys_.end(), key) != keys_.end();
}

bool AttemptGate::remember(const AttemptKey& key) {
    if (contains(key)) return false;
    keys_.push_back(key);
    return true;
}

void AttemptGate::release(const AttemptKey& key) {
    keys_.erase(std::remove(keys_.begin(), keys_.end(), key), keys_.end());
}

bool AttemptGate::has_outgoing(int actor, int recipient, int action_type) const {
    return std::any_of(keys_.begin(), keys_.end(), [&](const auto& key) {
        return key.kind == 1 && key.actor == actor && key.recipient == recipient &&
            key.action_type == action_type;
    });
}

bool AttemptGate::bind_outgoing(int actor, int recipient, int action_type,
                                std::uint64_t incoming_handle) {
    auto found = std::find_if(keys_.begin(), keys_.end(), [&](const auto& key) {
        return key.kind == 1 && key.actor == actor && key.recipient == recipient &&
            key.action_type == action_type && key.instance == 0;
    });
    if (found == keys_.end()) return false;
    if (std::count_if(keys_.begin(), keys_.end(), [&](const auto& key) {
            return key.kind == 1 && key.actor == actor && key.recipient == recipient &&
                key.action_type == action_type;
        }) != 1) return false;
    found->instance = incoming_handle;
    return true;
}

void AttemptGate::release_outgoing(int actor, int recipient, int action_type) {
    keys_.erase(std::remove_if(keys_.begin(), keys_.end(), [&](const auto& key) {
        return key.kind == 1 && key.actor == actor && key.recipient == recipient &&
            key.action_type == action_type;
    }), keys_.end());
}

void AttemptGate::reconcile_inbox(int recipient, const std::vector<IncomingRequest>& requests) {
    keys_.erase(std::remove_if(keys_.begin(), keys_.end(), [&](const auto& key) {
        if (key.kind != 1 || key.recipient != recipient || key.instance == 0) return false;
        return std::none_of(requests.begin(), requests.end(), [&](const auto& request) {
            return request.incoming_handle == key.instance && request.actor == key.actor &&
                request.recipient == key.recipient && request.action_type == key.action_type;
        });
    }), keys_.end());
    keys_.erase(std::remove_if(keys_.begin(), keys_.end(), [&](const auto& key) {
        if (key.kind != 2 || key.recipient != recipient) return false;
        return std::none_of(requests.begin(), requests.end(), [&](const auto& request) {
            return request.incoming_handle == key.instance && request.recipient == key.recipient;
        });
    }), keys_.end());
}

void AttemptGate::remember_sent(int date, int actor, int recipient, int action_type) {
    sent_.push_back({1, date, actor, recipient, action_type, 0});
}

int AttemptGate::last_sent_date(int actor, int recipient, int action_type) const {
    for (auto it = sent_.rbegin(); it != sent_.rend(); ++it)
        if (it->actor == actor && it->recipient == recipient && it->action_type == action_type)
            return it->date_raw;
    return 0;
}

std::string command(const Api& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.empty()) return error("expected status, probe_access, post_access, read_access, inbox, probe_reply or post_reply");
    if (args[0] == "status" && args.size() == 1) {
        return "{\"ok\":true,\"operation\":\"" IRON_DIPLOMACY_REQUESTS_OPERATION "\","
            #if IRON_DIPLOMACY_REQUESTS_VERSION >= 4
            "\"status\":\"parameterized_military_access\",\"ready\":true,\"abi_ready\":true,"
            "\"sender_result_readback\":\"own_relation_and_local_post_evidence\","
            "\"incoming_country_tags\":true,"
#else
            "\"status\":\"experimental_parameterized_military_access\",\"ready\":false,\"abi_ready\":true,"
#endif
            "\"supported_action_types\":[\"ask_military_access\"],"
            "\"incoming_terms_scope\":\"current recipient only\","
            "\"request_instance_id\":\"incoming_handle plus action_handle; process-local\","
            "\"cost_semantics\":\"unknown\",\"cooldown_semantics\":\"unknown\","
            "\"action_date_semantics\":\"unknown\","
            "\"all_diplomatic_action_types_complete\":false,\"async_effect_readback_required\":true,"
#if IRON_DIPLOMACY_REQUESTS_VERSION >= 3
            "\"current_country_only\":true,\"relation_readback\":\"directional_actor_owned_membership\","
            "\"accept_followup_can_execute_preflight\":true}";
#else
            "\"current_country_only\":true,\"relation_readback\":\"both_sides_native_membership\"}";
#endif
    }

#if IRON_DIPLOMACY_REQUESTS_VERSION >= 5
    if (args[0] == "country_identity" && args.size() == 3) {
        int date{};
        if (!positive_int(args[1], date) || !tag(args[2])) return error("country identity requires DATE TAG");
        CountryIdentity identity{};
        if (!api.country_identity || !api.country_identity(api.context, args[2], identity) ||
            !identity.paused || identity.date_raw != date)
            return error("country identity unavailable at captured paused date");
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"public_country_identity\",\"date_raw\":" << date
            << ",\"requested_tag\":\"" << args[2] << "\",\"index\":" << identity.index
            << ",\"tag\":" << (identity.tag.empty() ? "null" : "\"" + identity.tag + "\"")
            << ",\"tag_known\":" << (identity.tag.empty() ? "false" : "true")
            << ",\"source\":\"native_ctag_literal_table_roundtrip\",\"private_inbox_read\":false}";
        return out.str();
    }
#endif

    const bool probe = args[0] == "probe_access";
    const bool post = args[0] == "post_access";
    if ((probe || post) && args.size() == 4) {
        int date{};
        if (!positive_int(args[1], date) || !tag(args[2]) || !tag(args[3]) || args[2] == args[3])
            return error("access request requires DATE ACTOR RECIPIENT with distinct country tags");
        PairSnapshot before{};
        if (!api.read_pair || !api.read_pair(api.context, args[2], args[3], before))
            return error("native diplomatic action pair is unreadable");
        if (!before.paused || before.date_raw != date) return error("action requires the captured paused date");
        if (before.played != before.actor) return error("sender must be the currently controlled country");
        if (before.at_war) return error("request is not qualified while the countries are at war");
        if (before.active_military_access) return error("military access is already active");
        if (post && api.attempts && api.attempts->has_outgoing(
                before.actor, before.recipient, kAskMilitaryAccess))
            return error("an earlier access request remains unresolved or awaits independent readback");

        ActionResult result{};
        if (!api.access_action || !api.access_action(api.context, args[2], args[3], post, result) ||
            !result.action_verified || !result.command_constructed)
            return error("normal military-access action construction failed verification");
        if (post && (!result.normal_ui_available || !result.can_execute))
            return error("normal action conditions or CDiplomaticActionCommand::CanExecute rejected request");
        if (post && result.accepted && api.attempts) {
            api.attempts->remember({1, date, before.actor, before.recipient, kAskMilitaryAccess, 0});
#if IRON_DIPLOMACY_REQUESTS_VERSION >= 4
            api.attempts->remember_sent(date, before.actor, before.recipient, kAskMilitaryAccess);
#endif
        }
        return action_receipt(probe ? "probe_access" : "post_access", args[2], args[3], date, result, post);
    }

#if IRON_DIPLOMACY_REQUESTS_VERSION >= 4
    if (args[0] == "read_outgoing" && args.size() == 4) {
        int date{};
        if (!positive_int(args[1], date) || !tag(args[2]) || !tag(args[3]) || args[2] == args[3])
            return error("outgoing read requires DATE ACTOR RECIPIENT with distinct country tags");
        PairSnapshot state{};
        if (!api.read_sender_pair || !api.read_sender_pair(api.context, args[2], args[3], state))
            return error("native outgoing relationship snapshot unavailable");
        if (!state.paused || state.date_raw != date || state.played != state.actor)
            return error("outgoing read is restricted to the current paused sender");
        const int sent = api.attempts ? api.attempts->last_sent_date(state.actor, state.recipient, kAskMilitaryAccess) : 0;
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"sender_diplomacy_result\",\"date_raw\":" << date
            << ",\"actor\":\"" << args[2] << "\",\"recipient\":\"" << args[3]
            << "\",\"scope\":\"current_sender_own_relation_and_local_post_only\""
            << ",\"local_queue_accepted\":" << (sent ? "true" : "null")
            << ",\"local_post_date_raw\":" << (sent ? std::to_string(sent) : "null")
            << ",\"post_evidence_scope\":\"this_module_lifetime_only\""
            << ",\"delivery_status\":\"unknown\",\"recipient_decision\":\"unknown\""
            << ",\"current_requested_direction_active\":" << (state.active_military_access ? "true" : "false")
            << ",\"requested_direction_matches\":" << state.actor_relation_matches
            << ",\"result\":\"" << (state.active_military_access ? "effect_active" : sent ? "queue_accepted_delivery_unknown" : "send_evidence_unavailable")
            << "\",\"effect_attributed_to_local_request\":false}";
        return out.str();
    }
#endif

    const bool read_relation = args[0] == "read_access";
    if (read_relation && args.size() == 4) {
        int date{};
        if (!positive_int(args[1], date) || !tag(args[2]) || !tag(args[3]) || args[2] == args[3])
            return error("relationship read requires DATE ACTOR RECIPIENT with distinct country tags");
        PairSnapshot state{};
        if (!api.read_pair || !api.read_pair(api.context, args[2], args[3], state))
            return error("native access relationship snapshot unavailable");
        if (!state.paused || state.date_raw != date) return error("read requires the captured paused date");
        if (state.played != state.actor && state.played != state.recipient)
            return error("access effect read requires one participant to be currently controlled");
        if (state.active_military_access && api.attempts)
            api.attempts->release_outgoing(state.actor, state.recipient, kAskMilitaryAccess);
        std::ostringstream out;
#if IRON_DIPLOMACY_REQUESTS_VERSION >= 3
        out << "{\"ok\":true,\"kind\":\"native_military_access_readback\",\"date_raw\":"
            << state.date_raw << ",\"actor_index\":" << state.actor << ",\"recipient_index\":"
            << state.recipient << ",\"played_index\":" << state.played << ",\"paused\":true"
            << ",\"requested_direction\":\"actor_to_recipient\",\"relation_owner\":\"actor_country\""
            << ",\"active\":" << (state.active_military_access ? "true" : "false")
            << ",\"requested_direction_matches\":" << state.actor_relation_matches
            << ",\"reverse_direction_matches\":" << state.recipient_relation_matches
            << ",\"reverse_direction_active\":"
            << (state.recipient_relation_matches == 1 ? "true" : "false") << '}';
#else
        out << "{\"ok\":true,\"kind\":\"native_military_access_readback\",\"date_raw\":"
            << state.date_raw << ",\"actor_index\":" << state.actor << ",\"recipient_index\":"
            << state.recipient << ",\"played_index\":" << state.played << ",\"paused\":true"
            << ",\"active\":" << (state.active_military_access ? "true" : "false")
            << ",\"actor_relation_matches\":" << state.actor_relation_matches
            << ",\"recipient_relation_matches\":" << state.recipient_relation_matches
            << ",\"both_sides_confirmed\":"
            << ((state.active_military_access && state.actor_relation_matches == 1 &&
                 state.recipient_relation_matches == 1) ? "true" : "false") << '}';
#endif
        return out.str();
    }

    if (args[0] == "inbox" && args.size() == 3) {
        int date{};
        if (!positive_int(args[1], date) || !tag(args[2]))
            return error("recipient inbox requires DATE RECIPIENT");
        InboxSnapshot inbox{};
        if (!api.read_inbox || !api.read_inbox(api.context, args[2], inbox))
            return error("recipient-private diplomatic inbox unavailable");
        if (!inbox.paused || inbox.date_raw != date || inbox.played != inbox.recipient)
            return error("private inbox is readable only for the current paused recipient");
        if (api.attempts) {
            for (const auto& request : inbox.requests)
                api.attempts->bind_outgoing(request.actor, request.recipient,
                                             request.action_type, request.incoming_handle);
            if (inbox.unqualified_count == 0)
                api.attempts->reconcile_inbox(inbox.recipient, inbox.requests);
        }
        return inbox_json(inbox);
    }

    const bool probe_reply = args[0] == "probe_reply";
    const bool post_reply = args[0] == "post_reply";
    if ((probe_reply || post_reply) && args.size() == 8) {
        int date{}, expected_actor{};
        std::uint64_t incoming_handle{}, expected_action_handle{};
        if (!positive_int(args[1], date) || !tag(args[2]) || !handle(args[3], incoming_handle) ||
            !positive_int(args[4], expected_actor) || !handle(args[5], expected_action_handle) ||
            args[6] != kAskMilitaryAccessKey || (args[7] != "accept" && args[7] != "reject"))
            return error("reply requires DATE RECIPIENT INCOMING_HANDLE EXPECTED_ACTOR ACTION_HANDLE ask_military_access accept|reject");
        InboxSnapshot inbox{};
        if (!api.read_inbox || !api.read_inbox(api.context, args[2], inbox))
            return error("recipient-private diplomatic inbox unavailable");
        if (!inbox.paused || inbox.date_raw != date || inbox.played != inbox.recipient)
            return error("reply is allowed only for the current paused recipient");
        const auto* request = find_request(inbox, incoming_handle, expected_actor,
                                           expected_action_handle, args[6]);
        if (!request) {
            if (api.attempts && inbox.unqualified_count == 0)
                api.attempts->reconcile_inbox(inbox.recipient, inbox.requests);
            return error("incoming request identity is absent, ambiguous, stale, or unsupported");
        }
        const bool accept = args[7] == "accept";
        const AttemptKey key{2, date, request->actor, request->recipient, request->action_type,
                             request->incoming_handle};
        if (post_reply && api.attempts && api.attempts->contains(key))
            return error("this incoming request already has a queued response; read inbox and relationship state first");
        ActionResult result{};
        if (!api.answer_request || !api.answer_request(api.context, args[2], *request,
                                                       accept, post_reply, result) ||
            !result.action_verified || !result.command_constructed)
            return error("normal incoming-action response construction failed verification");
        if (post_reply && (!result.normal_ui_available || !result.can_execute))
            return error("normal incoming-action eligibility or acting-command CanExecute rejected response");
#if IRON_DIPLOMACY_REQUESTS_VERSION >= 3
        if (post_reply && accept && (!result.followup_checked || !result.followup_action_verified ||
            !result.followup_command_constructed || !result.followup_can_execute))
            return error("normal follow-up CDiplomaticActionCommand::CanExecute rejected accepted action");
#endif
        if (post_reply && result.accepted && api.attempts) api.attempts->remember(key);
        std::ostringstream out;
        out << "{\"ok\":" << ((!post_reply || (result.normal_ui_available && result.can_execute && result.accepted)) ? "true" : "false")
            << ",\"kind\":\"native_incoming_diplomatic_response\",\"operation\":\""
            << (probe_reply ? "probe_reply" : "post_reply") << "\",\"decision\":\""
            << decision_name(accept) << "\",\"request_type\":\"ask_military_access\","
            << "\"recipient\":\"" << args[2] << "\",\"from_index\":" << request->actor
            << ",\"incoming_handle\":\"" << hex(request->incoming_handle)
            << "\",\"action_handle\":\"" << hex(request->action_handle)
            << "\",\"request_action_verified\":" << (result.action_verified ? "true" : "false")
            << ",\"normal_ui_available\":" << (result.normal_ui_available ? "true" : "false")
            << ",\"normal_response_mode\":" << static_cast<unsigned int>(result.response_mode)
            << ",\"command_constructed\":" << (result.command_constructed ? "true" : "false")
            << ",\"can_execute\":" << (result.can_execute ? "true" : "false") << ",\"posted\":"
            << (post_reply && result.normal_ui_available && result.can_execute ? "true" : "false")
            << ",\"queue_accepted\":"
            << (result.accepted ? "true" : "false")
#if IRON_DIPLOMACY_REQUESTS_VERSION >= 3
            << ",\"incoming_status\":" << result.incoming_status
            << ",\"incoming_normal\":" << static_cast<unsigned int>(result.incoming_normal)
            << ",\"response_status_code\":" << (accept ? 2 : 1)
            << ",\"followup_candidate_status\":" << (accept ? "2" : "null")
            << ",\"followup_action_eligible\":" << (result.followup_action_eligible ? "true" : "false")
            << ",\"followup_preflight_checked\":" << (result.followup_checked ? "true" : "false")
            << ",\"followup_action_verified\":" << (result.followup_action_verified ? "true" : "false")
            << ",\"followup_command_constructed\":" << (result.followup_command_constructed ? "true" : "false")
            << ",\"followup_can_execute\":"
            << (result.followup_checked ? (result.followup_can_execute ? "true" : "false") : "null")
#endif
            << ",\"recipient_private_terms_scope\":\"recipient_only\","
            << "\"decision_effect_verified\":false,\"relationship_readback_required\":true}";
        return out.str();
    }

    return error("invalid diplomacy request payload");
}

} // namespace iron::diplomacy_requests
