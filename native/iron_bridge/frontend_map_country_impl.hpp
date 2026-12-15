// Setup-only country selection. Resolve an actual map province and call the
// same typed callback as the stock map, never construct a mouse event.
struct MapCountry {
    std::uintptr_t province{};
    int index{}, province_id{};
};

MapCountry resolve_map_country(const Menu& menu, std::string_view tag, int requested_province) {
    const auto world = pointer(image + 0x33dd6b0);
    const auto countries = pointer(world + 0x310);
    const auto provinces = pointer(world + 0x2b0);
    int country_count{}, province_count{};
    if (tag.size() != 3 || tag.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") != tag.npos ||
        !countries || !read(world + 0x31c, country_count) || country_count <= 1 || country_count > 4096 ||
        !provinces || !read(world + 0x2bc, province_count) || province_count <= 1 || province_count > 100000 ||
        requested_province >= province_count) return {};
    int index{};
    for (int i = 1; i < country_count; ++i) {
        const auto country = pointer(countries + static_cast<std::uintptr_t>(i) * 8);
        int registered{}, states{};
        if (!is(country, 0x2864730) || !read(country + 8, registered) || registered != i ||
            !read(country + 0x484, states) || states <= 0 || country_tag(i) != tag) continue;
        if (index) return {};
        index = i;
    }
    if (!index) return {};
    auto can_select = reinterpret_cast<bool(__fastcall*)(std::uintptr_t, const int*)>(image + 0x1d62110);
    const int start = requested_province ? requested_province : 1;
    const int stop = requested_province ? requested_province + 1 : province_count;
    for (int id = start; id < stop; ++id) {
        const auto province = pointer(provinces + static_cast<std::uintptr_t>(id) * 8);
        int actual{}, controller{};
        unsigned char land{};
        const auto geometry = pointer(province + 0xb8);
        if (!is(province, 0x29ee358) || !read(province + 0xa4, actual) || actual != id ||
            !geometry || !read(geometry + 0xd2, land) || land != 1 ||
            !read(province + 0x188, controller) || controller != index) continue;
        if (can_select(menu.view, reinterpret_cast<const int*>(province + 0x188)))
            return {province, index, id};
        return {};
    }
    return {};
}

std::uintptr_t other_country_row(const Menu& menu) {
    const auto rows = pointer(menu.window + 0xb18);
    int count{}, capacity{};
    if (!rows || !read(menu.window + 0xb20, capacity) || !read(menu.window + 0xb24, count) ||
        count <= 0 || count > capacity || count > 4096) return 0;
    std::uintptr_t result{};
    for (int i = 0; i < count; ++i) {
        const auto row = pointer(rows + static_cast<std::uintptr_t>(i) * 8);
        const auto entry = pointer(row + 0x30);
        int index{};
        if (!is(row, 0x2b0f958) || pointer(row + 0x20) != menu.window ||
            !is(entry, 0x2861528) || !read(entry + 8, index)) return 0;
        if (index != 0) continue;
        if (result) return 0;
        result = row;
    }
    return result;
}

std::string map_country_operation(const Menu& menu, std::string_view verb) {
    const auto fresh = new_setup(menu);
    const auto error = [](const char* text) {
        return std::string("{\"ok\":false,\"error\":") + json_text(text) + "}";
    };
    if (fresh.selected.key.empty() || fresh.player != 0 || pointer(image + 0x30fd088))
        return error("requires the matching unassigned new-game setup");
    if (verb.starts_with("open-country-map ")) {
        int date{};
        if (menu.scene != Scene::country_picker ||
            !positive(verb.substr(sizeof("open-country-map ") - 1), date) || date != fresh.selected.date ||
            pointer(menu.window + 0x18) != image + 0x1fba970)
            return error("the stock Other countries picker is not available for this date");
        const auto row = other_country_row(menu);
        if (!row) return error("the stock Other countries row was not found");
        reinterpret_cast<void(__fastcall*)(std::uintptr_t, std::uintptr_t)>(image + 0x1fbbe10)(menu.window, row);
        if (pointer(menu.window + 0xbe8) != row) return error("the stock Other countries row was not selected");
        reinterpret_cast<void(__fastcall*)(std::uintptr_t)>(image + 0x1fba970)(menu.window);
        return "{\"ok\":true,\"submitted\":true}";
    }
    const bool post = verb.starts_with("select-map-country ");
    auto args = verb.substr(post ? sizeof("select-map-country ") - 1 : sizeof("map-country ") - 1);
    const auto split = args.find(' ');
    if (split == args.npos) return error("expected country tag and raw date");
    const auto tag = args.substr(0, split);
    args.remove_prefix(split + 1);
    int date{}, expected_index{}, expected_province{};
    if (post) {
        const auto next = args.find(' ');
        if (next == args.npos || !positive(args.substr(0, next), date))
            return error("expected country tag, raw date, country index and province");
        args.remove_prefix(next + 1);
        const auto last = args.find(' ');
        if (last == args.npos || !positive(args.substr(0, last), expected_index) ||
            !positive(args.substr(last + 1), expected_province))
            return error("expected country tag, raw date, country index and province");
    } else if (!positive(args, date)) return error("expected country tag and raw date");
    if (date != fresh.selected.date ||
        (post && (menu.scene != Scene::setup || !visible_container(pointer(menu.view + 0x5e8)))) ||
        (!post && menu.scene != Scene::setup && menu.scene != Scene::country_picker))
        return error("the selected bookmark or map-selection scene changed");
    const auto target = resolve_map_country(menu, tag, expected_province);
    if (!target.province || (post && target.index != expected_index))
        return error("exact country and land province are not offered by the new-game map");
    if (post) {
        reinterpret_cast<void(__fastcall*)(std::uintptr_t, std::uintptr_t)>(image + 0x1d648c0)(
            menu.view, target.province);
    }
    return std::string("{\"ok\":true,") + (post ? "\"submitted\":true," : "") +
        "\"tag\":" + json_text(tag) + ",\"country_index\":" + std::to_string(target.index) +
        ",\"province_id\":" + std::to_string(target.province_id) + "}";
}
