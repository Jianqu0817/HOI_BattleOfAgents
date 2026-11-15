#define IRON_EVENTS_VERSION 4
#include "event_choice_sidecar.cpp"
#include <cassert>
#include <cstdlib>
#include <iostream>

namespace {
using U = std::uintptr_t;
U fake_state{}, fake_idler{}, fake_manager{}, fake_window{}, fake_event{};
U queued_command{};
bool native_eligible = true, native_can_execute = true, engine_accept = true;
int allocations{}, destructions{}, eligibility_calls{}, can_execute_calls{}, posts{}, dismissals{};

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

bool fake_eligible(void*, void*, unsigned char) {
    ++eligibility_calls;
    return native_eligible;
}

bool fake_can_execute(void*, void*) {
    ++can_execute_calls;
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
        // The pinned normal Post rejection path invokes the command destructor.
        fake_destroy(object, 1);
        return false;
    }
    // The normal queue owns accepted command memory; the host frees it only at teardown.
    queued_command = reinterpret_cast<U>(object);
    return true;
}

struct CallbackArgument { U reserved{}, option{}; };
void fake_dismiss(void* window, const CallbackArgument* argument) {
    assert(argument && argument->option == 0);
    ++dismissals;
    put(reinterpret_cast<U>(window) + 0x338, static_cast<unsigned char>(0));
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

std::string payload(const std::string& action, const std::string& event_key,
                    const std::string& option_key = "standard.42.b") {
    std::ostringstream out;
    out << action << " 60764811 11 " << hex(fake_window) << ' '
        << hex(get<std::uint64_t>(fake_event + 8)) << " 430";
    if (action == "probe" || action == "select")
        out << " 1 " << hex_text(event_key) << ' ' << hex_text(option_key);
    else out << ' ' << hex_text(event_key);
    return out.str();
}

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
    hook(0x12c7580, fake_dismiss);

    fake_state = allocate(0x700);
    fake_idler = allocate(0x700);
    fake_manager = allocate(0xe00);
    fake_window = allocate(0x1500);
    fake_event = allocate(0x500);
    const U scope_and_window = fake_window + 0x78;
    const U popup_entries = allocate(sizeof(U));
    const U pending_entries = allocate(0x38);
    const U option_entries = allocate(sizeof(U) * 2);
    const U option_a = allocate(0x220), option_b = allocate(0x220);

    put(image + 0x33dd6b0, fake_state);
    put(image + 0x33ddb10, fake_idler);
    put(image + 0x33dd099, static_cast<unsigned char>(0));
    put(fake_state + 0x468, 60764811);
    put(fake_state + 0x520, 11);
    put(fake_state + 0x560, pending_entries);
    put(fake_state + 0x568, 1);
    put(fake_state + 0x56c, 1);
    put(pending_entries, 430);
    put(pending_entries + 8, fake_event);
    put(pending_entries + 0x18, 7);
    put(fake_idler, image + 0x29e58d8);
    put(fake_idler + 0x6c1, static_cast<unsigned char>(1));
    put(fake_idler + 0x4f8, fake_manager);
    put(fake_manager, image + 0x29c7580);
    put(fake_manager + 0xd48, popup_entries);
    put(fake_manager + 0xd50, 1);
    put(fake_manager + 0xd54, 1);
    put(popup_entries, fake_window + 0x28);

    put(fake_window, image + 0x2a20830);
    put(fake_window + 0x28, image + 0x2a20858);
    put(fake_window + 0x58, fake_idler);
    put(fake_window + 0x60, 430);
    put(fake_window + 0x68, fake_event);
    put(fake_window + 0x70, 7);
    put(scope_and_window, image + 0x2852168);
    put(scope_and_window + 8, 11);
    put(fake_window + 0x338, static_cast<unsigned char>(1));
    put(fake_window + 0x13fc, static_cast<unsigned char>(0));

    put(fake_event, image + 0x2a16008);
    put(fake_event + 8, std::uint64_t{0x1ae4c8200000032ULL});
    put_string(fake_event + 0x20, "standard.42");
    put_string(fake_event + 0x40, "standard.42_aux");
    put(fake_event + 0x368, option_entries);
    put(fake_event + 0x370, 2);
    put(fake_event + 0x374, 2);
    put(option_entries, option_a);
    put(option_entries + 8, option_b);
    put(option_a, image + 0x2a15f68);
    put(option_b, image + 0x2a15f68);
    put_string(option_a + 0x178, "standard.42.a");
    put_string(option_b + 0x178, "standard.42.b");
    put(option_a + 0x1f0, 0);
    put(option_b + 0x1f0, 1);
}

void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAILED: " << message << '\n';
        std::abort();
    }
}

std::string invoke(const std::string& request) { return command(request.c_str()); }

