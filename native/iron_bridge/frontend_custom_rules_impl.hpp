// Included by frontend_sidecar.cpp inside its implementation namespace.
struct CustomOption { std::string key; int id{}; };
struct CustomRule {
    std::string key;
    int id{}, current{};
    std::vector<CustomOption> options;
};
struct CustomOverride { int rule{}, option{}; };
struct NativeArray { std::uintptr_t data{}; int capacity{}, count{}; };
bool sane_array(const NativeArray& data, int maximum) {
    return data.count >= 0 && data.count <= data.capacity && data.count <= maximum &&
        (!data.count || data.data);
}
bool custom_key(std::string_view key) {
    return !key.empty() && key.size() <= 96 &&
        key.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") == key.npos;
}

bool read_custom_rules(const Menu& menu, bool for_update, std::vector<CustomRule>& out) {
    const auto world = pointer(image + 0x33dd6b0);
    if (!is(world, 0x279f168)) return false;
    const bool setup = menu.scene == Scene::setup && new_setup(menu).player > 0;
    if (!setup) {
        if (for_update) return false;
        const auto app = pointer(image + application_slot);
        const auto idler = pointer(image + 0x33ddb10);
        if (!is(app, application_type) || !is(idler, 0x29e58d8) || pointer(app + 0x38) != idler) return false;
    }
    const auto rules = pointer(world + 0x440);
    const auto catalog = pointer(image + 0x33dd360);
    NativeArray definitions{}, overrides{};
    if (!is(catalog, 0x29b9790) || !is(rules, 0x29b9710) ||
        !read(catalog + 0x28, definitions) || !sane_array(definitions, 4096) ||
        !read(rules + 8, overrides) || !sane_array(overrides, 4096)) return false;
    std::vector<CustomOverride> entries(static_cast<std::size_t>(overrides.count));
    for (std::size_t i = 0; i < entries.size(); ++i)
        if (!read(overrides.data + i * sizeof(CustomOverride), entries[i])) return false;
    for (int i = 0; i < definitions.count; ++i) {
        const auto ptr = definitions.data + static_cast<std::uintptr_t>(i) * 0xd0;
        unsigned char enabled{};
        if (!is(ptr, 0x29b9670) || !read(ptr + 0xc9, enabled)) return false;
        if (enabled != 1) continue;

        auto key = native_text(ptr + 0x30);
        if (!custom_key(key)) continue;
        NativeArray choices{};
        int id{}, default_position{};
        if (!read(ptr + 8, id) || id < 0 || !read(ptr + 0x10, choices) ||
            !sane_array(choices, 1024) || !read(ptr + 0x28, default_position)) return false;
        const auto default_index = default_position == -1 ? 0 : default_position;
        if (default_index < 0 || default_index >= choices.count) continue;
        int current{};
        if (!read(choices.data + static_cast<std::uintptr_t>(default_index) * 0xa0 + 8, current)) return false;
        for (const auto& entry : entries) if (entry.rule == id) { current = entry.option; break; }

        CustomRule rule{std::move(key), id, current, {}};
        for (int j = 0; j < choices.count; ++j) {
            const auto option = choices.data + static_cast<std::uintptr_t>(j) * 0xa0;
            int option_id{};
            unsigned char available{};
            if (!is(option, 0x29b96c0) || !read(option + 8, option_id) ||
                !read(option + 0x98, available)) return false;
            auto label = native_text(option + 0x10);
            if (available == 1 && option_id >= 0 && custom_key(label))
                rule.options.push_back({std::move(label), option_id});
        }
        if (!rule.options.empty()) out.push_back(std::move(rule));
    }
    return true;
}

std::string custom_rows_json(const std::vector<CustomRule>& rows, std::string_view key) {
    auto answer = std::string("{\"ok\":true,\"rules\":[");
    for (const auto& rule : rows) {
        if (!key.empty() && rule.key != key) continue;
        if (answer.back() != '[') answer += ',';
        auto current = std::find_if(rule.options.begin(), rule.options.end(),
                                    [&](const auto& row) { return row.id == rule.current; });
        answer += "{\"key\":" + json_text(rule.key) + ",\"current\":" +
            (current == rule.options.end() ? "null" : json_text(current->key)) + ",\"options\":[";
        for (const auto& row : rule.options) {
            if (answer.back() != '[') answer += ',';
            answer += json_text(row.key);
        }
        answer += "]}";
    }
    return answer + "]}";
}

