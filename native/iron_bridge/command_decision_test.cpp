#include "command_decision.hpp"
#include <cassert>
#include <string>

namespace {
struct Fake {
    iron::decision::Snapshot snapshot;
    int command_calls{}, post_calls{};
    std::string reject_can_execute;
    bool accept_post{true}, duplicate{};
};

bool read_snapshot(void* context, std::string_view tag, iron::decision::Snapshot& out) {
    auto& fake = *static_cast<Fake*>(context);
    if (tag != fake.snapshot.tag) return false;
    out = fake.snapshot;
    return true;
}

bool run_command(void* context, const iron::decision::Snapshot&, const iron::decision::Item& item,
                 bool post, iron::decision::NativeResult& out) {
    auto& fake = *static_cast<Fake*>(context);
    ++fake.command_calls;
    out.constructed_verified = true;
    out.can_execute = item.id != fake.reject_can_execute;
    out.cost_known = true;
    out.cost_raw = item.id == "war_bonds" ? 5000000 : 10000000;
    if (fake.duplicate && post) { out.duplicate_blocked = true; return true; }
    if (post && out.can_execute) {
        ++fake.post_calls;
        out.posted = true;
        out.queue_accepted = fake.accept_post;
    }
    return true;
}

iron::decision::Api api(Fake& fake) { return {&fake, read_snapshot, run_command}; }

Fake dataset() {
    Fake fake;
    fake.snapshot.tag = "GER";
    fake.snapshot.native_database = 10;
    fake.snapshot.native_entries = 11;
    fake.snapshot.native_status = 12;
    fake.snapshot.country_index = 1;
    fake.snapshot.played_index = 1;
    fake.snapshot.date_raw = 60793429;
    fake.snapshot.political_power_raw = 150000;
    fake.snapshot.database_count = 8;
    fake.snapshot.paused = true;
    fake.snapshot.decisions = {
        {1, 1, "war_bonds", 101, false, true, false, false},
        {2, 2, "hidden_decision", 102, false, false, false, false},
        {3, 3, "taken_decision", 103, false, true, true, false},
        {4, 4, "timed_decision", 104, false, true, false, true},
        {5, 5, "mission_decision", 105, true, true, false, false},
        {6, 6, "targeted_candidate", 106, false, true, false, false},
        {7, 7, "DEBUG_MUN_fire_MUN_czech.3", 107, false, true, false, false},
    };
    return fake;
}
}

int main() {
    auto fake = dataset();
    auto call = api(fake);

    const auto list = iron::decision::command(call, "list GER");
    assert(list.find("\"ok\":true") != std::string::npos);
    assert(list.find("war_bonds") != std::string::npos);
    assert(list.find("hidden_decision") == std::string::npos);
    assert(list.find("taken_decision") == std::string::npos);
    assert(list.find("timed_decision") == std::string::npos);
    assert(list.find("mission_decision") == std::string::npos);
    assert(list.find("\"id\":\"targeted_candidate\"") == std::string::npos);
    assert(list.find("\"target_type\":\"unverified\"") != std::string::npos);
    assert(list.find("\"cost_raw\":5000000") != std::string::npos);
    assert(fake.command_calls == 1 && fake.post_calls == 0);

    const auto inspect = iron::decision::command(call, "inspect GER hidden_decision");
    assert(inspect.find("\"visible\":false") != std::string::npos);
    assert(inspect.find("\"can_execute\":false") != std::string::npos);
    assert(fake.post_calls == 0);
    assert(iron::decision::command(call, "inspect GER absent").find("not in native database") != std::string::npos);
    assert(iron::decision::command(call, "inspect GER mission_decision").find("mission decisions") != std::string::npos);
    const auto target = iron::decision::command(call, "inspect GER targeted_candidate");
    assert(target.find("\"target_type\":\"unverified\"") != std::string::npos);
    assert(iron::decision::command(call, "build GER 60793429 150000 targeted_candidate")
               .find("statically reviewed non-targeted slice") != std::string::npos);
    const auto dotted = iron::decision::command(call, "inspect GER DEBUG_MUN_fire_MUN_czech.3");
    assert(dotted.find("DEBUG_MUN_fire_MUN_czech.3") != std::string::npos);
    assert(dotted.find("\"target_type\":\"unverified\"") != std::string::npos);

    const auto build = iron::decision::command(call, "build GER 60793429 150000 war_bonds");
    assert(build.find("\"operation\":\"build\"") != std::string::npos);
    assert(build.find("\"constructed_verified\":true") != std::string::npos);
    assert(build.find("\"can_execute\":true") != std::string::npos);
    assert(build.find("\"posted\":false") != std::string::npos);
    assert(fake.post_calls == 0);
    assert(iron::decision::command(call, "build GER 60793428 150000 war_bonds").find("date changed") != std::string::npos);
    assert(iron::decision::command(call, "build GER 60793429 149999 war_bonds").find("political power changed") != std::string::npos);
    assert(iron::decision::command(call, "build GER 60793429 150000 mission_decision").find("mission decisions") != std::string::npos);

    const auto post = iron::decision::command(call, "post GER 60793429 150000 war_bonds");
    assert(post.find("\"operation\":\"post\"") != std::string::npos);
    assert(post.find("\"posted\":true") != std::string::npos);
    assert(post.find("\"queue_accepted\":true") != std::string::npos);
    assert(post.find("\"effect_observed\":false") != std::string::npos);
    assert(fake.post_calls == 1);

    fake.accept_post = false;
    const auto refused = iron::decision::command(call, "post GER 60793429 150000 war_bonds");
    assert(refused.find("\"ok\":false") != std::string::npos);
    assert(refused.find("\"posted\":true") != std::string::npos);
    assert(refused.find("\"queue_accepted\":false") != std::string::npos);

    fake.duplicate = true;
    const auto duplicate = iron::decision::command(call, "post GER 60793429 150000 war_bonds");
    assert(duplicate.find("duplicate decision post blocked") != std::string::npos);
    assert(iron::decision::command(call, "post GER 60793429 150000 unknown").find("not in native database") != std::string::npos);
    assert(iron::decision::command(call, "list GER 1").find("expected status") != std::string::npos);
    return 0;
}