void run() {
    const auto status_json = command("status");
    require(status_json.find("\"abi_ready\":true") != std::string::npos, "loaded-module ABI status");
    require(status_json.find("\"ready\":false") != std::string::npos, "live readiness remains false");
    require(status_json.find("\"all_country_queues\":false") != std::string::npos, "queue completeness limit");
    require(status_json.find("\"no_window_choices\":false") != std::string::npos, "no-window scope limit");

    setup();
    const int before_inspect_allocations = allocations;
    const auto inspection = invoke(payload("inspect", "standard.42"));
    require(inspection.find("standard.42.a") != std::string::npos &&
            inspection.find("standard.42.b") != std::string::npos &&
            inspection.find("\"eligible\":true") != std::string::npos &&
            inspection.find("\"can_execute\":true") != std::string::npos,
            "inspect qualifies all native event options");
    require(allocations == before_inspect_allocations + 2 && destructions == 2 && posts == 0,
            "inspect constructs and destroys each probe without posting");
    require(get<int>(fake_state + 0x56c) == 1 && get<unsigned char>(fake_window + 0x338) == 1,
            "inspect leaves native pending and window state unchanged");

    const int before_probe_allocations = allocations;
    const auto probe = invoke(payload("probe", "standard.42"));
    require(probe.find("\"eligible\":true") != std::string::npos &&
            probe.find("\"constructed\":true") != std::string::npos &&
            probe.find("\"can_execute\":true") != std::string::npos &&
            probe.find("\"posted\":false") != std::string::npos, "construct-only probe receipt");
    require(allocations == before_probe_allocations + 1 && destructions == 3 && posts == 0,
            "probe destroys temporary and never Posts");
    require(get<int>(fake_state + 0x56c) == 1 &&
            get<unsigned char>(fake_window + 0x338) == 1 &&
            get<int>(fake_state + 0x468) == 60764811 &&
            get<int>(fake_state + 0x520) == 11, "probe leaves native state unchanged");

    const int prior_allocations = allocations;
    const auto unknown_event = payload("probe", "standard.43");
    require(invoke(unknown_event).find("expected native event key") != std::string::npos,
            "unknown/stale event key rejected");
    const auto unknown_option = payload("probe", "standard.42", "standard.42.x");
    require(invoke(unknown_option).find("expected option index and native key") != std::string::npos,
            "unknown/stale option key rejected");
    require(allocations == prior_allocations, "identity mismatches do not construct commands");

    native_can_execute = false;
    const int before_rejected_can = destructions;
    const auto rejected_can = invoke(payload("select", "standard.42"));
    require(rejected_can.find("CanExecute rejected") != std::string::npos && posts == 0,
            "CanExecute rejection never reaches Post");
    require(destructions == before_rejected_can + 1 && get<int>(fake_state + 0x56c) == 1,
            "CanExecute rejection destroys command and leaves event pending");
    native_can_execute = true;

    native_eligible = false;
    const int before_rejected_eligibility = destructions;
    const auto rejected_eligibility = invoke(payload("select", "standard.42"));
    require(rejected_eligibility.find("CanExecute rejected") != std::string::npos && posts == 0 &&
            destructions == before_rejected_eligibility + 1,
            "native option ineligibility destroys command before Post");
    native_eligible = true;

    engine_accept = false;
    const int before_post_reject = destructions;
    const auto rejected_post = invoke(payload("select", "standard.42"));
    require(rejected_post.find("\"accepted\":false") != std::string::npos && posts == 1,
            "native Post refusal is reported");
    require(destructions == before_post_reject + 1 && queued_command == 0,
            "normal Post refusal owns destruction and is not double-freed");
    require(!posted.contains(attempt_key(Request{.date=60764811, .pending_id=430,
        .event_handle=0x1ae4c8200000032ULL})), "refused post does not enter duplicate gate");

    engine_accept = true;
    const int before_accept_destroy = destructions;
    const auto accepted_post = invoke(payload("select", "standard.42"));
    require(accepted_post.find("\"accepted\":true") != std::string::npos && posts == 2,
            "normal queue accepts generic event choice");
    require(queued_command != 0 && destructions == before_accept_destroy,
            "accepted command ownership transfers to the normal queue");
    const auto duplicate = invoke(payload("select", "standard.42"));
    require(duplicate.find("already posted") != std::string::npos && posts == 2,
            "second request cannot post the same pending instance");

    // The engine consumes the decision record first; the active popup remains until normal close.
    put(fake_state + 0x56c, 0);
    const int before_close_posts = posts;
    const auto close_probe = invoke(payload("probe_close", "standard.42"));
    require(close_probe.find("\"pending_record_absent\":true") != std::string::npos &&
            close_probe.find("\"native_dismiss_invoked\":false") != std::string::npos,
            "resolved window can be inspected without a side effect");
    require(get<unsigned char>(fake_window + 0x338) == 1 && dismissals == 0,
            "close probe leaves active window unchanged");
    const auto close = invoke(payload("close_resolved", "standard.42"));
    require(close.find("\"native_dismiss_invoked\":true") != std::string::npos &&
            close.find("\"active_after\":false") != std::string::npos,
            "resolved window uses the normal null-option close path");
    require(get<unsigned char>(fake_window + 0x338) == 0 && dismissals == 1 && posts == before_close_posts,
            "normal close deactivates popup without another selection Post");
    require(!posted.contains(attempt_key(Request{.date=60764811, .pending_id=430,
        .event_handle=0x1ae4c8200000032ULL})), "resolved readback releases duplicate gate");

    // The host stands in for the real queue's eventual command destruction.
    destroy_choice(reinterpret_cast<void*>(queued_command));
    queued_command = 0;
    require(destructions == before_accept_destroy + 1, "queue-owned command is destroyed once by its owner");
}
}

int main() {
    run();
    std::cout << "event choice synthetic host passed\n";
    return 0;
}
