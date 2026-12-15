#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <array>
#include <cstdint>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace {
using Address = std::uintptr_t;
constexpr const char* operation = "native_doctrine_actions_v2";
constexpr int xp_scale = 32768;
Address image{};

template <class T>
bool read(Address address, T& value) {
    SIZE_T transferred{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(address), &value,
                             sizeof(value), &transferred) && transferred == sizeof(value);
}

template <class T>
T engine(Address rva) {
    return reinterpret_cast<T>(image + rva);
}

void* ptr(Address address) {
    return reinterpret_cast<void*>(address);
}

bool typed(Address address, Address type) {
    Address vtable{};
    return address && read(address, vtable) && vtable == image + type;
}

std::string refuse(const char* reason) {
    return "{\"ok\":false,\"operation\":\"" + std::string(operation) +
           "\",\"posted\":false,\"error\":\"" + reason + "\"}";
}

bool key_character(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
           (c >= '0' && c <= '9') || c == '_';
}

bool definition_key(Address object, std::string& key) {
    using Name = const void* (__fastcall*)(void*);
    const auto stored = reinterpret_cast<Address>(engine<Name>(0x2541070)(ptr(object)));
    std::uint64_t size{}, capacity{};
    if (!stored || !read(stored + 0x10, size) || !read(stored + 0x18, capacity) ||
        size == 0 || size >= 128 || capacity < size) return false;
    Address data = stored;
    if (capacity > 15 && (!read(stored, data) || !data)) return false;
    key.resize(static_cast<std::size_t>(size));
    SIZE_T transferred{};
    return ReadProcessMemory(GetCurrentProcess(), ptr(data), key.data(), key.size(), &transferred) &&
        transferred == key.size() && std::all_of(key.begin(), key.end(), key_character);
}

struct Track {
    Address definition{};
    std::string key;
    std::string sub;
    int rewards{};
    std::int64_t mastery{}, bank{}, daily{};
    bool operator==(const Track&) const = default;
};

struct Folder {
    Address definition{}, grand{};
    std::string key, grand_key;
    std::vector<Track> tracks;
    bool operator==(const Folder&) const = default;
};

struct Snapshot {
    Address world{}, idler{}, country{}, status{};
    int actor{}, date{};
    std::array<std::int64_t, 3> xp{};
    std::vector<Folder> folders;
    bool operator==(const Snapshot&) const = default;
};

