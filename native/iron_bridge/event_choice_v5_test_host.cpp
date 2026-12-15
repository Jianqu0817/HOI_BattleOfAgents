#define IRON_EVENTS_VERSION 5
#include "event_choice_sidecar.cpp"
#include <cassert>
#include <cstdlib>
#include <iostream>

namespace {
using U = std::uintptr_t;
U fake_state{}, fake_idler{}, fake_manager{}, fake_event{}, fake_scope{}, fake_other_scope{};
U fake_pending_record{}, fake_option{};
U queued_command{};
bool native_eligible = true, native_can_execute = true, engine_accept = true;
int allocations{}, destructions{}, eligibility_calls{}, can_execute_calls{}, constructors{}, posts{};
enum class Mutation { none, event_key, option_key, record_scope };
Mutation mutate_after_can_execute = Mutation::none;
constexpr int kDate = 60764811;
constexpr int kPlayed = 11;
constexpr int kPendingId = 430;
constexpr int kOrigin = 7;
constexpr int kEventRecordDate = 60764811;
constexpr std::uint64_t kEventHandle = 0x1ae4c8200000032ULL;

template<class T> void put(U address, T value) {
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
}

template<class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}

void put_string(U address, const std::string& value) {
    assert(value.size() <= 15);
    std::memset(reinterpret_cast<void*>(address), 0, 32);
    if (!value.empty()) std::memcpy(reinterpret_cast<void*>(address), value.data(), value.size());
    put(address + 16, static_cast<std::uint64_t>(value.size()));
    put(address + 24, std::uint64_t{15});
}

U allocate(std::size_t size) {
    ++allocations;
    return reinterpret_cast<U>(std::calloc(1, size));
}

void* fake_allocate(std::size_t size) { return reinterpret_cast<void*>(allocate(size)); }

void* fake_ctor(void* object, int id, void* event, void* origin_ref, void* scope_ref, int index) {
    ++constructors;
    const U p = reinterpret_cast<U>(object), e = reinterpret_cast<U>(event);
    const U origin_address = reinterpret_cast<U>(origin_ref), scope = reinterpret_cast<U>(scope_ref);
    put(p, image + 0x29b6ce0);
    put(p + 0x28, id);
    put(p + 0x2c, get<std::uint64_t>(e + 8));
    put(p + 0x34, get<int>(origin_address));
    put(p + 0x38, get<U>(scope));
    put(p + 0x40, get<int>(scope + 8));
    put(p + 0xe8, index);
    return object;
}

bool fake_eligible(void* option, void* scope, unsigned char mode) {
    ++eligibility_calls;
    assert(reinterpret_cast<U>(scope) == fake_scope);
    assert(mode == 0);
    assert(get<unsigned char>(reinterpret_cast<U>(option) + 0x1f5) == 0);
    return native_eligible;
}

bool fake_can_execute(void*, void*) {
    ++can_execute_calls;
    switch (mutate_after_can_execute) {
    case Mutation::event_key: put_string(fake_event + 0x20, "standard.43"); break;
    case Mutation::option_key: put_string(fake_option + 0x178, "stale.key"); break;
    case Mutation::record_scope: put(fake_pending_record + 0x10, fake_other_scope); break;
    case Mutation::none: break;
    }
    mutate_after_can_execute = Mutation::none;
    return native_can_execute;
}

void* fake_destroy(void* object, unsigned int) {
    ++destructions;
    std::free(object);
    return nullptr;
}

void* fake_queue(void*) { return reinterpret_cast<void*>(0x1234); }

bool fake_post(void*, void* object, unsigned char) {
    ++posts;
    if (!engine_accept) {
        // The normal queue consumes and destroys commands rejected by Post.
        fake_destroy(object, 1);
        return false;
    }
    // An accepted command belongs to the normal queue, not this sidecar.
    queued_command = reinterpret_cast<U>(object);
    return true;
}

