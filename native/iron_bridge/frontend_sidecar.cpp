#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <shellapi.h>
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace {
constexpr char game_hash[] = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
constexpr char operation[] = "native_frontend_v1";
constexpr std::uintptr_t application_slot = 0x3500298;
constexpr std::uintptr_t application_type = 0x2796308, frontend_idler_type = 0x29c6d60;
constexpr std::uintptr_t handler_type = 0x2a60908, main_type = 0x2adcdc8, setup_type = 0x2adc068;
constexpr std::uintptr_t menu_container_type = 0x2bbae40;
constexpr std::uintptr_t singleplayer_callback = 0x1d6db20, load_menu_callback = 0x1d6e0e0, new_menu_callback = 0x1d6e180;
std::uintptr_t image{};
std::string userdir;

std::string explicit_userdir() {
    int argc{};
    auto argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) return {};
    std::wstring value;
    constexpr std::wstring_view prefix = L"-userdir=";
    for (int i = 1; i < argc; ++i) {
        std::wstring_view arg{argv[i]};
        if (arg.starts_with(prefix)) {
            if (!value.empty()) { value.clear(); break; }
            value = arg.substr(prefix.size());
        }
    }
    LocalFree(argv);
    if (value.size() < 4 || value.size() > 32767 || value[1] != L':' ||
        (value[2] != L'/' && value[2] != L'\\')) return {};
    const auto n = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(),
                                      static_cast<int>(value.size()), nullptr, 0, nullptr, nullptr);
    if (n <= 0) return {};
    std::string result(static_cast<std::size_t>(n), '\0');
    return WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(),
                               static_cast<int>(value.size()), result.data(), n, nullptr, nullptr) == n
        ? result : std::string{};
}
std::string json_text(std::string_view content) {
    std::string out = "\"";
    for (const auto byte : content) {
        if (byte == '\\' || byte == '"') out += '\\';
        out += byte;
    }
    return out + '"';
}

template<class T>
bool read(std::uintptr_t address, T& value) {
    SIZE_T size{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(address),
                             &value, sizeof(value), &size) && size == sizeof(value);
}
std::uintptr_t pointer(std::uintptr_t address) {
    std::uintptr_t value{};
    return read(address, value) ? value : 0;
}
bool is(std::uintptr_t object, std::uintptr_t type) { return object && pointer(object) == image + type; }
bool visible_container(std::uintptr_t object) {
    unsigned char flags{};
    return is(object, menu_container_type) && read(object + 0xa5, flags) && (flags & 0x08) != 0;
}
enum class Scene { other, main, singleplayer, setup, load_browser, scenario, country_picker };
struct Menu {
    Scene scene = Scene::other;
    std::uintptr_t view{}, handler{}, window{};
};
Menu read_menu() {
    auto app = pointer(image + application_slot);
    if (!is(app, application_type)) return {};
    auto idler = pointer(app + 0x38);
    if (!is(idler, frontend_idler_type)) return {};
    auto handler = pointer(idler + 0x618);
    int index{};
    unsigned char suspended{};
    if (!is(handler, handler_type) || !read(handler + 0x70, index) ||
        !read(handler + 0x74, suspended) || suspended) return {};
    if (index == 1) {
        auto view = pointer(handler + 0x68);
        if (pointer(handler + 0x10) != view || !is(view, setup_type) ||
            pointer(view + 0x5d8) != idler || pointer(view + 0x5e0) != handler) return {};
        auto load = pointer(view + 0x3da0);
        if (is(load, 0x2b0fdf0) && pointer(load + 0x698) == idler &&
            visible_container(pointer(load + 0xe8))) return {Scene::load_browser, view, handler, load};
        auto scenario = pointer(view + 0x3dd8);
        if (is(scenario, 0x2b0ffb8) && pointer(scenario + 0xb38) == view &&
            visible_container(pointer(scenario + 0xb40))) return {Scene::scenario, view, handler, scenario};
        auto picker = pointer(view + 0x3db0);
        if (is(picker, 0x2b10040) && pointer(picker + 0xbc0) == view && pointer(picker + 0xbb8) == idler &&
            visible_container(pointer(picker + 0xbc8))) return {Scene::country_picker, view, handler, picker};
        return {Scene::setup, view, handler};
    }
    if (index == 9) {
        auto view = pointer(handler + 0x58);
        if (!is(view, main_type) || pointer(view + 0x4dc0) != idler ||
            pointer(view + 0x4dc8) != handler) return {};
        if (visible_container(pointer(view + 0x4de0))) return {Scene::main, view, handler};
        if (visible_container(pointer(view + 0x4e08))) return {Scene::singleplayer, view, handler};
    }
    return {};
}
std::string_view scene_name(Scene scene) {
    switch (scene) {
        case Scene::main: return "main";
        case Scene::singleplayer: return "singleplayer";
        case Scene::setup: return "setup";
        case Scene::load_browser: return "load_browser";
        case Scene::scenario: return "scenario";
        case Scene::country_picker: return "country_picker";
        default: return "unavailable";
    }
}
struct Route {
    std::string_view verb;
    Scene before;
    std::uintptr_t slot, callback;
};
constexpr Route routes[] = {
    {"open-singleplayer", Scene::main, 0x40, singleplayer_callback},
    {"open-load", Scene::singleplayer, 0x5930, load_menu_callback},
    {"open-new", Scene::singleplayer, 0x53a8, new_menu_callback},
};