bool read_doctrine(std::string_view tag, Snapshot& out) {
    struct NativeString {
        char value[16]{};
        std::uint64_t size{}, capacity{15};
    } name;
    if (tag.size() != 3 || !std::all_of(tag.begin(), tag.end(), [](char c) { return c >= 'A' && c <= 'Z'; }))
        return false;
    std::copy(tag.begin(), tag.end(), name.value);
    name.size = tag.size();
    std::array<int, 4> country_ref{};
    using ParseTag = void* (__fastcall*)(void*, const NativeString*);
    engine<ParseTag>(0x1168ae0)(country_ref.data(), &name);

    int countries{}, country_index{}, status_count{}, status_actor{}, folder_count{};
    unsigned char paused{};
    Address country_table{}, manager{}, status_table{}, folder_table{}, xp{};
    if (!read(image + 0x33dd6b0, out.world) || !out.world ||
        !read(out.world + 0x520, out.actor) || out.actor <= 0 || country_ref[0] != out.actor ||
        !read(out.world + 0x468, out.date) || out.date <= 0 ||
        !read(image + 0x33ddb10, out.idler) || !typed(out.idler, 0x29e58d8) ||
        !read(out.idler + 0x6c1, paused) || paused != 1 ||
        !read(out.world + 0x310, country_table) || !country_table ||
        !read(out.world + 0x31c, countries) || out.actor >= countries ||
        !read(country_table + static_cast<Address>(out.actor) * 8, out.country) ||
        !typed(out.country, 0x2864730) || !read(out.country + 8, country_index) || country_index != out.actor ||
        !read(out.world + 0x400, manager) || !typed(manager, 0x29e1d98) ||
        !read(manager + 8, status_table) || !status_table ||
        !read(manager + 0x14, status_count) || out.actor >= status_count ||
        !read(out.country + 0x1588, xp) || !typed(xp, 0x2a234f0))
        return false;
    out.status = status_table + static_cast<Address>(out.actor) * 0xa0;
    if (!typed(out.status, 0x29e1d48) || !read(out.status + 8, status_actor) || status_actor != out.actor ||
        !read(out.status + 0x10, folder_table) || !folder_table ||
        !read(out.status + 0x1c, folder_count) || folder_count < 1 || folder_count > 32)
        return false;
    for (std::size_t i = 0; i < out.xp.size(); ++i) {
        if (!read(xp + 0x10 + i * 0x18, out.xp[i]) || out.xp[i] < 0) return false;
    }

    out.folders.clear();
    for (int index = 0; index < folder_count; ++index) {
        const Address row = folder_table + static_cast<Address>(index) * 0x50;
        Folder folder;
        Address owner{}, tracks{}, definitions{};
        int count{}, definition_count{};
        if (!typed(row, 0x29e1cf8) || !read(row + 0x30, owner) || owner != out.status ||
            !read(row + 8, folder.definition) || !typed(folder.definition, 0x2796f30) ||
            !definition_key(folder.definition, folder.key) || !read(row + 0x10, folder.grand) ||
            !read(row + 0x24, count) || count < 0 || count > 32 ||
            !read(row + 0x18, tracks) || (count && !tracks)) return false;
        if (folder.grand) {
            Address linked_folder{};
            if (!typed(folder.grand, 0x27970f0) || !definition_key(folder.grand, folder.grand_key) ||
                !read(folder.grand + 0x2f8, linked_folder) || linked_folder != folder.definition ||
                !read(folder.grand + 0x318, definitions) || !definitions ||
                !read(folder.grand + 0x324, definition_count) || definition_count != count) return false;
        } else if (count) {
            return false;
        }
        for (int slot = 0; slot < count; ++slot) {
            const Address track_row = tracks + static_cast<Address>(slot) * 0x60;
            Track track;
            Address sub{}, status_owner{}, folder_owner{};
            if (!typed(track_row, 0x29e1ca8) ||
                !read(track_row + 0x50, status_owner) || status_owner != out.status ||
                !read(track_row + 0x58, folder_owner) || folder_owner != row ||
                !read(definitions + static_cast<Address>(slot) * 8, track.definition) ||
                !typed(track.definition, 0x27973b0) || !definition_key(track.definition, track.key) ||
                !read(track_row + 8, sub) || !read(track_row + 0x10, track.rewards) || track.rewards < 0 ||
                !read(track_row + 0x18, track.mastery) || !read(track_row + 0x20, track.bank) ||
                !read(track_row + 0x28, track.daily)) return false;
            if (sub && (!typed(sub, 0x27972a0) || !definition_key(sub, track.sub))) return false;
            folder.tracks.push_back(std::move(track));
        }
        out.folders.push_back(std::move(folder));
    }
    return true;
}

struct Template {
    Address object{}, folder{};
    int xp_type{};
    std::string key;
};

bool catalog(bool sub, std::vector<Template>& out) {
    Address database{}, table{};
    int count{};
    if (!read(image + (sub ? 0x33dd2f0 : 0x33dd2e8), database) ||
        !typed(database, sub ? 0x2797380 : 0x27971d0) ||
        !read(database + 0x50, table) || !table || !read(database + 0x5c, count) ||
        count < 1 || count > 1024) return false;
    for (int i = 0; i < count; ++i) {
        Template definition;
        if (!read(table + static_cast<Address>(i) * 8, definition.object) ||
            !typed(definition.object, sub ? 0x27972a0 : 0x27970f0) ||
            !definition_key(definition.object, definition.key) ||
            !read(definition.object + 0x24, definition.xp_type) ||
            definition.xp_type < 1 || definition.xp_type > 3) return false;
        if (!sub && (!read(definition.object + 0x2f8, definition.folder) || !typed(definition.folder, 0x2796f30)))
            return false;
        out.push_back(std::move(definition));
    }
    return true;
}