template<class Function> void hook(U rva, Function function) {
    const U target = reinterpret_cast<U>(function);
    unsigned char bytes[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    std::memcpy(bytes + 2, &target, sizeof(target));
    std::memcpy(reinterpret_cast<void*>(image + rva), bytes, sizeof(bytes));
}

std::string hex(U value) {
    std::ostringstream out;
    out << std::hex << value;
    return out.str();
}

std::string hex_text(const std::string& value) {
    std::ostringstream out;
    for (const unsigned char c : value) out << std::hex << std::setw(2) << std::setfill('0')
                                           << static_cast<unsigned>(c);
    return out.str();
}

std::string payload(const std::string& action, const std::string& event_key = "standard.42",
                    const std::string& option_key = "standard.42.a", int option_index = 0,
                    U expected_scope = 0, int expected_origin = kOrigin,
                    int record_date = kEventRecordDate) {
    std::ostringstream out;
    const U scope = expected_scope ? expected_scope : fake_scope;
    out << action << ' ' << kDate << ' ' << kPlayed << ' ' << hex(kEventHandle) << ' '
        << kPendingId << ' ' << hex(scope) << ' ' << expected_origin << ' ' << record_date;
    if (action == "probe_record" || action == "select_record")
        out << ' ' << option_index << ' ' << hex_text(event_key) << ' ' << hex_text(option_key);
    else out << ' ' << hex_text(event_key);
    return out.str();
}

void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAILED: " << message << '\n';
        std::abort();
    }
}

std::string invoke(const std::string& request) { return command(request.c_str()); }

void setup() {
    image = reinterpret_cast<U>(VirtualAlloc(nullptr, 0x3400000, MEM_RESERVE | MEM_COMMIT,
                                             PAGE_EXECUTE_READWRITE));
    assert(image);
    hook(0x15d5110, fake_ctor);
    hook(0x15d66c0, fake_can_execute);
    hook(0x15d4f80, fake_eligible);
    hook(0xa58c10, fake_destroy);
    hook(0x25a01dc, fake_allocate);
    hook(0xb8e400, fake_queue);
    hook(0x22c4250, fake_post);

    fake_state = allocate(0x700);
    fake_idler = allocate(0x700);
    fake_manager = allocate(0xe00);
    fake_event = allocate(0x500);
    fake_scope = allocate(0xb0);
    fake_pending_record = allocate(0x38);
    const U option_entries = allocate(sizeof(U));
    fake_option = allocate(0x220);
    const U country_table = allocate(sizeof(U) * 12);
    const U country = allocate(0x100);
    fake_other_scope = allocate(0xb0);

    put(image + 0x33dd6b0, fake_state);
    put(image + 0x33ddb10, fake_idler);
    put(fake_state + 0x468, kDate);
    put(fake_state + 0x520, kPlayed);
    put(fake_state + 0x310, country_table);
    put(fake_state + 0x31c, 12);
    put(country_table + static_cast<U>(kPlayed) * 8, country);
    put(country, image + 0x2864730);
    put(country + 8, kPlayed);
    put(fake_state + 0x560, fake_pending_record);
    put(fake_state + 0x568, 1);
    put(fake_state + 0x56c, 1);
    put(fake_pending_record, kPendingId);
    put(fake_pending_record + 8, fake_event);
    put(fake_pending_record + 0x10, fake_scope);
    put(fake_pending_record + 0x18, kOrigin);
    put(fake_pending_record + 0x28, kEventRecordDate);

    put(fake_idler, image + 0x29e58d8);
    put(fake_idler + 0x6c1, static_cast<unsigned char>(1));
    put(fake_idler + 0x4f8, fake_manager);
    put(fake_manager, image + 0x29c7580);
    // No registered popups: this is deliberately the no-window path.
    put(fake_manager + 0xd48, static_cast<U>(0));
    put(fake_manager + 0xd50, 0);
    put(fake_manager + 0xd54, 0);

    put(fake_scope, image + 0x2852168);
    put(fake_scope + 8, kPlayed);
    put(fake_other_scope, image + 0x2852168);
    put(fake_other_scope + 8, kPlayed);
    put(fake_event, image + 0x2a16008);
    put(fake_event + 8, kEventHandle);
    put_string(fake_event + 0x20, "standard.42");
    put_string(fake_event + 0x40, "standard.42_aux");
    put(fake_event + 0x368, option_entries);
    put(fake_event + 0x370, 1);
    put(fake_event + 0x374, 1);
    put(option_entries, fake_option);
    put(fake_option, image + 0x2a15f68);
    put_string(fake_option + 0x178, "standard.42.a");
    put(fake_option + 0x1f0, 0);
    put(fake_option + 0x1f4, static_cast<unsigned char>(0));
    put(fake_option + 0x1f5, static_cast<unsigned char>(0));
}

