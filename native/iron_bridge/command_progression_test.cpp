#include "command_progression.hpp"

#include <algorithm>
#include <cassert>
#include <iterator>
#include <string>

#ifndef IRON_PROGRESSION_VERSION
#define IRON_PROGRESSION_VERSION 2
#endif

namespace {

struct Host {
    iron::ProgressionSnapshot state;
    int builds{};
    int posts{};
    bool engine_can_execute{true};
    bool queue_accept{true};
};

bool read_state(void* context, std::string_view tag, iron::ProgressionSnapshot& out) {
    const auto& host = *static_cast<Host*>(context);
    if (tag != host.state.country_tag) return false;
    out = host.state;
    return true;
}

bool lookup_focus(void*, const iron::ProgressionSnapshot& state, std::string_view id,
                 iron::ContinuousFocus& out) {
    const auto first = std::find_if(state.continuous_focuses.begin(), state.continuous_focuses.end(),
        [&](const auto& focus) { return focus.id == id; });
    if (first == state.continuous_focuses.end() ||
        std::find_if(std::next(first), state.continuous_focuses.end(),
            [&](const auto& focus) { return focus.id == id; }) != state.continuous_focuses.end()) return false;
    out = *first;
    return true;
}

bool command(void* context, const iron::ProgressionSnapshot&, const iron::ContinuousFocus* target,
             iron::ContinuousFocusAction action, bool post, iron::ProgressionCommandResult& out) {
    auto& host = *static_cast<Host*>(context);
    ++host.builds;
    out.constructed_verified = true;
    out.can_execute = host.engine_can_execute &&
        (action == iron::ContinuousFocusAction::drop || (target && target->palette_matches));
    if (!post || !out.can_execute) return true;
    out.posted = true;
    out.queue_accepted = host.queue_accept;
    if (!host.queue_accept) return true;
    ++host.posts;
    if (action == iron::ContinuousFocusAction::set) {
        host.state.has_continuous_focus = true;
        host.state.continuous_focus_id = target->id;
        host.state.has_regular_focus = false;
        host.state.regular_focus_id.clear();
    } else {
        host.state.has_continuous_focus = false;
        host.state.continuous_focus_id.clear();
    }
    return true;
}

Host make_host() {
    Host host;
    host.state.country_tag = "ITA";
    host.state.country = host.state.played = 12;
    host.state.date_raw = 60793790;
    host.state.paused = true;
    host.state.has_regular_focus = true;
    host.state.regular_focus_id = "ITA_regular_focus";
    host.state.political_power_raw = 60793790;
    host.state.continuous_focus_database_complete = true;
    host.state.continuous_focuses = {
        {0x1000, 0x5000, "continuous_air_production", "Air Production", true},
        {0x2000, 0x6000, "foreign_continuous_focus", "Foreign Focus", false},
    };
    return host;
}

}  // namespace