struct Choice {
    bool sub{};
    std::string folder, track, key;
    int slot{}, type{}, price{};
    std::int64_t balance{};
};

Choice quote(const Snapshot& state, const Template& definition, const Folder& folder, int slot) {
    const bool sub = slot >= 0;
    using GrandPrice = int (__fastcall*)(void*, void*, void*);
    using SubPrice = int (__fastcall*)(void*, void*, void*, void*);
    const int price = sub
        ? engine<SubPrice>(0x14668b0)(ptr(state.status), ptr(definition.object), ptr(folder.definition), nullptr)
        : engine<GrandPrice>(0x1466660)(ptr(state.status), ptr(definition.object), nullptr);
    return {sub, folder.key, sub ? folder.tracks[static_cast<std::size_t>(slot)].key : "-",
            definition.key, slot, definition.xp_type, price,
            state.xp[static_cast<std::size_t>(definition.xp_type - 1)]};
}

using Discard = void (__fastcall*)(void*, unsigned);
using Can = bool (__fastcall*)(void*, void*);

struct Command {
    void* object{};
    Discard discard{};
    ~Command() { if (object) discard(object, 1); }
};

bool construct(const Snapshot& state, const Template& definition, const Folder& folder,
               const Choice& chosen, Command& command) {
    using Alloc = void* (__fastcall*)(std::size_t);
    using GrandConstructor = void* (__fastcall*)(void*, const int*, void*);
    using SubConstructor = void* (__fastcall*)(void*, const int*, int, void*, void*);
    command.discard = engine<Discard>(chosen.sub ? 0xe22190 : 0xe220f0);
    command.object = engine<Alloc>(0x25a01dc)(chosen.sub ? 0x40 : 0x38);
    if (!command.object) return false;
    const auto actor = reinterpret_cast<const int*>(state.world + 0x520);
    const auto built = chosen.sub
        ? engine<SubConstructor>(0x1b0fd60)(command.object, actor, chosen.slot,
            ptr(definition.object), ptr(folder.definition))
        : engine<GrandConstructor>(0x1b0fd20)(command.object, actor, ptr(definition.object));
    const auto address = reinterpret_cast<Address>(command.object);
    Address reference{}, target{};
    int actor_copy{}, slot{};
    if (built != command.object || !typed(address, chosen.sub ? 0x2aaa960 : 0x2aaa8a0) ||
        !read(address + 0x28, reference) || reference != (chosen.sub ? folder.definition : definition.object) ||
        !read(address + (chosen.sub ? 0x3c : 0x30), actor_copy) || actor_copy != state.actor) return false;
    return !chosen.sub || (read(address + 0x30, target) && target == definition.object &&
        read(address + 0x38, slot) && slot == chosen.slot);
}

bool eligible(const Template& item, const Folder& folder, int slot) {
    if (slot < 0) return !folder.grand && item.folder == folder.definition;
    using TrackMatch = bool (__fastcall*)(void*, void*);
    const auto& lookup = folder.tracks[static_cast<std::size_t>(slot)];
    return lookup.sub.empty() &&
        engine<TrackMatch>(0xa313c0)(ptr(item.object), ptr(lookup.definition));
}

bool can_execute(const Choice& choice, const Command& command) {
    return engine<Can>(choice.sub ? 0x1b10530 : 0x1b10310)(command.object, nullptr);
}

void optional_key(std::ostream& out, const std::string& key) {
    if (key.empty()) out << "null";
    else out << '"' << key << '"';
}