bool safe_basename(std::string_view filename) {
    if (filename.size() < 6 || filename.size() > 96 || !filename.ends_with(".hoi4")) return false;
    const auto stem = filename.substr(0, filename.size() - 5);
    return std::all_of(stem.begin(), stem.end(), [](unsigned char c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
               (c >= '0' && c <= '9') || c == '_' || c == '-';
    });
}

struct NativeString { char small[16]; std::uint64_t size, capacity; };
std::string native_text(std::uintptr_t address) {
    NativeString text{};
    if (!read(address, text) || text.size == 0 || text.size > 96 ||
        text.size > text.capacity || text.capacity > 32768) return {};
    std::string name(static_cast<std::size_t>(text.size), '\0');
    if (text.capacity <= 15) memcpy(name.data(), text.small, name.size());
    else {
        const auto bytes = pointer(address);
        SIZE_T given{};
        if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(bytes),
                               name.data(), name.size(), &given) || given != name.size()) return {};
    }
    return name;
}
std::string record_name(std::uintptr_t data) {
    auto name = native_text(data + 0x20);
    return safe_basename(name) ? name : std::string{};
}
struct SaveRow { std::string name; std::uintptr_t data; int country; };
bool local_saves(std::uintptr_t window, std::vector<SaveRow>& out) {
    unsigned char cloud{};
    if (!window || !read(window + 0x100, cloud) || cloud) return false;
    int count{}, capacity{}, data_count{}, data_capacity{};
    const auto rows = pointer(window + 0x90), records = pointer(window + 0xa8);
    if (!read(window + 0x98, capacity) || !read(window + 0x9c, count) ||
        !read(window + 0xb0, data_capacity) || !read(window + 0xb4, data_count) ||
        count < 0 || count > capacity || count > 4096 || data_count < 0 ||
        data_count > data_capacity || data_count > 4096 || (count && (!rows || !records))) return false;
    for (int i = 0; i < count; ++i) {
        const auto item = pointer(rows + static_cast<std::uintptr_t>(i) * 8);
        if (!is(item, 0x27b89c8)) return false;
        const auto data = pointer(item + 0xb30);
        if (data < records || (data - records) % 0xe0 ||
            (data - records) / 0xe0 >= static_cast<std::uintptr_t>(data_count)) return false;
        unsigned char compatible{};
        std::uint32_t flags{};
        int country{};
        if (!read(data + 0x54, compatible) || !read(data + 0xb0, flags) ||
            !read(data + 0x58, country)) return false;
        if (compatible == 1 && !(flags & 1)) {
            auto name = record_name(data);
            if (!name.empty()) out.push_back({std::move(name), data, country});
        }
    }
    return true;
}