void run() {
    const auto status_json = command("status");
    require(status_json.find("\"operation\":\"native_events_v5\"") != std::string::npos,
            "native v5 operation status");
    require(status_json.find("\"abi_ready\":true") != std::string::npos &&
            status_json.find("\"ready\":false") != std::string::npos,
            "ABI status stays distinct from live acceptance");
    require(status_json.find("\"registered_choices\":{\"availability\":\"experimental\"") !=
            std::string::npos, "registered-window choice status remains explicit");
    require(status_json.find("\"all_country_queues\":false") != std::string::npos &&
            status_json.find("\"no_window\":false") != std::string::npos &&
            status_json.find("\"non_country_no_window\":false") != std::string::npos,
            "status never claims queue completeness");
    require(status_json.find("\"audience\":\"admin_native_debug\"") != std::string::npos &&
            status_json.find("\"record_date_semantics\":\"unknown\"") != std::string::npos,
            "status keeps no-window result admin-only with date semantics unknown");

    setup();
    auto read_count = [&] { return get<int>(fake_state + 0x56c); };
    registered_windows_only = true;
    const auto windows_status = command("status");
    require(windows_status.find("\"live_validated\":true") != std::string::npos &&
            windows_status.find("\"registered_choices\":{\"availability\":\"ready\",\"ready\":true") != std::string::npos,
            "the registered-only profile reports the verified window choice scope");
    require(windows_status.find("\"no_window_country_scope_choices\":{\"availability\":\"unavailable\"") !=
            std::string::npos, "the registered-only profile advertises no record choices");
    const auto blocked_record = invoke(payload("select_record"));
    require(blocked_record.find("only registered event windows") != std::string::npos &&
            constructors == 0 && posts == 0 && read_count() == 1,
            "the registered-only profile refuses valid record identity before constructing or posting");
    registered_windows_only = false;
    const int before_inspect_allocations = allocations;
    const auto inspection = invoke(payload("inspect_record"));
    require(inspection.find("\"registered_window\":false") != std::string::npos &&
            inspection.find("standard.42.a") != std::string::npos &&
            inspection.find("\"eligibility_available\":true") != std::string::npos &&
            inspection.find("\"eligible\":true") != std::string::npos &&
            inspection.find("\"can_execute\":true") != std::string::npos,
            "inspect uses the heap record scope and normal event option core");
    require(allocations == before_inspect_allocations + 1 && destructions == 1 &&
            posts == 0 && read_count() == 1,
            "inspect constructs and destroys without Post or record mutation");

    const int before_probe_allocations = allocations;
    const auto probe = invoke(payload("probe_record"));
    if (probe.find("\"choice_allowed\":true") == std::string::npos ||
        probe.find("\"posted\":false") == std::string::npos || posts != 0)
        std::cerr << "probe receipt: " << probe << '\n';
    require(probe.find("\"choice_allowed\":true") != std::string::npos &&
            probe.find("\"posted\":false") != std::string::npos && posts == 0,
            "probe reports the native decision without posting");
    require(allocations == before_probe_allocations + 1 && destructions == 2 && read_count() == 1,
            "construct-only probe destroys its temporary and preserves pending record");

    const int before_bad_identity = constructors;
    require(invoke(payload("probe_record", "standard.43")).find("expected native event key") !=
            std::string::npos, "unknown event key is rejected");
    require(invoke(payload("probe_record", "standard.42", "standard.42.stale")).find(
            "expected option index and native key") != std::string::npos, "stale option key is rejected");
    require(invoke(payload("probe_record", "standard.42", "standard.42.a", 0,
            fake_other_scope)).find("scope pointer") != std::string::npos,
            "stale expected scope pointer is rejected");
    require(invoke(payload("probe_record", "standard.42", "standard.42.a", 0,
            fake_scope, kOrigin + 1)).find("origin") != std::string::npos,
            "stale origin country is rejected");
    require(invoke(payload("probe_record", "standard.42", "standard.42.a", 0,
            fake_scope, kOrigin, kEventRecordDate + 1)).find("record date") != std::string::npos,
            "stale record date is rejected");
    require(constructors == before_bad_identity && posts == 0,
            "identity and key mismatches never construct or Post commands");

    const U fake_window = allocate(0x1500);
    const U popup_entries = allocate(sizeof(U));
    put(fake_manager + 0xd48, popup_entries);
    put(fake_manager + 0xd50, 1);
    put(fake_manager + 0xd54, 1);
    put(popup_entries, fake_window + 0x28);
    put(fake_window, image + 0x2a20830);
    put(fake_window + 0x28, image + 0x2a20858);
    put(fake_window + 0x60, kPendingId);
    put(fake_window + 0x68, fake_event);
    require(invoke(payload("inspect_record")).find("already has a registered window") !=
            std::string::npos, "record path refuses an event with a registered window");
    put(fake_manager + 0xd48, static_cast<U>(0));
    put(fake_manager + 0xd50, 0);
    put(fake_manager + 0xd54, 0);

    put(fake_scope + 8, 7);
    require(invoke(payload("inspect_record")).find("current country scope") != std::string::npos,
            "wrong-country copied scope is rejected");
    put(fake_scope + 8, kPlayed);

    native_can_execute = false;
    const int before_can_reject = destructions;
    require(invoke(payload("select_record")).find("CanExecute rejected") != std::string::npos &&
            posts == 0 && destructions == before_can_reject + 1 && read_count() == 1,
            "native CanExecute refusal destroys temporary command and leaves record unresolved");
    native_can_execute = true;
    native_eligible = false;
    const int before_eligible_reject = destructions;
    require(invoke(payload("select_record")).find("CanExecute rejected") != std::string::npos &&
            posts == 0 && destructions == before_eligible_reject + 1,
            "native option ineligibility prevents Post and releases the command");
    native_eligible = true;

    put(fake_option + 0x1f4, static_cast<unsigned char>(1));
    put(fake_option + 0x1f5, static_cast<unsigned char>(1));
    const int prior_eligibility_calls = eligibility_calls;
    const auto gated_probe = invoke(payload("probe_record"));
    require(gated_probe.find("\"eligibility_available\":false") != std::string::npos &&
            gated_probe.find("\"eligible\":null") != std::string::npos &&
            gated_probe.find("\"choice_allowed\":false") != std::string::npos &&
            eligibility_calls == prior_eligibility_calls && posts == 0,
            "mode-gated option remains unqualified without the normal window mode byte");
    const int before_gate_reject = destructions;
    require(invoke(payload("select_record")).find("mode byte that is absent") != std::string::npos &&
            destructions == before_gate_reject + 1 && posts == 0,
            "mode-gated record option is refused and temporary command destroyed");
    put(fake_option + 0x1f4, static_cast<unsigned char>(0));
    put(fake_option + 0x1f5, static_cast<unsigned char>(0));

    const int before_fresh_rejections = destructions;
    mutate_after_can_execute = Mutation::event_key;
    require(invoke(payload("select_record")).find("expected native event key") != std::string::npos,
            "fresh event-key change is caught before Post");
    put_string(fake_event + 0x20, "standard.42");
    mutate_after_can_execute = Mutation::option_key;
    require(invoke(payload("select_record")).find("before queue Post") !=
            std::string::npos, "fresh option-key change is caught before Post");
    put_string(fake_option + 0x178, "standard.42.a");
    mutate_after_can_execute = Mutation::record_scope;
    require(invoke(payload("select_record")).find("scope pointer") != std::string::npos,
            "fresh record-scope pointer change is caught before Post");
    put(fake_pending_record + 0x10, fake_scope);
    require(destructions == before_fresh_rejections + 3 && posts == 0 && read_count() == 1,
            "fresh identity changes destroy temporary commands and leave the record pending");

    engine_accept = false;
    const int before_engine_reject = destructions;
    const auto refused_post = invoke(payload("select_record"));
    require(refused_post.find("\"accepted\":false") != std::string::npos && posts == 1,
            "normal queue rejection is separately reported");
    require(destructions == before_engine_reject + 1 && queued_command == 0 &&
            !posted.contains(attempt_key(Request{.date=kDate, .pending_id=kPendingId,
                .event_handle=kEventHandle})), "rejected Post is released by queue and not gated");

    engine_accept = true;
    const int before_accept_destroy = destructions;
    const auto accepted_post = invoke(payload("select_record"));
    require(accepted_post.find("\"accepted\":true") != std::string::npos && posts == 2,
            "normal queue accepts record-backed event choice");
    require(queued_command != 0 && destructions == before_accept_destroy && read_count() == 1,
            "accepted command ownership transfers to queue; core leaves pending record untouched");
    require(invoke(payload("select_record")).find("already posted") != std::string::npos && posts == 2,
            "same pending event instance cannot be posted twice");

    // The test host simulates independent native readback after the game consumes the record.
    put(fake_state + 0x56c, 0);
    require(invoke(payload("probe_record")).find("pending record is absent") != std::string::npos &&
            !posted.contains(attempt_key(Request{.date=kDate, .pending_id=kPendingId,
                .event_handle=kEventHandle})), "pending disappearance releases the duplicate gate");
    require(posts == 2 && get<U>(fake_manager + 0xd48) == 0 &&
            get<int>(fake_manager + 0xd54) == 0, "no-window route never creates or closes a registered popup");

    destroy_choice(reinterpret_cast<void*>(queued_command));
    queued_command = 0;
    require(destructions == before_accept_destroy + 1,
            "normal queue destroys accepted command exactly once at teardown");
}
}

int main() {
    run();
    std::cout << "event choice v5 synthetic host passed\n";
    return 0;
}
