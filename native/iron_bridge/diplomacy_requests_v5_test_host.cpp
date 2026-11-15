#define IRON_DIPLOMACY_REQUESTS_TEST_HOST
#include "diplomacy_requests_v5_sidecar.cpp"
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <unordered_set>

namespace {
using U = std::uintptr_t;
U fake_image{}, state{}, idler{}, country_table{}, ita{}, ger{}, ita_diplomacy{}, ger_diplomacy{};
U ita_manager{}, ger_manager{}, fake_queue{}, incoming_rows_ita{}, incoming_rows_ger{};
U incoming_wrapper{}, incoming_action{};
U queued_command{};
bool outgoing_ui{true}, outgoing_can_execute{true}, incoming_ui{true}, incoming_can_execute{true};
bool incoming_displayable{true}, incoming_class_reject{}, incoming_context_reject{};
bool post_accept{true}, followup_allowed{true};
int posts{}, allocations{}, destructions{}, outgoing_action_ctors{}, outgoing_command_ctors{};
int incoming_command_ctors{}, can_execute_calls{}, last_post_flag{-1}, last_response_status{}, last_response_mode{-1};
std::unordered_set<U> live_allocations;

void check(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAIL: " << message << '\n';
        std::abort();
    }
}

template<class T> void put(U address, T value) {
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
}

template<class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}

void* block(std::size_t size) {
    auto* value = std::calloc(1, size);
    check(value != nullptr, "test allocation");
    return value;
}

U engine_allocate(std::size_t size) {
    ++allocations;
    auto* value = block(size);
    const U address = reinterpret_cast<U>(value);
    live_allocations.insert(address);
    return address;
}

void engine_free(void* value) {
    const U address = reinterpret_cast<U>(value);
    check(live_allocations.erase(address) == 1, "engine object freed exactly once");
    ++destructions;
    std::free(value);
}

void* fake_allocate(std::size_t size) { return reinterpret_cast<void*>(engine_allocate(size)); }

void* fake_parse_tag(void* destination, const NativeString* input) {
    int index{};
    if (input && input->size == 3 && std::memcmp(input->inline_data, "ITA", 3) == 0) index = 16;
    if (input && input->size == 3 && std::memcmp(input->inline_data, "GER", 3) == 0) index = 1;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}

void* fake_country_lookup(const void* parsed) {
    int index{};
    std::memcpy(&index, parsed, sizeof(index));
    if (index <= 0 || index >= 17) return nullptr;
    return reinterpret_cast<void*>(get<U>(country_table + static_cast<U>(index) * sizeof(U)));
}

void* fake_get_queue(void*) { return reinterpret_cast<void*>(fake_queue); }

void* fake_action_ctor(void* object, const void* actor_tag, const void* recipient_tag,
                       const ActionDate* date) {
    const U address = reinterpret_cast<U>(object);
    const int actor = get<int>(reinterpret_cast<U>(actor_tag));
    const int recipient = get<int>(reinterpret_cast<U>(recipient_tag));
    put(address, fake_image + kMilitaryAccessActionVtable);
    put(address + 8, kAskMilitaryAccess);
    put(address + 0x14, actor);
    put(address + 0x18, actor);
    put(address + 0x1c, recipient);
    put(address + 0x20, recipient);
    put(address + 0x30, date->date_raw);
    put(address + 0x72, static_cast<unsigned char>(1));
    ++outgoing_action_ctors;
    return object;
}

bool fake_outgoing_eligible(void*) { return outgoing_ui; }

void* fake_outgoing_command_ctor(void* command, void* action) {
    const U address = reinterpret_cast<U>(command);
    put(address, fake_image + kDiplomaticActionCommandVtable);
    put(address + 0x28, reinterpret_cast<U>(action));
    ++outgoing_command_ctors;
    return command;
}

bool fake_outgoing_can_execute(void* command, void*) {
    ++can_execute_calls;
    const U action = get<U>(reinterpret_cast<U>(command) + 0x28);
    return action && get<int>(action + 8) == kAskMilitaryAccess && outgoing_can_execute &&
        (get<int>(action + 0x68) != 2 || followup_allowed);
}

void* fake_outgoing_action_destroy(void* object, unsigned int) {
    engine_free(object);
    return nullptr;
}

