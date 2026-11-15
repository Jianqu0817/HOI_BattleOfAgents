#include "event_choice_validation.hpp"
#include <cassert>

using iron::events::choice::AttemptGate;
using iron::events::choice::AttemptKey;
using iron::events::choice::Witness;

static Witness generic_event() {
    Witness w{};
    w.date = 60764811; w.played = 11; w.scope_country = 11;
    w.pending_id = 430; w.origin_country = 7; w.option_index = 2;
    w.window = 0x15276605ba0ULL; w.event_handle = 0x1ae4c8200000032ULL;
    w.paused = true; w.window_present = true; w.registered = true;
    w.window_identity = true; w.popup_identity = true; w.event_identity = true;
    w.scope_identity = true; w.active = true; w.record_unique = true; w.option_unique = true;
    w.eligible = true; w.constructed = true; w.can_execute = true;
    w.event_key = "standard.42"; w.expected_event_key = "standard.42";
    w.option_key = "standard.42.c"; w.expected_option_key = "standard.42.c";
    return w;
}

int main() {
    auto w = generic_event();
    const auto current = [&] {
        return iron::events::choice::current_instance(
            w, 60764811, 11, 0x15276605ba0ULL, 0x1ae4c8200000032ULL, 430);
    };
    const auto executable = [&] {
        return iron::events::choice::executable_choice(
            w, 60764811, 11, 0x15276605ba0ULL, 0x1ae4c8200000032ULL, 430, 2);
    };
    assert(current());
    assert(executable());

    // A normal event is accepted by identity, not by a news.66 allowlist.
    w.event_key = "news.66";
    w.expected_event_key = "news.66";
    assert(current());
    w.event_key = "standard.42";
    w.expected_event_key = "standard.42";

    w.expected_event_key = "standard.43"; assert(!current()); w.expected_event_key = "standard.42";
    w.pending_id++; assert(!current()); w.pending_id--;
    w.date++; assert(!current()); w.date--;
    w.played = 7; assert(!current()); w.played = 11;
    w.scope_country = 7; assert(!current()); w.scope_country = 11;
    w.registered = false; assert(!current()); w.registered = true;
    w.active = false; assert(!current()); w.active = true;
    w.paused = false; assert(!current()); w.paused = true;
    w.record_unique = false; assert(!current()); w.record_unique = true;
    w.window_present = false; assert(!current()); w.window_present = true;

    w.expected_option_key = "standard.42.a"; assert(!executable());
    w.expected_option_key = "standard.42.c";
    w.option_unique = false; assert(!executable()); w.option_unique = true;
    w.eligible = false; assert(!executable()); w.eligible = true;
    w.constructed = false; assert(!executable()); w.constructed = true;
    w.can_execute = false; assert(!executable()); w.can_execute = true;

    assert(iron::events::choice::unique_pending_record(1, 1, true, true));
    assert(!iron::events::choice::unique_pending_record(2, 1, true, true));
    assert(!iron::events::choice::unique_pending_record(1, 2, true, true));
    assert(!iron::events::choice::unique_pending_record(1, 1, false, true));
    assert(!iron::events::choice::unique_pending_record(1, 1, true, false));

    AttemptGate gate;
    const AttemptKey key{60764811, 430, 0x1ae4c8200000032ULL};
    assert(!gate.contains(key));
    assert(gate.remember(key));
    assert(gate.contains(key));
    assert(!gate.remember(key)); // A second request cannot post another choice.
    assert(gate.size() == 1);
    gate.release(key); // Release only after independent readback sees resolution.
    assert(!gate.contains(key));
    assert(gate.remember(key));

    w.event_key = "standard.42";
    w.expected_event_key = "standard.42";
    const auto close = [&](bool absent, bool route) {
        return iron::events::choice::resolved_window(
            w, 60764811, 11, 0x15276605ba0ULL, 0x1ae4c8200000032ULL, 430, absent, route);
    };
    assert(close(true, true));
    assert(!close(false, true));
    assert(!close(true, false));
    return 0;
}