void choice_json(std::ostream& out, const Choice& q) {
    out << "\"kind\":\"" << (q.sub ? "sub" : "grand") << "\",\"folder\":\"" << q.folder
        << "\",\"track_key\":\"" << q.track << "\",\"doctrine_key\":\"" << q.key
        << "\",\"track_index\":" << q.slot << ",\"xp_type\":" << q.type
        << ",\"cost_xp\":" << q.price << ",\"before_xp_q15\":" << q.balance;
}

void current_json(std::ostream& out, const Snapshot& state) {
    out << "\"xp_q15\":[" << state.xp[0] << ',' << state.xp[1] << ',' << state.xp[2] << "],\"folders\":[";
    for (std::size_t i = 0; i < state.folders.size(); ++i) {
        if (i) out << ',';
        const auto& folder = state.folders[i];
        out << "{\"folder\":\"" << folder.key << "\",\"grand_doctrine\":";
        optional_key(out, folder.grand_key);
        out << ",\"tracks\":[";
        for (std::size_t j = 0; j < folder.tracks.size(); ++j) {
            if (j) out << ',';
            const auto& track = folder.tracks[j];
            out << "{\"track_key\":\"" << track.key << "\",\"sub_doctrine\":";
            optional_key(out, track.sub);
            out << ",\"rewards\":" << track.rewards << ",\"mastery_raw\":" << track.mastery
                << ",\"mastery_bank_raw\":" << track.bank << ",\"daily_mastery_raw\":" << track.daily << '}';
        }
        out << "]}";
    }
    out << ']';
}

bool list_choices(std::ostream& out, const Snapshot& state) {
    std::vector<Template> grand, sub;
    if (!catalog(false, grand) || !catalog(true, sub)) return false;
    bool first = true;
    out << ",\"choices\":[";
    for (const auto& folder : state.folders) {
        const auto& templates = folder.grand ? sub : grand;
        const int start = folder.grand ? 0 : -1;
        const int end = folder.grand ? static_cast<int>(folder.tracks.size()) : 0;
        for (int slot = start; slot < end; ++slot) {
            for (const auto& item : templates) {
                if (!eligible(item, folder, slot)) continue;
                const auto chosen = quote(state, item, folder, slot);
                if (chosen.price <= 0 || chosen.balance < static_cast<std::int64_t>(chosen.price) * xp_scale)
                    continue;
                Command probe;
                if (!construct(state, item, folder, chosen, probe)) return false;
                if (!can_execute(chosen, probe)) continue;
                if (!first) out << ',';
                first = false;
                out << '{';
                choice_json(out, chosen);
                out << '}';
            }
        }
    }
    out << ']';
    return true;
}