std::string custom_rule_operation(const Menu& menu, std::string_view verb) {
    const bool write = verb.starts_with("set-custom-rule ");
    std::vector<CustomRule> rows;
    if (!read_custom_rules(menu, write, rows))
        return "{\"ok\":false,\"error\":\"custom rules require the current normal setup or gameplay\"}";
    if (!write) {
        if (verb == "custom-rules") return custom_rows_json(rows, {});
        const auto key = verb.substr(sizeof("custom-rules ") - 1);
        if (!custom_key(key)) return "{\"ok\":false,\"error\":\"expected exact native rule key\"}";
        return custom_rows_json(rows, key);
    }
    std::array<std::string_view, 5> fields{};
    auto args = verb.substr(sizeof("set-custom-rule ") - 1);
    for (std::size_t i = 0; i != fields.size(); ++i) {
        const auto split = args.find(' ');
        if ((split == args.npos) != (i + 1 == fields.size()))
            return "{\"ok\":false,\"error\":\"expected rule, current/target options, raw date and country\"}";
        fields[i] = args.substr(0, split);
        if (split != args.npos) args.remove_prefix(split + 1);
    }
    int date{}, player{};
    const auto fresh = new_setup(menu);
    if (!positive(fields[3], date) || !positive(fields[4], player) ||
        date != fresh.selected.date || player != fresh.player)
        return "{\"ok\":false,\"error\":\"custom rule uses a different new-game selection\"}";
    const auto is_rule = [&](const auto& row) { return row.key == fields[0]; };
    const auto rule = std::find_if(rows.begin(), rows.end(), is_rule);
    if (rule == rows.end() || std::count_if(rows.begin(), rows.end(), is_rule) != 1)
        return "{\"ok\":false,\"error\":\"exact native rule is not available\"}";
    const auto is_target = [&](const auto& row) { return row.key == fields[2]; };
    auto current = std::find_if(rule->options.begin(), rule->options.end(),
                                [&](const auto& row) { return row.id == rule->current; });
    auto target = std::find_if(rule->options.begin(), rule->options.end(), is_target);
    if (current == rule->options.end() || current->key != fields[1] || target == rule->options.end() ||
        std::count_if(rule->options.begin(), rule->options.end(), is_target) != 1 || current->id == target->id)
        return "{\"ok\":false,\"error\":\"current or target native option changed\"}";

    constexpr std::uintptr_t command_type = 0x2a5ff68;
    using Construct = void*(__fastcall*)(void*, int, int);
    auto construct = reinterpret_cast<Construct>(image + 0x16dc920);
    alignas(16) std::array<unsigned char, 0x30> probe{};
    const auto probe_address = reinterpret_cast<std::uintptr_t>(construct(probe.data(), rule->id, target->id));
    if (!is(probe_address, command_type) || pointer(image + command_type + 0x48) != image + 0x16df200 ||
        !reinterpret_cast<bool(__fastcall*)(std::uintptr_t)>(image + 0x16df200)(probe_address))
        return "{\"ok\":false,\"error\":\"normal game-rule command is not eligible\"}";
    const auto idler = pointer(menu.view + 0x5d8);
    if (!is(idler, frontend_idler_type) || pointer(image + frontend_idler_type + 0x88) != image + 0xb8e400)
        return "{\"ok\":false,\"error\":\"normal frontend command queue is unavailable\"}";
    const auto queue = reinterpret_cast<void*(__fastcall*)(std::uintptr_t)>(image + 0xb8e400)(idler);
    if (!queue) return "{\"ok\":false,\"error\":\"normal frontend command queue is unavailable\"}";
    auto storage = reinterpret_cast<void*(__fastcall*)(std::size_t)>(image + 0x25a01dc)(0x30);
    if (!storage) return "{\"ok\":false,\"error\":\"normal game-rule allocation failed\"}";
    auto command = construct(storage, rule->id, target->id);
    const bool accepted = reinterpret_cast<bool(__fastcall*)(void*, void*, unsigned char)>(image + 0x22c4250)(
        queue, command, 0);
    if (!accepted) return "{\"ok\":false,\"error\":\"normal game-rule queue declined the command\"}";
    return "{\"ok\":true,\"submitted\":true,\"key\":" + json_text(rule->key) +
        ",\"before\":" + json_text(current->key) + ",\"option\":" + json_text(target->key) + "}";
}