void* fake_outgoing_command_destroy(void* object, unsigned int) {
    const U address = reinterpret_cast<U>(object);
    if (get<U>(address) == fake_image + kDiplomaticActionCommandVtable) {
        const U action = get<U>(address + 0x28);
        if (action) engine_free(reinterpret_cast<void*>(action));
    }
    engine_free(object);
    return nullptr;
}

void* fake_incoming_command_ctor(void* command, const int* recipient, void* wrapper,
                                 int decision, unsigned char mode) {
    const U address = reinterpret_cast<U>(command);
    const U wrapper_address = reinterpret_cast<U>(wrapper);
    put(address, fake_image + kIncomingActionCommandVtable);
    put(address + 0x28, *recipient);
    put(address + 0x2c, get<U>(wrapper_address + 8));
    put(address + 0x34, decision);
    put(address + 0x38, mode);
    ++incoming_command_ctors;
    last_response_status = decision;
    last_response_mode = mode;
    return command;
}

bool fake_incoming_action_visible(void*) { return incoming_displayable; }

bool fake_incoming_class_reject(void*) { return incoming_class_reject; }

bool fake_incoming_context_reject(void*) { return incoming_context_reject; }

bool fake_incoming_action_eligible(void* action) {
    return get<int>(reinterpret_cast<U>(action) + 8) == kAskMilitaryAccess && incoming_ui;
}

bool fake_incoming_can_execute(void* command, void*) {
    ++can_execute_calls;
    const U address = reinterpret_cast<U>(command);
    const int decision = get<int>(address + 0x34);
    return (decision == 1 || decision == 2) && get<U>(address + 0x2c) != 0 &&
        incoming_can_execute;
}

void* fake_incoming_command_destroy(void* object, unsigned int) {
    engine_free(object);
    return nullptr;
}

void* fake_destroy_for_post(void* object, unsigned int mode) {
    const U address = reinterpret_cast<U>(object);
    if (get<U>(address) == fake_image + kDiplomaticActionCommandVtable)
        return fake_outgoing_command_destroy(object, mode);
    return fake_incoming_command_destroy(object, mode);
}

bool fake_post(void*, void* command, unsigned char flag) {
    ++posts;
    last_post_flag = flag;
    if (!post_accept) {
        // The native Post path owns and destroys a rejected command as well.
        fake_destroy_for_post(command, 1);
        return false;
    }
    queued_command = reinterpret_cast<U>(command);
    return true;
}