struct Bookmark { std::string key; int date{}; };
Bookmark bookmark(std::uintptr_t value) {
    unsigned char enabled{};
    int date{};
    if (!is(value, 0x2861578) || !read(value + 8, enabled) || !enabled ||
        !read(value + 0x178, date) || date <= 0) return {};
    auto name = native_text(value + 0x10);
    if (name.empty() || !std::all_of(name.begin(), name.end(), [](unsigned char c) {
            return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
                (c >= '0' && c <= '9') || c == '_' || c == '-';
        })) return {};
    return {std::move(name), date};
}
struct BookmarkRow { Bookmark mark; std::uintptr_t row; };
bool bookmark_rows(const Menu& menu, std::vector<BookmarkRow>& out) {
    if (menu.scene != Scene::scenario) return false;
    const auto rows = pointer(menu.window + 0xb18);
    int capacity{}, count{};
    if (!rows || !read(menu.window + 0xb20, capacity) || !read(menu.window + 0xb24, count) ||
        count < 0 || count > capacity || count > 128) return false;
    for (int i = 0; i < count; ++i) {
        const auto row = pointer(rows + static_cast<std::uintptr_t>(i) * 8);
        if (!is(row, 0x2b0f7e0) || pointer(row + 0x5a8) != menu.window) return false;
        auto mark = bookmark(pointer(row + 0x5b0));
        if (!mark.key.empty()) out.push_back({std::move(mark), row});
    }
    return true;
}

