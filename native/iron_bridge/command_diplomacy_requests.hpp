#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace iron::diplomacy_requests {

constexpr int kAskMilitaryAccess = 0x2934;
constexpr int kOfferMilitaryAccess = 0x2fc8;
constexpr std::string_view kAskMilitaryAccessKey = "ask_military_access";

struct PairSnapshot {
    bool paused{}, at_war{}, active_military_access{};
    int date_raw{}, played{}, actor{}, recipient{};
    int actor_relation_matches{}, recipient_relation_matches{};
};

struct IncomingRequest {
    std::uint64_t incoming_handle{}, action_handle{};
    int actor{}, recipient{}, action_type{}, action_date_raw{};
    std::string actor_tag, recipient_tag;
};

struct InboxSnapshot {
    bool paused{};
    int date_raw{}, played{}, recipient{}, native_count{}, unqualified_count{};
    std::vector<IncomingRequest> requests;
};

struct ActionResult {
    bool action_verified{}, normal_ui_available{}, command_constructed{};
    bool can_execute{}, accepted{};
    unsigned char response_mode{};
    int incoming_status{};
    unsigned char incoming_normal{};
    bool followup_action_eligible{};
    bool followup_checked{}, followup_action_verified{}, followup_command_constructed{}, followup_can_execute{};
};

struct AttemptKey {
    unsigned char kind{}; // 1 = outgoing ask; 2 = incoming answer
    int date_raw{}, actor{}, recipient{}, action_type{};
    std::uint64_t instance{};
    bool operator==(const AttemptKey&) const = default;
};

class AttemptGate {
public:
    bool contains(const AttemptKey& key) const;
    bool remember(const AttemptKey& key);
    void release(const AttemptKey& key);
    bool has_outgoing(int actor, int recipient, int action_type) const;
    bool bind_outgoing(int actor, int recipient, int action_type, std::uint64_t incoming_handle);
    void release_outgoing(int actor, int recipient, int action_type);
    void reconcile_inbox(int recipient, const std::vector<IncomingRequest>& requests);
    void remember_sent(int date, int actor, int recipient, int action_type);
    int last_sent_date(int actor, int recipient, int action_type) const;
    std::size_t size() const { return keys_.size(); }

private:
    std::vector<AttemptKey> keys_;
    std::vector<AttemptKey> sent_; // successful local Post evidence; never reconciled against private inbox
};

struct CountryIdentity {
    bool paused{};
    int date_raw{}, index{};
    std::string tag;
};

struct Api {
    void* context{};
    AttemptGate* attempts{};
    bool (*read_pair)(void*, std::string_view actor, std::string_view recipient, PairSnapshot&){};
    bool (*read_inbox)(void*, std::string_view recipient, InboxSnapshot&){};
    bool (*access_action)(void*, std::string_view actor, std::string_view recipient,
                          bool post, ActionResult&){};
    bool (*answer_request)(void*, std::string_view recipient, const IncomingRequest&,
                           bool accept, bool post, ActionResult&){};
    bool (*read_sender_pair)(void*, std::string_view actor, std::string_view recipient, PairSnapshot&){};
    bool (*country_identity)(void*, std::string_view tag, CountryIdentity&){};
};

std::string command(const Api& api, std::string_view payload);

} // namespace iron::diplomacy_requests