void hook(U rva, auto function) {
    const U target = reinterpret_cast<U>(function);
    unsigned char bytes[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    std::memcpy(bytes + 2, &target, sizeof(target));
    std::memcpy(reinterpret_cast<void*>(fake_image + rva), bytes, sizeof(bytes));
}

U make_country(int index) {
    const U result = engine_allocate(0x1100);
    put(result, fake_image + kCountryVtable);
    put(result + 8, index);
    NativeString name{};
    std::memcpy(name.inline_data, index == 16 ? "ITA" : "GER", 3);
    name.size = 3;
    put(result + 0x10, name);
    return result;
}

U make_manager(int owner) {
    const U result = engine_allocate(0x80);
    put(result, fake_image + kIncomingManagerVtable);
    put(result + 0x20, owner);
    return result;
}

U make_diplomacy() {
    const U result = engine_allocate(0x80);
    put(result, fake_image + kDiplomacyVtable);
    return result;
}

void set_vector(U owner, U offset, U data, int capacity, int count) {
    put(owner + offset, data);
    put(owner + offset + 8, capacity);
    put(owner + offset + 12, count);
}

void reset_manager(U manager, U data) {
    set_vector(manager, 8, data, 0, 0);
}

void set_incoming(U manager, U data, U wrapper, int count) {
    put(data, wrapper);
    set_vector(manager, 8, data, count, count);
}

std::pair<U, U> make_request(int actor, int recipient, int type = kAskMilitaryAccess) {
    const U wrapper = engine_allocate(0x80);
    const U action = engine_allocate(0x78);
    const U key = engine_allocate(0x20);
    put(key, std::uint32_t{0x1268});
    put(key + 4, std::uint32_t{0x10001});
    put(wrapper, fake_image + kIncomingRequestVtable);
    put(wrapper + 8, key);
    put(wrapper + 0x18, action);
    put(action, type == kAskMilitaryAccess ? fake_image + kMilitaryAccessActionVtable
                                           : fake_image + 0x2a0a000);
    put(action + 8, type);
    put(action + 0x14, actor);
    put(action + 0x1c, recipient);
    put(action + 0x30, 60793795);
    put(action + 0x72, static_cast<unsigned char>(1));
    return {wrapper, action};
}

void setup() {
    fake_image = reinterpret_cast<U>(VirtualAlloc(nullptr, 0x3400000, MEM_RESERVE | MEM_COMMIT,
                                                   PAGE_EXECUTE_READWRITE));
    check(fake_image != 0, "fake image");
    runtime.image = fake_image;
    hook(0x1168ae0, fake_parse_tag);
    hook(0xc07690, fake_country_lookup);
    hook(0xb8e400, fake_get_queue);
    hook(0x25a01dc, fake_allocate);
    hook(0x1181a30, fake_action_ctor);
    hook(0x11c35c0, fake_outgoing_eligible);
    hook(0x1180ee0, fake_outgoing_command_ctor);
    hook(0x11c2420, fake_outgoing_can_execute);
    hook(0x1183a00, fake_outgoing_action_destroy);
    hook(0x1183a40, fake_destroy_for_post);
    hook(0xe22190, fake_incoming_command_destroy);
    hook(0x11cf240, fake_incoming_command_ctor);
    hook(0x11f08a0, fake_incoming_can_execute);
    hook(0x11c92f0, fake_incoming_action_visible);
    hook(0x11d530, fake_incoming_class_reject);
    hook(0xb8a120, fake_incoming_context_reject);
    hook(0x11c22b0, fake_incoming_action_eligible);
    hook(0x22c4250, fake_post);

    state = engine_allocate(0x700);
    idler = engine_allocate(0x700);
    country_table = engine_allocate(17 * sizeof(U));
    fake_queue = engine_allocate(0x80);
    incoming_rows_ita = engine_allocate(4 * sizeof(U));
    incoming_rows_ger = engine_allocate(4 * sizeof(U));
    ita = make_country(16);
    ger = make_country(1);
    ita_manager = make_manager(16);
    ger_manager = make_manager(1);
    ita_diplomacy = make_diplomacy();
    ger_diplomacy = make_diplomacy();
    put(ita + 0xff8, ita_manager);
    put(ger + 0xff8, ger_manager);
    put(ita + 0xf88, ita_diplomacy);
    put(ger + 0xf88, ger_diplomacy);
    put(country_table + 16 * sizeof(U), ita);
    put(country_table + 1 * sizeof(U), ger);
    const U tag_database = engine_allocate(0x80), tag_strings = engine_allocate(17 * sizeof(NativeString));
    put(fake_image + 0x33df288, tag_database);
    put(tag_database, tag_strings); put(tag_database + 0xc, 17);
    put(tag_strings + 16 * 0x20, get<NativeString>(ita + 0x10));
    put(tag_strings + 1 * 0x20, get<NativeString>(ger + 0x10));
    // Real CCountry+0x10 is a localized display name, not the literal TAG.
    NativeString localized{}; std::memcpy(localized.inline_data, "\xe6\x84\x8f\xe5\xa4\xa7\xe5\x88\xa9", 9); localized.size = 9;
    put(ita + 0x10, localized);
    put(state + 0x310, country_table);
    put(state + 0x31c, 17);
    put(state + 0x520, 16);
    put(state + 0x468, 60793795);
    put(idler, fake_image + kIdlerVtable);
    put(idler + 0x6c1, static_cast<unsigned char>(1));
    put(fake_image + 0x33dd6b0, state);
    put(fake_image + 0x33ddb10, idler);
    reset_manager(ita_manager, incoming_rows_ita);
    reset_manager(ger_manager, incoming_rows_ger);
    set_vector(ita_diplomacy, 0x20, 0, 0, 0);
    set_vector(ger_diplomacy, 0x20, 0, 0, 0);
    attempts = iron::diplomacy_requests::AttemptGate{};
}

std::string call(std::string_view payload) {
    const iron::diplomacy_requests::Api api{
        &runtime, &attempts, read_pair, read_inbox, access_action, answer_request, read_sender_pair, country_identity};
    return iron::diplomacy_requests::command(api, payload);
}

std::string hex(U value) {
    std::ostringstream out;
    out << "0x" << std::hex << value;
    return out.str();
}

void check_contains(const std::string& value, const char* wanted, const char* message) {
    check(value.find(wanted) != value.npos, message);
}

#if !defined(IRON_DIPLOMACY_REQUESTS_V2_REGRESSION_ONLY)
void test_send_read_accept_and_relation() {
    const auto before = live_allocations.size();
    const std::string probe = call("probe_access 60793795 ITA GER");
    check_contains(probe, "\"action_constructed\":true", "outgoing probe constructs normal action");
    check_contains(probe, "\"command_constructed\":true", "outgoing probe constructs normal command");
    check_contains(probe, "\"normal_ui_available\":true", "outgoing action UI gate checked");
    check_contains(probe, "\"can_execute\":true", "outgoing command CanExecute checked");
    check_contains(probe, "\"posted\":false", "probe does not Post");
    check(posts == 0 && live_allocations.size() == before, "probe leaves engine and state unchanged");

    post_accept = false;
    const auto rejected = call("post_access 60793795 ITA GER");
    check_contains(rejected, "\"queue_accepted\":false", "engine rejection is reported");
    check(posts == 1 && live_allocations.size() == before, "engine rejection releases command ownership once");

    post_accept = true;
    const auto sent = call("post_access 60793795 ITA GER");
    check_contains(sent, "\"queue_accepted\":true", "normal command Post accepted");
    check_contains(sent, "\"recipient_request_readback\":\"not_checked\"", "send does not claim delivery");
    check(posts == 2 && last_post_flag == 0 && queued_command != 0,
          "outgoing action uses the normal Post route");
    const int command_count = outgoing_command_ctors;
    const auto duplicate = call("post_access 60793795 ITA GER");
    check_contains(duplicate, "earlier access request", "unresolved outgoing request is deduplicated");
    check(outgoing_command_ctors == command_count && posts == 2,
          "duplicate is stopped before native construction");

    put(state + 0x520, 1);
    const auto request = make_request(16, 1);
    incoming_wrapper = request.first;
    incoming_action = request.second;
    const auto unknown = make_request(1, 1, 0x7fff);
    const U mixed_rows = engine_allocate(2 * sizeof(U));
    put(mixed_rows, incoming_wrapper);
    put(mixed_rows + sizeof(U), unknown.first);
    set_vector(ger_manager, 8, mixed_rows, 2, 2);
    const auto inbox_json = call("inbox 60793795 GER");
    check_contains(inbox_json, "\"capture_complete\":false", "inbox does not claim all action types");
    check_contains(inbox_json, "\"all_diplomatic_inbox_complete\":false", "inbox completeness stays partial");
    check_contains(inbox_json, "\"native_count\":2", "native incoming count remains visible");
    check_contains(inbox_json, "\"unqualified_count\":1", "unsupported action is counted without details");
    check_contains(inbox_json, "\"private_terms_scope\":\"recipient_only\"", "request details are recipient-only");
    check_contains(inbox_json, hex(incoming_wrapper).c_str(), "recipient sees its exact request instance");
    check(inbox_json.find(hex(unknown.first)) == inbox_json.npos,
          "unsupported request handle stays private and undisclosed");
    put(incoming_rows_ger, unknown.first);
    set_vector(ger_manager, 8, incoming_rows_ger, 1, 1);
    const auto incomplete_inbox = call("inbox 60793795 GER");
    check_contains(incomplete_inbox, "\"unqualified_count\":1", "incomplete inbox is explicit");
    put(state + 0x520, 16);
    check_contains(call("post_access 60793795 ITA GER"), "earlier access request",
                   "unknown inbox rows do not clear an unresolved outgoing request");
    put(state + 0x520, 1);
    set_vector(ger_manager, 8, mixed_rows, 2, 2);
    check_contains(call("inbox 60793795 ITA"), "recipient-private diplomatic inbox unavailable",
                   "nonrecipient cannot read private inbox rows");

    const std::string prefix = "probe_reply 60793795 GER " + hex(incoming_wrapper) +
        " 16 " + hex(incoming_action) + " ask_military_access accept";
    const auto reply_probe = call(prefix);
    check_contains(reply_probe, "\"request_action_verified\":true", "reply binds wrapper and underlying action");
    check_contains(reply_probe, "\"posted\":false", "reply build does not Post");
    check(posts == 2 && last_response_status == 2 && last_response_mode == 0,
          "reply probe leaves queue untouched and uses native accept code");

    auto accept = prefix;
    accept.replace(0, std::string("probe_reply").size(), "post_reply");
    check_contains(call(accept), "\"queue_accepted\":true", "normal recipient response Post accepted");
    check(last_post_flag == 1 && last_response_status == 2,
          "accept follows the normal GUI response Post flag and code");
    const int reply_ctor_count = incoming_command_ctors;
    check_contains(call(accept), "already has a queued response", "same incoming instance is deduplicated");
    check(incoming_command_ctors == reply_ctor_count, "duplicate reply stops before command construction");

    reset_manager(ger_manager, incoming_rows_ger);
    const U access_ita = engine_allocate(0x30);
    const U access_ger = engine_allocate(0x30);
    put(access_ita, fake_image + kMilitaryAccessRelationVtable);
    put(access_ita + 0x10, 16); put(access_ita + 0x14, 1);
    put(access_ger, fake_image + kMilitaryAccessRelationVtable);
    put(access_ger + 0x10, 16); put(access_ger + 0x14, 1);
    const U access_ita_array = engine_allocate(sizeof(U));
    const U access_ger_array = engine_allocate(sizeof(U));
    put(access_ita_array, access_ita); put(access_ger_array, access_ger);
    set_vector(ita_diplomacy, 0x20, access_ita_array, 1, 1);
    set_vector(ger_diplomacy, 0x20, access_ger_array, 1, 1);
    const auto relation = call("read_access 60793795 ITA GER");
    check_contains(relation, "\"active\":true", "actor-owned requested relation establishes access");
}

void test_reject_unknown_stale_and_guards() {
    // A foreign or unknown request type is counted but its action identity is not exposed.
    put(state + 0x520, 1);
    attempts = iron::diplomacy_requests::AttemptGate{};
    const auto supported = make_request(16, 1);
    const auto unknown = make_request(1, 1, 0x7fff);
    const U both_rows = engine_allocate(2 * sizeof(U));
    put(both_rows, supported.first); put(both_rows + sizeof(U), unknown.first);
    set_vector(ger_manager, 8, both_rows, 2, 2);
    const auto inbox_json = call("inbox 60793795 GER");
    check_contains(inbox_json, "\"native_count\":2", "native inbox collection count is retained");
    check_contains(inbox_json, "\"unqualified_count\":1", "unsupported action is counted without disclosure");
    check(inbox_json.find(hex(unknown.first)) == inbox_json.npos,
          "unsupported instance handle is not exposed");

    const std::string reply_prefix = "post_reply 60793795 GER " + hex(supported.first) +
        " 16 " + hex(supported.second) + " ask_military_access ";
    const int before_posts = posts;
    const int before_ctors = incoming_command_ctors;
    check_contains(call(reply_prefix + "accept"), "\"queue_accepted\":true",
                   "accept request uses normal response command");
    check(last_response_status == 2 && last_response_mode == 0, "accept status and mode are qualified");

    attempts = iron::diplomacy_requests::AttemptGate{};
    const auto reject_request = make_request(16, 1);
    set_incoming(ger_manager, incoming_rows_ger, reject_request.first, 1);
    const std::string reject_prefix = "post_reply 60793795 GER " + hex(reject_request.first) +
        " 16 " + hex(reject_request.second) + " ask_military_access reject";
    check_contains(call(reject_prefix), "\"decision\":\"reject\"", "reject decision is explicit");
    check(last_response_status == 1 && last_response_mode == 0 && last_post_flag == 1,
          "reject follows the normal response code and Post flag");
    check(posts == before_posts + 2, "one accept and one reject command posted");

    attempts = iron::diplomacy_requests::AttemptGate{};
    const auto stale = call("post_reply 60793795 GER " + hex(reject_request.first) +
        " 1 " + hex(reject_request.second + 8) + " ask_military_access accept");
    check_contains(stale, "identity is absent", "changed action identity is rejected as stale");
    check(incoming_command_ctors == before_ctors + 2 && posts == before_posts + 2,
          "stale request creates and posts no command");

    const int ctor_count = incoming_command_ctors;
    incoming_can_execute = false;
    attempts = iron::diplomacy_requests::AttemptGate{};
    check_contains(call(reject_prefix), "CanExecute rejected response",
                   "native response CanExecute rejection is surfaced");
    check(incoming_command_ctors == ctor_count + 1 && posts == before_posts + 2,
          "CanExecute rejection releases response command without Post");
    incoming_can_execute = true;

    attempts = iron::diplomacy_requests::AttemptGate{};
    incoming_ui = false;
    check_contains(call(reject_prefix), "eligibility or acting-command CanExecute rejected",
                   "normal incoming action eligibility is required");
    check(posts == before_posts + 2, "ineligible incoming action never Posts");
    incoming_ui = true;

    attempts = iron::diplomacy_requests::AttemptGate{};
    const U duplicate_rows = engine_allocate(2 * sizeof(U));
    put(duplicate_rows, reject_request.first);
    put(duplicate_rows + sizeof(U), reject_request.first);
    set_vector(ger_manager, 8, duplicate_rows, 2, 2);
    const int before_duplicate_ctor = incoming_command_ctors;
    check_contains(call(reject_prefix), "recipient-private diplomatic inbox unavailable",
                   "duplicate native wrapper rows fail closed");
    check(incoming_command_ctors == before_duplicate_ctor && posts == before_posts + 2,
          "duplicate instance is rejected before construction or Post");

    attempts = iron::diplomacy_requests::AttemptGate{};
    const auto auto_reject = make_request(16, 1);
    set_incoming(ger_manager, incoming_rows_ger, auto_reject.first, 1);
    incoming_context_reject = true;
    const int before_auto_reject_posts = posts;
    const std::string auto_accept = "post_reply 60793795 GER " + hex(auto_reject.first) +
        " 16 " + hex(auto_reject.second) + " ask_military_access accept";
    check_contains(call(auto_accept), "eligibility or acting-command CanExecute rejected",
                   "native context gate prevents accepting an action the normal UI rejects");
    check(posts == before_auto_reject_posts && last_response_status == 2 && last_response_mode == 1,
          "forced rejection path cannot be posted as accept");
    const std::string auto_reject_payload = "post_reply 60793795 GER " + hex(auto_reject.first) +
        " 16 " + hex(auto_reject.second) + " ask_military_access reject";
    check_contains(call(auto_reject_payload), "\"normal_response_mode\":1",
                   "normal response mode is derived from the native context gate");
    check(last_response_status == 1 && last_response_mode == 1 && posts == before_auto_reject_posts + 1,
          "normal forced-reject response uses status 2 and its native mode");
    incoming_context_reject = false;

    outgoing_ui = false;
    put(state + 0x520, 16);
    attempts = iron::diplomacy_requests::AttemptGate{};
    set_vector(ita_diplomacy, 0x20, 0, 0, 0);
    set_vector(ger_diplomacy, 0x20, 0, 0, 0);
    const int old_posts = posts;
    const auto denied = call("post_access 60793795 ITA GER");
    check_contains(denied, "normal action conditions", "outgoing ordinary action gate is required");
    check(posts == old_posts, "outgoing action gate rejection does not Post");
    outgoing_ui = true;
}
#else
void test_v2_unqualified_inbox_keeps_outgoing_gate() {
    const auto sent = call("post_access 60793795 ITA GER");
    check_contains(sent, "\"queue_accepted\":true", "first request is queued");
    const int posts_after_send = posts;
    const int outgoing_ctors_after_send = outgoing_command_ctors;

    const auto unknown = make_request(16, 1, 0x7fff);
    set_incoming(ger_manager, incoming_rows_ger, unknown.first, 1);
    put(state + 0x520, 1);
    const auto inbox_json = call("inbox 60793795 GER");
    check_contains(inbox_json, "\"unqualified_count\":1",
                   "unsupported request is recorded without exposing its identity");
    check(inbox_json.find(hex(unknown.first)) == inbox_json.npos,
          "unsupported row handle remains undisclosed");

    put(state + 0x520, 16);
    const auto duplicate = call("post_access 60793795 ITA GER");
    check_contains(duplicate, "earlier access request",
                   "partial inbox evidence cannot release the unresolved send gate");
    check(posts == posts_after_send && outgoing_command_ctors == outgoing_ctors_after_send,
          "v2 duplicate guard stops before construction and Post");
}
#endif

void test_v3_followup_and_direction() {
    attempts = iron::diplomacy_requests::AttemptGate{};
    reset_manager(ger_manager, incoming_rows_ger);
    set_vector(ita_diplomacy, 0x20, 0, 0, 0);
    set_vector(ger_diplomacy, 0x20, 0, 0, 0);
    put(state + 0x520, 1);
    const auto req = make_request(16, 1);
    set_incoming(ger_manager, incoming_rows_ger, req.first, 1);
    const std::string suffix = "60793795 GER " + hex(req.first) + " 16 " + hex(req.second) + " ask_military_access ";
    const auto before = live_allocations.size();
    const int old_posts = posts;
    followup_allowed = false;
    const auto probe = call("probe_reply " + suffix + "accept");
    check_contains(probe, "\"followup_candidate_status\":2", "accept candidate uses effect-producing status 2");
    check_contains(probe, "\"followup_can_execute\":false", "followup native rejection remains observable");
    check(posts == old_posts && live_allocations.size() == before && get<int>(req.second + 0x68) == 0,
          "negative probe frees only owned clone and leaves inbox action unchanged");
    check_contains(call("post_reply " + suffix + "accept"), "follow-up", "failed followup prevents consuming real request");
    check(posts == old_posts && get<int>(req.second + 0x68) == 0 && live_allocations.size() == before,
          "failed followup creates no Post or live action mutation");
    followup_allowed = true;
    check_contains(call("probe_reply " + suffix + "accept"), "\"followup_can_execute\":true", "valid clone normal Can passes");
    check_contains(call("probe_reply " + suffix + "reject"), "\"response_status_code\":1", "reject is status1");
    check(posts == old_posts && get<int>(req.second + 0x68) == 0, "both response probes preserve real request");
    const U relation = engine_allocate(0x30), rows = engine_allocate(sizeof(U));
    put(relation, fake_image + kMilitaryAccessRelationVtable);
    put(relation + 0x10, 1); put(relation + 0x14, 16); put(rows, relation);
    set_vector(ger_diplomacy, 0x20, rows, 1, 1);
    const auto reverse = call("read_access 60793795 ITA GER");
    check_contains(reverse, "\"active\":false", "reverse permission is not requested permission");
    check_contains(reverse, "\"reverse_direction_matches\":1", "reverse remains separately visible");
    set_vector(ger_diplomacy, 0x20, 0, 0, 0);
    put(relation + 0x10, 16); put(relation + 0x14, 1);
    set_vector(ita_diplomacy, 0x20, rows, 1, 1);
    check_contains(call("read_access 60793795 ITA GER"), "\"active\":true", "one actor-owned relation suffices");
}

void test_v4_sender_and_tag() {
    attempts = iron::diplomacy_requests::AttemptGate{};
    put(state + 0x520, 16);
    set_vector(ita_diplomacy, 0x20, 0, 0, 0);
    set_vector(ger_diplomacy, 0x20, 0, 0, 0);
    const U saved_inbox = get<U>(ger + 0xff8), saved_diplomacy = get<U>(ger + 0xf88);
    put(ger + 0xff8, U{1}); put(ger + 0xf88, U{1});
    check_contains(call("read_outgoing 60793795 ITA GER"), "send_evidence_unavailable",
                   "restart/no send evidence stays unknown and recipient objects are not touched");
    put(ger + 0xff8, saved_inbox); put(ger + 0xf88, saved_diplomacy);
    check_contains(call("post_access 60793795 ITA GER"), "\"queue_accepted\":true", "actual Post records sender evidence");
    put(ger + 0xff8, U{1}); put(ger + 0xf88, U{1});
    check_contains(call("read_outgoing 60793795 ITA GER"), "queue_accepted_delivery_unknown",
                   "local successful Post does not claim send, delivery, pending or rejection");
    attempts.reconcile_inbox(1, {});
    check_contains(call("read_outgoing 60793795 ITA GER"), "\"local_queue_accepted\":true",
                   "private inbox reconciliation cannot change sender post evidence");
    const U relation = engine_allocate(0x30), rows = engine_allocate(sizeof(U));
    put(relation, fake_image + kMilitaryAccessRelationVtable);
    put(relation + 0x10, 16); put(relation + 0x14, 1); put(rows, relation);
    set_vector(ita_diplomacy, 0x20, rows, 1, 1);
    const auto active = call("read_outgoing 60793795 ITA GER");
    check_contains(active, "\"result\":\"effect_active\"", "own relation is observable without recipient objects");
    check_contains(active, "\"effect_attributed_to_local_request\":false", "active relation is not attributed to the local queue entry");
    put(ger + 0xff8, saved_inbox); put(ger + 0xf88, saved_diplomacy);
    put(state + 0x520, 1);
    check_contains(call("read_outgoing 60793795 ITA GER"), "unavailable", "other country cannot read sender results");
    const auto req = make_request(16, 1);
    set_incoming(ger_manager, incoming_rows_ger, req.first, 1);
    const auto inbox = call("inbox 60793795 GER");
    check_contains(inbox, "\"from_tag\":\"ITA\"", "requester country tag is discoverable");
    check_contains(inbox, "\"to_tag\":\"GER\"", "recipient country tag is explicit");
    const auto identity = call("country_identity 60793795 ITA");
    check_contains(identity, "\"tag\":\"ITA\"", "public identity shares exact inbox tag reader");
    const U database = get<U>(fake_image + 0x33df288), strings = get<U>(database);
    const auto correct = get<NativeString>(strings + 16 * 0x20);
    NativeString wrong{}; std::memcpy(wrong.inline_data, "GER", 3); wrong.size = 3;
    put(strings + 16 * 0x20, wrong);
    const auto unknown = call("inbox 60793795 GER");
    check_contains(unknown, "\"from_tag\":null", "roundtrip mismatch reports unknown without breaking core inbox");
    check_contains(unknown, hex(req.first).c_str(), "unknown auxiliary tag preserves exact request identity");
    check_contains(call("country_identity 60793795 ITA"), "\"tag_known\":false", "identity exposes unverified literal as unknown");
    put(strings + 16 * 0x20, correct);
}

void cleanup() {
    if (queued_command && live_allocations.contains(queued_command)) {
        fake_destroy_for_post(reinterpret_cast<void*>(queued_command), 1);
        queued_command = 0;
    }
    for (const U address : std::vector<U>(live_allocations.begin(), live_allocations.end())) {
        live_allocations.erase(address);
        std::free(reinterpret_cast<void*>(address));
    }
    VirtualFree(reinterpret_cast<void*>(fake_image), 0, MEM_RELEASE);
}
}