std::string dispatch(std::string_view request) {
    if (request == "status")
        return R"({"ok":true,"operation":"native_doctrine_actions_v2","ready":true,"normal_command_queue":true,"grand_unlock":true,"sub_unlock":true,"empty_slot_only":true,"xp_q15_scale":32768})";
    std::istringstream wire{std::string(request)};
    std::string verb, tag, extra;
    int date{};
    if (!(wire >> verb >> tag >> date)) return refuse("expected list/build/normalPost and frozen country/date");
    Snapshot before;
    if (!read_doctrine(tag, before) || date != before.date)
        return refuse("own paused doctrine inventory or frozen date unavailable");

    std::ostringstream out;
    if (verb == "list" && !(wire >> extra)) {
        out << "{\"ok\":true,\"operation\":\"" << operation << "\",\"country\":\"" << tag
            << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,";
        current_json(out, before);
        if (!list_choices(out, before)) return refuse("normal doctrine options unavailable");
        Snapshot after;
        if (!read_doctrine(tag, after) || after != before)
            return refuse("doctrine inventory changed during quote enumeration");
        out << '}';
        return out.str();
    }

    const bool post = verb == "normalPost";
    std::string kind, folder_key, track, doctrine;
    std::int64_t xp{};
    int price{};
    if ((!post && verb != "build") || !(wire >> kind >> folder_key >> track >> doctrine >> xp >> price) ||
        (wire >> extra) || (kind != "grand" && kind != "sub") || price <= 0)
        return refuse("invalid doctrine command or bound price");
    const bool sub = kind == "sub";
    const auto folder = std::find_if(before.folders.begin(), before.folders.end(),
        [&](const Folder& row) { return row.key == folder_key; });
    if (folder == before.folders.end() || (!sub && track != "-")) return refuse("unknown doctrine folder");
    int slot{-1};
    if (sub) {
        const auto selected = std::find_if(folder->tracks.begin(), folder->tracks.end(),
            [&](const Track& row) { return row.key == track; });
        if (selected == folder->tracks.end()) return refuse("unknown active doctrine track");
        slot = static_cast<int>(selected - folder->tracks.begin());
    }
    std::vector<Template> templates;
    if (!catalog(sub, templates)) return refuse("runtime doctrine catalog unavailable");
    const auto item = std::find_if(templates.begin(), templates.end(),
        [&](const Template& row) { return row.key == doctrine; });
    if (item == templates.end() || !eligible(*item, *folder, slot))
        return refuse("doctrine definition, folder or vacant track do not match");
    const auto quoted = quote(before, *item, *folder, slot);
    if (quoted.price != price || quoted.balance != xp || xp < static_cast<std::int64_t>(price) * xp_scale)
        return refuse("quoted native doctrine cost or own XP differs");

    Command cmd;
    if (!construct(before, *item, *folder, quoted, cmd)) return refuse("normal doctrine constructor mismatch");
    const bool can = can_execute(quoted, cmd);
    Snapshot after;
    const bool stable = read_doctrine(tag, after) && before == after &&
        quote(after, *item, *folder, slot).price == quoted.price;
    bool posted = false;
    bool accepted = false;
    if (can && stable && post) {
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = engine<Queue>(0xb8e400)(ptr(before.idler));
        if (!queue) return refuse("normal doctrine command queue unavailable");
        posted = true;
        accepted = engine<Post>(0x22c4250)(queue, cmd.object, 0);
        cmd.object = nullptr;
    }
    out << std::boolalpha << "{\"ok\":" << (can && stable && (!post || accepted))
        << ",\"operation\":\"" << operation << "\",\"country\":\"" << tag
        << "\",\"date_raw\":" << date << ',';
    choice_json(out, quoted);
    out << ",\"constructed_verified\":true,\"can_execute\":" << can
        << ",\"probe_snapshot_unchanged\":" << stable << ",\"posted\":" << posted
        << ",\"queue_accepted\":" << accepted << ",\"effect_verified\":false}";
    return out.str();
}

const char* __cdecl callback(Address base, const char* payload) {
    static thread_local std::string result;
    result = base == image ? dispatch(payload ? payload : "") : refuse("executable image mismatch");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto registration = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!registration) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) ||
        iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")
        return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430") ||
        !pin(image, 0x2541070, "8b4908e958dcffff") ||
        !pin(image, 0x1466660, "4d8bc84c8b82f8020000e991f7ffff") ||
        !pin(image, 0x14668b0, "e94bf5ffff") ||
        !pin(image, 0xa313c0, "486381040300004533c985c07e26") ||
        !pin(image, 0x1b0fd20, "488d0579abf900c64108004533c9c741") ||
        !pin(image, 0x1b0fd60, "4533d2c6410800c7410cffffffff488d") ||
        !pin(image, 0x1b10310, "48895c2410574883ec30488379280048") ||
        !pin(image, 0x1b10530, "48895c241048896c2418488974242057") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000") ||
        !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
        !pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9") ||
        !pin(image, 0xe22190, "40534883ec20488d0503d39701488bd9") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff"))
        return 13;
    return registration(operation, callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