int main() {
    auto host = make_host();
    const iron::ProgressionApi api{&host, read_state, lookup_focus, command};

    const auto status = iron::progression_command(api, "status");
#if IRON_PROGRESSION_VERSION == 3 || IRON_PROGRESSION_VERSION == 4
#if IRON_PROGRESSION_VERSION == 4
    assert(status.find("\"operation\":\"native_progression_v4\"") != std::string::npos);
    assert(status.find("\"ready\":true") != std::string::npos);
    assert(status.find("\"live_validated\":true") != std::string::npos);
#else
    assert(status.find("\"operation\":\"native_progression_v3\"") != std::string::npos);
#endif
    assert(status.find("\"daily_cost_scale\":100000") != std::string::npos);
#else
    assert(status.find("\"operation\":\"native_progression_exp_v2\"") != std::string::npos);
    assert(status.find("\"continuous_focus_cost_known\":false") != std::string::npos);
#endif
#if IRON_PROGRESSION_VERSION != 4
    assert(status.find("\"ready\":false") != std::string::npos);
#endif

    const auto inspect = iron::progression_command(api, "inspect ITA");
    assert(inspect.find("\"political_power_raw\":60793790") != std::string::npos);
    assert(inspect.find("ITA_regular_focus") != std::string::npos);
    assert(inspect.find("continuous_air_production") != std::string::npos);
    assert(inspect.find("\"palette_matches\":false") != std::string::npos);
    assert(host.builds == 0 && host.posts == 0);

    const auto build = iron::progression_command(api,
        "set_build 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production");
    assert(build.find("\"constructed_verified\":true") != std::string::npos);
    assert(build.find("\"can_execute\":true") != std::string::npos);
    assert(build.find("\"posted\":false") != std::string::npos);
    assert(build.find("\"cost_raw\":null") != std::string::npos);
    assert(host.state.has_regular_focus && !host.state.has_continuous_focus);
    assert(host.builds == 1 && host.posts == 0);

    for (const auto& stale : {
            "set_post 60793789 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "set_post 60793790 WRONG - - 60793790 continuous_air_production",
            "set_post 60793790 ITA wrong_focus - 60793790 continuous_air_production",
            "set_post 60793790 ITA ITA_regular_focus wrong_cf 60793790 continuous_air_production",
            "set_post 60793790 ITA ITA_regular_focus - 60793789 continuous_air_production",
            "set_build 60793790 ITA ITA_regular_focus - 60793790 absent_focus"}) {
        const auto rejected = iron::progression_command(api, stale);
        assert(rejected.find("\"ok\":false") != std::string::npos);
    }
    assert(host.builds == 1 && host.posts == 0);

    const auto foreign = iron::progression_command(api,
        "set_build 60793790 ITA ITA_regular_focus - 60793790 foreign_continuous_focus");
    assert(foreign.find("\"constructed_verified\":true") != std::string::npos);
    assert(foreign.find("\"can_execute\":false") != std::string::npos);
    assert(foreign.find("\"posted\":false") != std::string::npos);
    assert(host.builds == 2 && host.posts == 0);

    host.engine_can_execute = false;
    const auto cannot_execute = iron::progression_command(api,
        "set_post 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production");
    assert(cannot_execute.find("\"can_execute\":false") != std::string::npos);
    assert(cannot_execute.find("\"posted\":false") != std::string::npos);
    assert(host.posts == 0);

    host.engine_can_execute = true;
    const auto posted = iron::progression_command(api,
        "set_post 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production");
    assert(posted.find("\"posted\":true") != std::string::npos);
    assert(posted.find("\"queue_accepted\":true") != std::string::npos);
    assert(posted.find("\"effect_verified\":false") != std::string::npos);
    assert(!host.state.has_regular_focus && host.state.has_continuous_focus);
    assert(host.state.continuous_focus_id == "continuous_air_production");
    assert(host.posts == 1);

    const auto duplicate_set = iron::progression_command(api,
        "set_build 60793790 ITA - continuous_air_production 60793790 continuous_air_production");
    assert(duplicate_set.find("already active") != std::string::npos);
    assert(host.builds == 4);

    const auto drop_build = iron::progression_command(api,
        "drop_build 60793790 ITA - continuous_air_production 60793790");
    assert(drop_build.find("\"constructed_verified\":true") != std::string::npos);
    assert(drop_build.find("\"posted\":false") != std::string::npos);
    assert(host.state.has_continuous_focus && host.posts == 1);
    const auto drop_post = iron::progression_command(api,
        "drop_post 60793790 ITA - continuous_air_production 60793790");
    assert(drop_post.find("\"posted\":true") != std::string::npos);
    assert(drop_post.find("\"effect_verified\":false") != std::string::npos);
    assert(!host.state.has_continuous_focus && host.posts == 2);
    assert(iron::progression_command(api, "drop_post 60793790 ITA - - 60793790")
               .find("no continuous focus is active") != std::string::npos);

    host.state.paused = false;
    assert(iron::progression_command(api,
        "set_build 60793790 ITA - - 60793790 continuous_air_production")
        .find("require a paused game") != std::string::npos);
    return 0;
}