int main() {
    setup();
    const std::string status_json = callback(fake_image, "status");
    check_contains(status_json, "\"ready\":true", "v4 promotes the validated action slice");
    check_contains(status_json, "\"abi_ready\":true", "loaded sidecar status advertises its pinned operation path");
    check_contains(status_json, "\"action_date_semantics\":\"unknown\"",
                   "status does not reinterpret the action date");
#if defined(IRON_DIPLOMACY_REQUESTS_V2_REGRESSION_ONLY)
    check_contains(status_json, "native_diplomacy_requests_exp_v2",
                   "versioned status matches the new operation");
    test_v2_unqualified_inbox_keeps_outgoing_gate();
#else
    test_send_read_accept_and_relation();
    test_reject_unknown_stale_and_guards();
#endif
    test_v3_followup_and_direction();
    test_v4_sender_and_tag();
    cleanup();
#if defined(IRON_DIPLOMACY_REQUESTS_V2_REGRESSION_ONLY)
    std::cout << "Diplomacy request v2 regression host: incomplete-inbox dedup guard and unknown date semantics passed\n";
#else
    std::cout << "Diplomacy request v5 synthetic host: send, recipient inbox, accept/reject, relation readback, "
                 "ownership, duplicate, stale, scope and CanExecute checks passed\n";
#endif
}