std::string country_tag(int index) {
    auto db = pointer(image + 0x33df288);
    auto table = pointer(db);
    int count{};
    if (index <= 0 || !table || !read(db + 0xc, count) || index >= count || count > 10000) return {};
    auto name = native_text(table + static_cast<std::uintptr_t>(index) * 0x20);
    if (name.size() != 3 || name.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") != name.npos) return {};
    return name;
}

struct CountryChoice { std::string tag; int index; std::uintptr_t row; };
bool country_rows(const Menu& menu, std::vector<CountryChoice>& out) {
    if (menu.scene != Scene::country_picker) return false;
    const auto world = pointer(image + 0x33dd6b0);
    auto table = pointer(world + 0x310);
    int total{};
    if (!is(world, 0x279f168) || !table || !read(world + 0x31c, total) || total < 1 || total > 4096) return false;
    // The major strip and the current native minor list may display the same
    // country. Keep one candidate, preferring the major strip.
    constexpr std::uintptr_t arrays[] = {0xb18, 0xb30, 0xb48};
    for (const auto offset : arrays) {
        const auto rows = pointer(menu.window + offset);
        int count{}, capacity{};
        if (!read(menu.window + offset + 8, capacity) || !read(menu.window + offset + 0xc, count) ||
            count < 0 || count > capacity || count > 4096 || (count && !rows)) return false;
        for (int i = 0; i < count; ++i) {
            const auto row = pointer(rows + static_cast<std::uintptr_t>(i) * 8);
            if (!is(row, offset == 0xb18 ? 0x2b0f958 : 0x2b0fa18) ||
                pointer(row + 0x20) != menu.window) return false;
            const auto entry = pointer(row + 0x30);
            int index{};
            if (!is(entry, 0x2861528) || !read(entry + 8, index)) return false;
            if (index <= 0 || index >= total) continue;  // "Other countries" is not itself a country.
            if (std::any_of(out.begin(), out.end(), [=](const auto& c) { return c.index == index; })) continue;
            const auto country = pointer(table + static_cast<std::uintptr_t>(index) * 8);
            int registered{}, states{};
            if (!is(country, 0x2864730) || !read(country + 8, registered) || registered != index ||
                !read(country + 0x484, states) || states <= 0) continue;
            auto tag = country_tag(index);
            if (!tag.empty()) out.push_back({std::move(tag), index, row});
        }
    }
    return true;
}

struct NewSetup { Bookmark selected; int player{}; };
NewSetup new_setup(const Menu& menu) {
    if (menu.scene != Scene::setup && menu.scene != Scene::country_picker) return {};
    const auto world = pointer(image + 0x33dd6b0);
    auto mark = bookmark(pointer(menu.view + 0x3d68));
    int date{}, player{}, shown{};
    std::uint32_t flags{};
    if (mark.key.empty() || !is(world, 0x279f168) ||
        !native_text(world + 0x30).empty() || !read(world + 0xc0, flags) || (flags & 1) ||
        !read(world + 0x468, date) || mark.date != date || !read(world + 0x520, player) || player < 0 ||
        !read(menu.view + 0x3d60, shown) || shown != player) return {};
    return {std::move(mark), player};
}

struct LoadedSetup { std::string filename; int date{}, player{}; };
LoadedSetup loaded_setup(const Menu& menu) {
    if (menu.scene != Scene::setup || !visible_container(pointer(menu.view + 0x5e8))) return {};
    auto lobby = pointer(menu.view + 0x3d70);
    auto world = pointer(image + 0x33dd6b0);
    int mode{}, date{}, player{}, selected{};
    std::uint32_t flags{};
    if (!is(lobby, 0x29e3ac0) || !read(lobby + 0x514, mode) || mode != 0 ||
        !is(world, 0x279f168) || !read(world + 0x468, date) || date <= 0 ||
        !read(world + 0x520, player) || player <= 0 || !read(world + 0x524, selected) ||
        (selected != 0 && selected != player) || !read(world + 0xc0, flags) || (flags & 1)) return {};
    return {record_name(world + 0x10), date, player};
}
bool positive(std::string_view value, int& target) {
    const auto parsed = std::from_chars(value.data(), value.data() + value.size(), target);
    return parsed.ec == std::errc{} && parsed.ptr == value.data() + value.size() && target > 0;
}

struct BasicRules { int difficulty{}, historical{}; };
bool basic_setup_rules(const Menu& menu, std::uintptr_t& settings, BasicRules& out) {
    if (menu.scene != Scene::setup || new_setup(menu).player <= 0 ||
        !visible_container(pointer(menu.view + 0x5e8))) return false;
    settings = pointer(menu.view + 0x3dd0);
    unsigned char historical{};
    if (!is(settings, 0x2b10160) || !visible_container(pointer(settings + 0x760)) ||
        pointer(settings + 0x720) != image + 0x1fba880 ||
        !read(settings + 0x768, out.difficulty) || out.difficulty < 0 || out.difficulty > 4 ||
        !read(settings + 0x76f, historical) || historical > 1) return false;
    out.historical = historical;
    return true;
}
bool basic_gameplay_rules(BasicRules& out) {
    const auto app = pointer(image + application_slot);
    const auto idler = pointer(image + 0x33ddb10);
    const auto world = pointer(image + 0x33dd6b0);
    return is(app, application_type) && is(idler, 0x29e58d8) && pointer(app + 0x38) == idler &&
        is(world, 0x279f168) && read(world + 0x630, out.difficulty) &&
        out.difficulty >= 0 && out.difficulty <= 4 && read(world + 0x638, out.historical) &&
        out.historical >= 0 && out.historical <= 1;
}
std::string rules_json(const BasicRules& state) {
    return "{\"difficulty\":" + std::to_string(state.difficulty) +
        ",\"historical_ai\":" + (state.historical ? "true" : "false") + "}";
}
bool nonnegative(std::string_view text, int& out) {
    auto parsed = std::from_chars(text.data(), text.data() + text.size(), out);
    return parsed.ec == std::errc{} && parsed.ptr == text.data() + text.size() && out >= 0;
}

#include "frontend_custom_rules_impl.hpp"
#include "frontend_map_country_impl.hpp"

std::string result(std::string_view verb) {
    const auto menu = read_menu();
    if (verb == "status") {
        auto loaded = loaded_setup(menu);
        auto fresh = new_setup(menu);
        auto answer = std::string("{\"ok\":true,\"operation\":\"native_frontend_v1\",\"scene\":") +
            json_text(scene_name(menu.scene)) + ",\"userdir\":" + (userdir.empty() ? "null" : json_text(userdir));
        answer += ",\"loaded_setup\":" + (loaded.filename.empty() ? std::string("null") :
            "{\"filename\":" + json_text(loaded.filename) + ",\"date_raw\":" + std::to_string(loaded.date) +
            ",\"country_index\":" + std::to_string(loaded.player) + "}");
        return answer + ",\"new_setup\":" + (fresh.selected.key.empty() ? std::string("null") :
            "{\"bookmark\":" + json_text(fresh.selected.key) + ",\"date_raw\":" + std::to_string(fresh.selected.date) +
            ",\"country_index\":" + std::to_string(fresh.player) + "}") + "}";
    }
    if (userdir.empty()) return "{\"ok\":false,\"error\":\"frontend requires an explicit private userdir\"}";
    if (verb == "custom-rules" || verb.starts_with("custom-rules ") || verb.starts_with("set-custom-rule "))
        return custom_rule_operation(menu, verb);
    if (verb.starts_with("map-country ") || verb.starts_with("open-country-map ") ||
        verb.starts_with("select-map-country "))
        return map_country_operation(menu, verb);
    if (verb == "gameplay-rules") {
        BasicRules rules;
        if (!basic_gameplay_rules(rules)) return "{\"ok\":false,\"error\":\"actual gameplay rules unavailable\"}";
        return "{\"ok\":true,\"rules\":" + rules_json(rules) + "}";
    }
    if (verb == "setup-rules" || verb.starts_with("set-setup-rule ")) {
        std::uintptr_t settings{};
        BasicRules before;
        if (!basic_setup_rules(menu, settings, before))
            return "{\"ok\":false,\"error\":\"new-game rule panel unavailable\"}";
        if (verb == "setup-rules") return "{\"ok\":true,\"rules\":" + rules_json(before) + "}";
        auto args = verb.substr(sizeof("set-setup-rule ") - 1);
        std::array<std::string_view, 5> fields{};
        for (std::size_t i = 0; i != fields.size(); ++i) {
            const auto split = args.find(' ');
            if ((split == args.npos) != (i + 1 == fields.size()))
                return "{\"ok\":false,\"error\":\"expected setting, old/new values, raw date and country\"}";
            fields[i] = args.substr(0, split);
            if (split != args.npos) args.remove_prefix(split + 1);
        }
        const bool historical = fields[0] == "historical_ai";
        const auto fresh = new_setup(menu);
        int old{}, target{}, date{}, player{};
        unsigned char locked{};
        const auto max = historical ? 1 : 4;
        if (!(historical || fields[0] == "difficulty") || !nonnegative(fields[1], old) ||
            !nonnegative(fields[2], target) || old == target || old > max || target > max ||
            !positive(fields[3], date) || !positive(fields[4], player) ||
            date != fresh.selected.date || player != fresh.player ||
            !read(settings + (historical ? 0x770 : 0x76e), locked) || locked ||
            old != (historical ? before.historical : before.difficulty))
            return "{\"ok\":false,\"error\":\"rule value, eligibility or new-game selection changed\"}";
        // Exact checkbox / difficulty menu callbacks. Start applies these
        // setup values to the game's ordinary configuration.
        constexpr std::uintptr_t difficulty_action[] = {0x1fbb760, 0x1fba6a0, 0x1fba950, 0x1fba860, 0x1fbb780};
        const auto action = historical ? 0x1fba880ULL : difficulty_action[target];
        reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + action)(settings);
        return "{\"ok\":true,\"submitted\":true,\"before\":" + rules_json(before) + "}";
    }
    if (verb == "bookmarks" || verb.starts_with("select-bookmark ")) {
        std::vector<BookmarkRow> rows;
        if (!bookmark_rows(menu, rows)) return "{\"ok\":false,\"error\":\"requires the actual scenario menu\"}";
        if (verb == "bookmarks") {
            std::string answer = "{\"ok\":true,\"bookmarks\":[";
            for (const auto& row : rows) {
                if (answer.back() != '[') answer += ',';
                answer += "{\"key\":" + json_text(row.mark.key) + ",\"date_raw\":" + std::to_string(row.mark.date) + "}";
            }
            return answer + "]}";
        }
        const auto args = verb.substr(sizeof("select-bookmark ") - 1);
        const auto split = args.find(' ');
        int date{};
        if (split == args.npos || !positive(args.substr(split + 1), date))
            return "{\"ok\":false,\"error\":\"expected bookmark key and raw date\"}";
        const auto matches = [&](const auto& row) { return row.mark.key == args.substr(0, split) && row.mark.date == date; };
        const auto row = std::find_if(rows.begin(), rows.end(), matches);
        if (row == rows.end() || std::count_if(rows.begin(), rows.end(), matches) != 1)
            return "{\"ok\":false,\"error\":\"exact native bookmark and date are not selectable\"}";
        const auto key = row->mark.key;
        // The ordinary bookmark-entry action selects and confirms the row.
        reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + 0x1fba610)(row->row);
        return "{\"ok\":true,\"submitted\":true,\"key\":" + json_text(key) +
            ",\"date_raw\":" + std::to_string(date) + "}";
    }
    if (verb == "countries" || verb.starts_with("select-country ")) {
        const auto fresh = new_setup(menu);
        std::vector<CountryChoice> choices;
        if (fresh.selected.key.empty() || !country_rows(menu, choices))
            return "{\"ok\":false,\"error\":\"requires the actual new-game country picker\"}";
        if (verb == "countries") {
            std::string answer = "{\"ok\":true,\"countries\":[";
            for (const auto& row : choices) {
                if (answer.back() != '[') answer += ',';
                answer += "{\"tag\":" + json_text(row.tag) + ",\"country_index\":" + std::to_string(row.index) + "}";
            }
            return answer + "]}";
        }
        const auto args = verb.substr(sizeof("select-country ") - 1);
        const auto split = args.find(' ');
        int date{};
        if (split == args.npos || !positive(args.substr(split + 1), date) || date != fresh.selected.date)
            return "{\"ok\":false,\"error\":\"country choice does not match the selected bookmark date\"}";
        const auto matches = [&](const auto& row) { return row.tag == args.substr(0, split); };
        const auto row = std::find_if(choices.begin(), choices.end(), matches);
        if (row == choices.end() || std::count_if(choices.begin(), choices.end(), matches) != 1 ||
            pointer(image + 0x30fd088) || pointer(menu.window + 0x18) != image + 0x1fba970)
            return "{\"ok\":false,\"error\":\"exact country is not selectable in the active picker\"}";
        // The game's own row-selection routine, then its normal confirm button.
        reinterpret_cast<void(__fastcall*)(std::uintptr_t, std::uintptr_t)>(image + 0x1fbbe10)(menu.window, row->row);
        if (pointer(menu.window + 0xbe8) != row->row)
            return "{\"ok\":false,\"error\":\"native picker did not select the requested country row\"}";
        reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + 0x1fba970)(menu.window);
        return "{\"ok\":true,\"submitted\":true,\"tag\":" + json_text(row->tag) +
            ",\"country_index\":" + std::to_string(row->index) + "}";
    }
    if (verb.starts_with("start-new ")) {
        auto args = verb.substr(sizeof("start-new ") - 1);
        auto first = args.find(' ');
        if (first == args.npos)
            return "{\"ok\":false,\"error\":\"expected bookmark key, raw date and country index\"}";
        const auto key = args.substr(0, first);
        args.remove_prefix(first + 1);
        const auto second = args.find(' ');
        int date{}, player{};
        const auto fresh = new_setup(menu);
        if (second == args.npos || !positive(args.substr(0, second), date) ||
            !positive(args.substr(second + 1), player) || fresh.selected.key != key ||
            fresh.selected.date != date || fresh.player != player || menu.scene != Scene::setup ||
            !visible_container(pointer(menu.view + 0x5e8)) || pointer(menu.view + 0x16a0) != image + 0x1d64ec0)
            return "{\"ok\":false,\"error\":\"new-game selection or stock start binding changed\"}";
        reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + 0x1d64ec0)(menu.view);
        return "{\"ok\":true,\"submitted\":true,\"key\":" + json_text(key) +
            ",\"date_raw\":" + std::to_string(date) + ",\"country_index\":" + std::to_string(player) + "}";
    }
    if (verb == "loaded-save-identity") {
        const auto loaded = loaded_setup(menu);
        const auto tag = country_tag(loaded.player);
        if (loaded.filename.empty() || tag.empty())
            return "{\"ok\":false,\"error\":\"actual normal local save and player are unavailable\"}";
        return "{\"ok\":true,\"tag\":" + json_text(tag) + ",\"filename\":" + json_text(loaded.filename) +
            ",\"date_raw\":" + std::to_string(loaded.date) + ",\"country_index\":" + std::to_string(loaded.player) + "}";
    }
    if (verb.starts_with("start-loaded ") || verb.starts_with("start-loaded-as ")) {
        const bool guarded = verb.starts_with("start-loaded-as ");
        auto fields = verb.substr(guarded ? sizeof("start-loaded-as ") - 1 : sizeof("start-loaded ") - 1);
        std::string_view tag;
        if (guarded) {
            const auto next = fields.find(' ');
            if (next == fields.npos)
                return "{\"ok\":false,\"error\":\"expected played country tag and loaded save identity\"}";
            tag = fields.substr(0, next);
            fields.remove_prefix(next + 1);
        }
        auto split = fields.find(' ');
        if (split == fields.npos) return "{\"ok\":false,\"error\":\"expected filename, raw date and country index\"}";
        auto name = fields.substr(0, split);
        fields.remove_prefix(split + 1);
        split = fields.find(' ');
        int date{}, player{};
        const auto loaded = loaded_setup(menu);
        if (split == fields.npos || !positive(fields.substr(0, split), date) ||
            !positive(fields.substr(split + 1), player) || !safe_basename(name) ||
            loaded.filename != name || loaded.date != date || loaded.player != player ||
            (guarded && (tag.size() != 3 || country_tag(loaded.player) != tag)) ||
            pointer(menu.view + 0x16a0) != image + 0x1d64ec0)
            return "{\"ok\":false,\"error\":\"loaded setup or stock start binding changed\"}";
        reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + 0x1d64ec0)(menu.view);
        return "{\"ok\":true,\"submitted\":true,\"filename\":" + json_text(name) + "}";
    }
    if (verb == "local-saves" || verb.starts_with("load-local ")) {
        std::vector<SaveRow> saves;
        if (menu.scene != Scene::load_browser || !local_saves(menu.window, saves))
            return "{\"ok\":false,\"error\":\"requires the active local save browser\"}";
        if (verb == "local-saves") {
            std::string answer = "{\"ok\":true,\"saves\":[";
            for (const auto& save : saves) {
                if (answer.back() != '[') answer += ',';
                answer += "{\"filename\":\"" + save.name + "\",\"country_index\":" + std::to_string(save.country) + "}";
            }
            return answer + "]}";
        }
        const auto filename = verb.substr(sizeof("load-local ") - 1);
        const auto row = std::find_if(saves.begin(), saves.end(), [&](const auto& s) { return s.name == filename; });
        if (!safe_basename(filename) || row == saves.end() ||
            std::count_if(saves.begin(), saves.end(), [&](const auto& s) { return s.name == filename; }) != 1 ||
            pointer(pointer(menu.window) + 0x10) != image + 0x1fbacb0)
            return "{\"ok\":false,\"error\":\"exact compatible local save is not selectable\"}";
        // CGameSetupMenuLoadWindow::OnLoad consumes the controller's current
        // CSaveGame record (including the stock country, compatibility and route).
        const auto name = row->name;
        reinterpret_cast<void(__fastcall*)(std::uintptr_t, std::uintptr_t)>(image + 0x1fbacb0)(menu.window, row->data);
        const auto next = read_menu();
        return "{\"ok\":true,\"submitted\":true,\"filename\":\"" + name +
            "\",\"scene_after_callback\":\"" + std::string(scene_name(next.scene)) + "\"}";
    }
    for (const auto& route : routes) {
        if (verb != route.verb) continue;
        if (menu.scene != route.before || pointer(menu.view + route.slot) != image + route.callback)
            return "{\"ok\":false,\"error\":\"expected active menu and matching stock action binding\"}";
        // Call the original, bound menu handler, not a synthesized input event.
        reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + route.callback)(menu.view);
        const auto next = read_menu();
        return std::string("{\"ok\":true,\"submitted\":true,\"scene_before\":\"") +
            std::string(scene_name(menu.scene)) + "\",\"scene_after_callback\":\"" +
            std::string(scene_name(next.scene)) + "\"}";
    }
    return "{\"ok\":false,\"error\":\"unsupported frontend operation\"}";
}
const char* __cdecl dispatch(std::uintptr_t base, const char* payload) {
    static thread_local std::string response;
    response = base == image && payload ? result(payload) : "{\"ok\":false,\"error\":\"image mismatch\"}";
    return response.c_str();
}
DWORD WINAPI initialize(void*) {
    auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != game_hash) return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x1d6db20, "48895c2418574883ec40488bf9e89e5f") ||
        !pin(image, 0x1d6e0e0, "48895c2410574883ec20488bd9488b89") ||
        !pin(image, 0x1d6e180, "40534883ec20488bd9488b89c04d0000") ||
        !pin(image, 0x1fbacb0, "48895c2408574883ec20807a5400488b") ||
        !pin(image, 0x1d64ec0, "48895c24185556574154415541564157") ||
        !pin(image, 0x1fba610, "48895c2408574883ec20488bb9a80500") ||
        !pin(image, 0x1fbad00, "48895c24104889742418574883ec2048") ||
        !pin(image, 0x1fbbe10, "48895c2408574883ec20488bf9488bda") ||
        !pin(image, 0x1fba970, "48895c2408555741564883ec40488bf9") ||
        !pin(image, 0x1d62110, "48895c240848896c2410488974242057") ||
        !pin(image, 0x1d648c0, "48895c24105556574154415541564157") ||
        !pin(image, 0x1fba880, "80b96f070000000f94c088816f070000") ||
        !pin(image, 0x1fbb760, "33d2c7816807000000000000e91f3f00") ||
        !pin(image, 0x1fba6a0, "ba01000000c7816807000001000000e9") ||
        !pin(image, 0x1fba950, "ba02000000c7816807000002000000e9") ||
        !pin(image, 0x1fba860, "ba03000000c7816807000003000000e9") ||
        !pin(image, 0x1fbb780, "ba04000000c7816807000004000000e9") ||
        !pin(image, 0x16dc920, "4533c9c6410800488d053a363801c741") ||
        !pin(image, 0x16df200, "40534883ec30837928ff488bd90f849a") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000") ||
        !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89d") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff")) return 13;
    userdir = explicit_userdir();
    return add(operation, dispatch);
}
}
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
