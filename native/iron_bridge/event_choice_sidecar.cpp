#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cstdint>
#include <cstring>
#include <iomanip>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#include "utf8_valid.hpp"
#include "event_choice_validation.hpp"
#include "event_choice_record_validation.hpp"

#ifndef IRON_EVENTS_VERSION
#define IRON_EVENTS_VERSION 3
#endif
#if IRON_EVENTS_VERSION == 3
#define IRON_EVENTS_OPERATION "native_events_v3"
#elif IRON_EVENTS_VERSION == 4
#define IRON_EVENTS_OPERATION "native_events_v4"
#elif IRON_EVENTS_VERSION == 5
#define IRON_EVENTS_OPERATION "native_events_v5"
#else
#error IRON_EVENTS_VERSION must be 3, 4, or 5
#endif

namespace {
using Address = std::uintptr_t;
Address image{};
#if IRON_EVENTS_VERSION >= 5
bool registered_windows_only{};
#endif
iron::events::choice::AttemptGate posted;
std::mutex posted_mutex;

template<class T> bool read(Address p, T& v) {
    SIZE_T n{};
    return p && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), &v,
                                  sizeof(v), &n) && n == sizeof(v);
}

bool pointer_is(Address p, Address expected) {
    Address actual{};
    return read(p, actual) && actual == expected;
}

struct NativeArray { Address data{}; int capacity{}, count{}; };

bool read_array(Address p, NativeArray& out, int maximum) {
    return read(p, out.data) && read(p + 8, out.capacity) && read(p + 12, out.count) &&
        out.count >= 0 && out.count <= maximum && out.capacity >= out.count &&
        out.capacity <= 65536 && (!out.count || out.data != 0);
}

bool array_values(const NativeArray& array, std::vector<Address>& out) {
    out.resize(static_cast<std::size_t>(array.count));
    SIZE_T n{};
    return !array.count || ReadProcessMemory(GetCurrentProcess(),
        reinterpret_cast<void*>(array.data), out.data(), out.size() * sizeof(Address), &n) &&
        n == out.size() * sizeof(Address);
}

bool read_string(Address p, std::string& value) {
    struct Layout { char inline_data[16]; std::uint64_t size, capacity; } s{};
    if (!read(p, s) || s.size > 4096 || s.size > s.capacity || s.capacity > 65536) return false;
    value.assign(static_cast<std::size_t>(s.size), '\0');
    if (!s.size) return true;
    if (s.capacity <= 15) {
        std::memcpy(value.data(), s.inline_data, value.size());
        return true;
    }
    Address data{};
    std::memcpy(&data, s.inline_data, sizeof(data));
    SIZE_T n{};
    return data && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
        value.data(), value.size(), &n) && n == value.size();
}

bool decode_hex(std::string_view encoded, std::string& value) {
    if (encoded.empty() || encoded.size() > 8192 || encoded.size() % 2) return false;
    auto nibble = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    value.clear();
    value.reserve(encoded.size() / 2);
    for (std::size_t i = 0; i < encoded.size(); i += 2) {
        const int hi = nibble(encoded[i]), lo = nibble(encoded[i + 1]);
        if (hi < 0 || lo < 0) return false;
        value.push_back(static_cast<char>((hi << 4) | lo));
    }
    return !value.empty();
}

std::string json_escape(std::string_view value) {
    std::ostringstream out;
    // Invalid UTF-8 is escaped byte-wise like the bridge quote(): a raw bad
    // byte would make the receipt unreadable and, cached under the request id,
    // permanently so.
    const bool unicode = iron::text::valid_utf8(value);
    for (const unsigned char c : value) {
        switch (c) {
        case '"': out << "\\\""; break;
        case '\\': out << "\\\\"; break;
        case '\b': out << "\\b"; break;
        case '\f': out << "\\f"; break;
        case '\n': out << "\\n"; break;
        case '\r': out << "\\r"; break;
        case '\t': out << "\\t"; break;
        default:
            if (c < 0x20 || (!unicode && c >= 0x80)) out << "\\u00" << std::hex << std::setw(2)
                               << std::setfill('0') << static_cast<unsigned>(c) << std::dec;
            else out << static_cast<char>(c);
        }
    }
    return out.str();
}

struct Request {
    std::string action, event_key, option_key;
    int date{}, played{}, pending_id{}, option_index{};
    Address window{}, scope{};
    int origin_country{}, record_date{};
    bool no_window{};
    std::uint64_t event_handle{};
};

struct Context {
    Address state{}, idler{}, manager{}, window{}, event{}, scope{}, record{};
    int date{}, played{}, pending_id{}, origin_country{}, scope_country{}, record_date{};
    std::uint64_t event_handle{};
    unsigned char paused{}, active{}, mode{};
    bool no_window{};
    NativeArray popups{}, pending_records{}, options{};
};

struct Option {
    Address address{};
    int index{};
    std::string key;
    unsigned char mode_value{}, mode_gate{};
};

struct Result {
    bool eligibility_available{true}, eligible{}, constructed{}, can_execute{};
};

std::string failure(std::string_view message) {
    return "{\"ok\":false,\"error\":\"" + json_escape(message) + "\"}";
}

bool parse_request(const char* payload, Request& request) {
    std::istringstream in(payload ? payload : "");
    std::string window_hex, handle_hex, event_key_hex, option_key_hex, extra;
    if (IRON_EVENTS_VERSION >= 4 && (in >> request.action) && request.action == "status")
        return !(in >> extra);
    in.clear();
    in.str(payload ? payload : "");
#if IRON_EVENTS_VERSION >= 5
    if ((in >> request.action) && (request.action == "inspect_record" ||
        request.action == "probe_record" || request.action == "select_record")) {
        std::string scope_hex;
        in.clear();
        in.str(payload ? payload : "");
        if (!(in >> request.action >> request.date >> request.played >> std::hex >> handle_hex
              >> std::dec >> request.pending_id >> std::hex >> scope_hex >> std::dec
              >> request.origin_country >> request.record_date)) return false;
        request.event_handle = std::stoull(handle_hex, nullptr, 16);
        request.scope = static_cast<Address>(std::stoull(scope_hex, nullptr, 16));
        request.no_window = true;
        if (request.action == "probe_record" || request.action == "select_record") {
            if (!(in >> request.option_index >> event_key_hex >> option_key_hex) || (in >> extra)) return false;
            return decode_hex(event_key_hex, request.event_key) &&
                   decode_hex(option_key_hex, request.option_key);
        }
        if (!(in >> event_key_hex) || (in >> extra)) return false;
        return decode_hex(event_key_hex, request.event_key);
    }
    in.clear();
    in.str(payload ? payload : "");
#endif
    if (!(in >> request.action >> request.date >> request.played >> std::hex >> window_hex
          >> handle_hex >> std::dec >> request.pending_id)) return false;
    request.window = static_cast<Address>(std::stoull(window_hex, nullptr, 16));
    request.event_handle = std::stoull(handle_hex, nullptr, 16);
    if (request.action == "probe" || request.action == "select") {
        if (!(in >> request.option_index >> event_key_hex >> option_key_hex) || (in >> extra)) return false;
        return decode_hex(event_key_hex, request.event_key) &&
               decode_hex(option_key_hex, request.option_key);
    }
    if (request.action == "inspect" || request.action == "probe_close" ||
        request.action == "close_resolved") {
        if (!(in >> event_key_hex) || (in >> extra)) return false;
        return decode_hex(event_key_hex, request.event_key);
    }
    return false;
}

iron::events::choice::AttemptKey attempt_key(const Request& r) {
    return {r.date, r.pending_id, r.event_handle};
}

bool read_context(const Request& r, Context& c, std::string& error) {
    if (!r.window || !r.event_handle || r.pending_id <= 0 || r.played <= 0) {
        error = "registered event window, pending ID, and played-country scope are required";
        return false;
    }
    if (!read(image + 0x33dd6b0, c.state) || !c.state ||
        !read(image + 0x33ddb10, c.idler) || !c.idler ||
        !pointer_is(c.idler, image + 0x29e58d8) ||
        !read(c.state + 0x468, c.date) || c.date != r.date ||
        !read(c.state + 0x520, c.played) || c.played != r.played ||
        !read(c.idler + 0x6c1, c.paused) || c.paused != 1 ||
        !read(c.idler + 0x4f8, c.manager) ||
        !pointer_is(c.manager, image + 0x29c7580)) {
        error = "paused date, active country, idler, or popup-manager witness";
        return false;
    }
    c.window = r.window;
    if (!read_array(c.manager + 0xd48, c.popups, 4096)) {
        error = "registered popup collection bounds";
        return false;
    }
    std::vector<Address> popups;
    if (!array_values(c.popups, popups)) {
        error = "registered popup collection unreadable";
        return false;
    }
    int registrations = 0;
    for (const auto popup : popups) if (popup == c.window + 0x28) ++registrations;
    Address attached_idler{};
    if (registrations != 1 || !pointer_is(c.window, image + 0x2a20830) ||
        !pointer_is(c.window + 0x28, image + 0x2a20858) ||
        !read(c.window + 0x58, attached_idler) || attached_idler != c.idler ||
        !read(c.window + 0x60, c.pending_id) || c.pending_id != r.pending_id ||
        !read(c.window + 0x68, c.event) || !pointer_is(c.event, image + 0x2a16008) ||
        !read(c.event + 8, c.event_handle) || c.event_handle != r.event_handle ||
        !read(c.window + 0x70, c.origin_country) || c.origin_country <= 0 ||
        !pointer_is(c.window + 0x78, image + 0x2852168) ||
        !read(c.window + 0x80, c.scope_country) || c.scope_country != r.played ||
        !read(c.window + 0x338, c.active) || c.active != 1 ||
        !read(c.window + 0x13fc, c.mode)) {
        error = "registered CEventWindow, scope, current event, or option state mismatch";
        return false;
    }
    c.scope = c.window + 0x78;
    std::string actual_event_key;
    if (!read_string(c.event + 0x20, actual_event_key) || actual_event_key != r.event_key) {
        error = "expected native event key does not match this pending instance";
        return false;
    }
    if (!read_array(c.event + 0x368, c.options, 256) || c.options.count <= 0) {
        error = "event option collection is empty or outside qualified bounds";
        return false;
    }
    if (!read(c.state + 0x560, c.pending_records.data) ||
        !read(c.state + 0x568, c.pending_records.capacity) ||
        !read(c.state + 0x56c, c.pending_records.count) ||
        c.pending_records.count < 0 || c.pending_records.count > 4096 ||
        c.pending_records.capacity < c.pending_records.count ||
        c.pending_records.capacity > 65536 ||
        (c.pending_records.count && !c.pending_records.data)) {
        error = "native pending-record collection bounds";
        return false;
    }
    int matching_ids = 0, matching_events = 0;
    bool matching_event = false, matching_origin = false;
    for (int i = 0; i < c.pending_records.count; ++i) {
        const Address record = c.pending_records.data + static_cast<Address>(i) * 0x38;
        int id{}, origin{};
        Address event{};
        if (!read(record, id) || !read(record + 8, event) || !read(record + 0x18, origin) ||
            id <= 0 || !event || origin <= 0) {
            error = "native pending record is unreadable or invalid";
            return false;
        }
        if (id == r.pending_id) {
            ++matching_ids;
            c.record = record;
            matching_event = event == c.event;
            matching_origin = origin == c.origin_country;
        }
        if (event == c.event) ++matching_events;
    }
    const bool is_close = r.action == "probe_close" || r.action == "close_resolved";
    if (is_close) {
        if (matching_ids || matching_events) {
            error = "event is still unresolved; close is allowed only after native pending readback";
            return false;
        }
        std::lock_guard<std::mutex> lock(posted_mutex);
        posted.release(attempt_key(r));
    } else if (!iron::events::choice::unique_pending_record(
                   matching_ids, matching_events, matching_event, matching_origin)) {
        if (!matching_ids && !matching_events) {
            std::lock_guard<std::mutex> lock(posted_mutex);
            posted.release(attempt_key(r));
        }
        error = matching_ids == 0 && matching_events == 0
            ? "native pending record is absent; no choice can be posted"
            : "pending ID or event pointer is ambiguous or disagrees with the window";
        return false;
    }
    return true;
}

bool read_no_window_context(const Request& r, Context& c, std::string& error) {
    if (!r.no_window || r.scope == 0 || r.pending_id <= 0 || r.origin_country <= 0 ||
        r.record_date <= 0 || r.event_handle == 0 || r.played <= 0) {
        error = "no-window choice requires a captured record scope, origin, and event identity";
        return false;
    }
    Address country_table{}, scope_country_object{};
    int country_count{}, scope_owner{};
    if (!read(image + 0x33dd6b0, c.state) || !c.state ||
        !read(image + 0x33ddb10, c.idler) || !c.idler ||
        !pointer_is(c.idler, image + 0x29e58d8) ||
        !read(c.state + 0x468, c.date) || c.date != r.date ||
        !read(c.state + 0x520, c.played) || c.played != r.played ||
        !read(c.idler + 0x6c1, c.paused) || c.paused != 1 ||
        !read(c.idler + 0x4f8, c.manager) || !pointer_is(c.manager, image + 0x29c7580) ||
        !read(c.state + 0x310, country_table) || !country_table ||
        !read(c.state + 0x31c, country_count) || country_count <= r.played || country_count > 10000 ||
        !pointer_is(r.scope, image + 0x2852168) ||
        !read(r.scope + 8, c.scope_country) || c.scope_country != r.played ||
        c.scope_country <= 0 || c.scope_country >= country_count ||
        !read(country_table + static_cast<Address>(c.scope_country) * 8, scope_country_object) ||
        !pointer_is(scope_country_object, image + 0x2864730) ||
        !read(scope_country_object + 8, scope_owner) || scope_owner != c.scope_country) {
        error = "no-window scope is not the paused current country scope";
        return false;
    }
    c.no_window = true;
    c.window = 0;
    c.scope = r.scope;
    if (!read_array(c.manager + 0xd48, c.popups, 4096)) {
        error = "registered popup collection bounds";
        return false;
    }
    std::vector<Address> popups;
    if (!array_values(c.popups, popups)) {
        error = "registered popup collection unreadable";
        return false;
    }

    if (!read(c.state + 0x560, c.pending_records.data) ||
        !read(c.state + 0x568, c.pending_records.capacity) ||
        !read(c.state + 0x56c, c.pending_records.count) ||
        c.pending_records.count < 0 || c.pending_records.count > 4096 ||
        c.pending_records.capacity < c.pending_records.count ||
        c.pending_records.capacity > 65536 ||
        (c.pending_records.count && !c.pending_records.data)) {
        error = "native pending-record collection bounds";
        return false;
    }
    int matching_ids{}, matching_handles{};
    for (int i = 0; i < c.pending_records.count; ++i) {
        const Address record = c.pending_records.data + static_cast<Address>(i) * 0x38;
        int id{}, origin{};
        Address event{};
        if (!read(record, id) || !read(record + 8, event) || !read(record + 0x18, origin) ||
            id <= 0 || !event || origin <= 0 || !pointer_is(event, image + 0x2a16008)) {
            error = "native pending record is unreadable or invalid";
            return false;
        }
        std::uint64_t handle{};
        if (!read(event + 8, handle)) {
            error = "native pending event handle is unreadable";
            return false;
        }
        if (handle == r.event_handle) ++matching_handles;
        if (id == r.pending_id) {
            ++matching_ids;
            c.pending_id = id;
            c.record = record;
            c.event = event;
            c.origin_country = origin;
        }
    }
    if (matching_ids == 0 && matching_handles == 0) {
        std::lock_guard<std::mutex> lock(posted_mutex);
        posted.release(attempt_key(r));
        error = "native pending record is absent; no choice can be posted";
        return false;
    }
    if (matching_ids != 1 || matching_handles != 1 || c.origin_country != r.origin_country ||
        !pointer_is(c.event, image + 0x2a16008) ||
        !read(c.event + 8, c.event_handle) || c.event_handle != r.event_handle ||
        !read(c.record + 0x10, c.scope) || c.scope != r.scope ||
        !read(c.record + 0x28, c.record_date) || c.record_date != r.record_date) {
        error = "pending record, event handle, origin, scope pointer, or record date changed";
        return false;
    }
    int matching_events{};
    for (int i = 0; i < c.pending_records.count; ++i) {
        Address event{};
        if (!read(c.pending_records.data + static_cast<Address>(i) * 0x38 + 8, event)) {
            error = "pending event pointer unreadable";
            return false;
        }
        if (event == c.event) ++matching_events;
    }
    if (matching_events != 1) {
        error = "event pointer is not unique in pending records";
        return false;
    }
    for (const auto popup : popups) {
        Address vtable{};
        if (!read(popup, vtable)) {
            error = "registered popup identity unreadable";
            return false;
        }
        if (vtable != image + 0x2a20858) continue;
        if (popup < 0x28) {
            error = "registered popup address invalid";
            return false;
        }
        const Address window = popup - 0x28;
        int pending_id{};
        Address event{};
        if (!pointer_is(window, image + 0x2a20830) ||
            !read(window + 0x60, pending_id) || !read(window + 0x68, event)) {
            error = "registered event window identity unreadable";
            return false;
        }
        if (pending_id == r.pending_id || event == c.event) {
            error = "pending event already has a registered window";
            return false;
        }
    }
    std::string actual_key;
    if (!read_string(c.event + 0x20, actual_key) || actual_key != r.event_key) {
        error = "expected native event key does not match this pending instance";
        return false;
    }
    if (!read_array(c.event + 0x368, c.options, 256) || c.options.count <= 0) {
        error = "event option collection is empty or outside qualified bounds";
        return false;
    }
    return true;
}

bool read_request_context(const Request& r, Context& c, std::string& error) {
    return r.no_window ? read_no_window_context(r, c, error) : read_context(r, c, error);
}

bool read_options(const Context& c, std::vector<Option>& out) {
    std::vector<Address> addresses;
    if (!array_values(c.options, addresses)) return false;
    std::set<int> indexes;
    std::set<Address> unique_objects;
    out.clear();
    out.reserve(addresses.size());
    for (const auto address : addresses) {
        Option option{};
        if (!address || !pointer_is(address, image + 0x2a15f68) ||
            !read(address + 0x1f0, option.index) || option.index < 0 ||
            !read_string(address + 0x178, option.key) || option.key.empty() ||
            !read(address + 0x1f4, option.mode_value) || !read(address + 0x1f5, option.mode_gate) ||
            !indexes.insert(option.index).second || !unique_objects.insert(address).second) return false;
        option.address = address;
        out.push_back(std::move(option));
    }
    return !out.empty();
}

bool construct_choice(const Context& c, const Option& option, Result& result, void*& command) {
    using Eligible = bool(__fastcall*)(void*, void*, unsigned char);
    using Allocate = void*(__fastcall*)(std::size_t);
    using Ctor = void*(__fastcall*)(void*, int, void*, void*, void*, int);
    using CanExecute = bool(__fastcall*)(void*, void*);
    const auto scope = c.no_window ? c.scope : c.window + 0x78;
    const auto origin_arg = c.no_window ? c.record + 0x18 : c.window + 0x70;
    const unsigned char mode = c.no_window ? 0 : c.mode;
    result.eligibility_available = !c.no_window || option.mode_gate == 0;
    result.eligible = result.eligibility_available && reinterpret_cast<Eligible>(image + 0x15d4f80)(
        reinterpret_cast<void*>(option.address), reinterpret_cast<void*>(scope), mode);
    command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0xf0);
    if (!command) return false;
    reinterpret_cast<Ctor>(image + 0x15d5110)(command, c.pending_id,
        reinterpret_cast<void*>(c.event), reinterpret_cast<void*>(origin_arg),
        reinterpret_cast<void*>(scope), option.index);
    const Address address = reinterpret_cast<Address>(command);
    int id{}, origin_value{}, scope_country{}, selected{};
    std::uint64_t event_handle{};
    result.constructed = pointer_is(address, image + 0x29b6ce0) &&
        read(address + 0x28, id) && id == c.pending_id &&
        read(address + 0x2c, event_handle) && event_handle == c.event_handle &&
        read(address + 0x34, origin_value) && origin_value == c.origin_country &&
        pointer_is(address + 0x38, image + 0x2852168) &&
        read(address + 0x40, scope_country) && scope_country == c.scope_country &&
        read(address + 0xe8, selected) && selected == option.index;
    result.can_execute = result.constructed &&
        reinterpret_cast<CanExecute>(image + 0x15d66c0)(command, nullptr);
    return true;
}

void destroy_choice(void* command) {
    using Destroy = void*(__fastcall*)(void*, unsigned int);
    if (command) reinterpret_cast<Destroy>(image + 0xa58c10)(command, 1);
}

std::string inspect(const Request& r) {
    Context c{};
    std::string error;
    if (!read_context(r, c, error)) return failure(error);
    std::vector<Option> options;
    if (!read_options(c, options)) return failure("event option identity or native indices are ambiguous");
    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"inspect\",\"date_raw\":" << c.date
        << ",\"played_index\":" << c.played << ",\"pending_instance_id\":" << c.pending_id
        << ",\"event_handle\":\"0x" << std::hex << c.event_handle << std::dec
        << "\",\"native_event_key\":\"" << json_escape(r.event_key) << "\",\"registered\":true"
        << ",\"scope_country_index\":" << c.scope_country << ",\"options\":[";
    for (std::size_t i = 0; i < options.size(); ++i) {
        Result result{};
        void* command{};
        if (!construct_choice(c, options[i], result, command)) return failure("native choice command allocation failed");
        destroy_choice(command);
        if (i) out << ',';
        out << "{\"index\":" << options[i].index << ",\"native_key\":\""
            << json_escape(options[i].key) << "\",\"eligible\":" << (result.eligible ? "true" : "false")
            << ",\"constructed\":" << (result.constructed ? "true" : "false")
            << ",\"can_execute\":" << (result.can_execute ? "true" : "false") << '}';
    }
    out << "],\"selection_posted\":false,\"effect_observed\":false}";
    return out.str();
}

std::string choose(const Request& r) {
    Context c{};
    std::string error;
    if (!read_context(r, c, error)) return failure(error);
    std::vector<Option> options;
    if (!read_options(c, options)) return failure("event option identity or native indices are ambiguous");
    const Option* selected{};
    for (const auto& option : options) {
        if (option.index == r.option_index && option.key == r.option_key) {
            if (selected) return failure("option index and native key are ambiguous");
            selected = &option;
        }
    }
    if (!selected) return failure("expected option index and native key do not match this event");
    const auto key = attempt_key(r);
    if (r.action == "select") {
        std::lock_guard<std::mutex> lock(posted_mutex);
        if (posted.contains(key)) return failure("choice already posted for this pending event instance");
    }

    Result result{};
    void* command{};
    if (!construct_choice(c, *selected, result, command)) return failure("native choice command allocation failed");
    auto witness = [&](const Context& fresh) {
        iron::events::choice::Witness w{};
        w.date = fresh.date; w.played = fresh.played; w.scope_country = fresh.scope_country;
        w.pending_id = fresh.pending_id; w.origin_country = fresh.origin_country;
        w.option_index = selected->index; w.window = fresh.window;
        w.event_handle = fresh.event_handle; w.paused = fresh.paused == 1;
        w.window_present = fresh.window != 0; w.registered = true;
        w.window_identity = true; w.popup_identity = true; w.event_identity = true;
        w.scope_identity = true; w.active = fresh.active == 1; w.record_unique = true;
        w.option_unique = true; w.eligible = result.eligible;
        w.constructed = result.constructed; w.can_execute = result.can_execute;
        w.event_key = r.event_key; w.expected_event_key = r.event_key;
        w.option_key = selected->key; w.expected_option_key = r.option_key;
        return w;
    };
    if (r.action == "probe") {
        const bool valid = iron::events::choice::executable_choice(witness(c), r.date, r.played,
            r.window, r.event_handle, r.pending_id, r.option_index);
        destroy_choice(command);
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"probe\",\"native_event_key\":\""
            << json_escape(r.event_key) << "\",\"pending_instance_id\":" << c.pending_id
            << ",\"option_index\":" << r.option_index << ",\"option_native_key\":\""
            << json_escape(r.option_key) << "\",\"eligible\":" << (result.eligible ? "true" : "false")
            << ",\"constructed\":" << (result.constructed ? "true" : "false")
            << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
            << ",\"choice_allowed\":" << (valid ? "true" : "false")
            << ",\"posted\":false,\"effect_observed\":false}";
        return out.str();
    }
    const bool initially_allowed = iron::events::choice::executable_choice(witness(c), r.date,
        r.played, r.window, r.event_handle, r.pending_id, r.option_index);
    if (!initially_allowed) {
        destroy_choice(command);
        return failure("native option eligibility, command construction, or CanExecute rejected choice");
    }

    Context fresh{};
    if (!read_context(r, fresh, error) || fresh.event != c.event || fresh.scope != c.scope ||
        fresh.record != c.record || fresh.origin_country != c.origin_country ||
        fresh.options.data != c.options.data || fresh.options.count != c.options.count) {
        destroy_choice(command);
        return failure(error.empty() ? "event changed before queue Post" : error);
    }
    std::vector<Option> fresh_options;
    if (!read_options(fresh, fresh_options)) {
        destroy_choice(command);
        return failure("event options changed before queue Post");
    }
    const Option* fresh_selected{};
    for (const auto& option : fresh_options) {
        if (option.index == r.option_index && option.key == r.option_key) fresh_selected = &option;
    }
    using Eligible = bool(__fastcall*)(void*, void*, unsigned char);
    if (!fresh_selected || fresh_selected->address != selected->address ||
        !reinterpret_cast<Eligible>(image + 0x15d4f80)(
            reinterpret_cast<void*>(fresh_selected->address),
            reinterpret_cast<void*>(fresh.window + 0x78), fresh.mode)) {
        destroy_choice(command);
        return failure("option identity or native eligibility changed before queue Post");
    }
    {
        std::lock_guard<std::mutex> lock(posted_mutex);
        if (posted.contains(key)) {
            destroy_choice(command);
            return failure("choice already posted for this pending event instance");
        }
    }
    using Queue = void*(__fastcall*)(void*);
    using Post = bool(__fastcall*)(void*, void*, unsigned char);
    const auto queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(fresh.idler));
    if (!queue) {
        destroy_choice(command);
        return failure("normal command queue is unavailable");
    }
    const bool accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    if (accepted) {
        std::lock_guard<std::mutex> lock(posted_mutex);
        posted.remember(key);
    }
    std::ostringstream out;
    out << "{\"ok\":" << (accepted ? "true" : "false") << ",\"operation\":\"select\",\"date_raw\":"
        << fresh.date << ",\"played_index\":" << fresh.played << ",\"pending_instance_id\":"
        << fresh.pending_id << ",\"origin_country_index\":" << fresh.origin_country
        << ",\"scope_country_index\":" << fresh.scope_country << ",\"native_event_key\":\""
        << json_escape(r.event_key) << "\",\"option_index\":" << r.option_index
        << ",\"option_native_key\":\"" << json_escape(r.option_key)
        << "\",\"eligible\":true,\"constructed\":true,\"can_execute\":true"
        << ",\"posted\":true,\"accepted\":" << (accepted ? "true" : "false")
        << ",\"effect_observed\":false}";
    return out.str();
}

#if IRON_EVENTS_VERSION >= 5
iron::events::record_choice::Witness record_witness(const Context& c, const Request& r,
                                                     const Option& option, const Result& result) {
    iron::events::record_choice::Witness w{};
    w.date = c.date; w.played = c.played; w.scope_country = c.scope_country;
    w.pending_id = c.pending_id; w.origin_country = c.origin_country;
    w.record_date = c.record_date; w.option_index = option.index;
    w.scope = c.scope; w.event_handle = c.event_handle;
    w.paused = c.paused == 1; w.record_unique = true; w.no_registered_window = true;
    w.event_identity = true; w.scope_identity = true; w.option_unique = true;
    w.eligibility_available = result.eligibility_available; w.eligible = result.eligible;
    w.constructed = result.constructed; w.can_execute = result.can_execute;
    w.event_key = r.event_key; w.expected_event_key = r.event_key;
    w.option_key = option.key; w.expected_option_key = r.option_key;
    return w;
}

std::string inspect_record(const Request& r) {
    Context c{};
    std::string error;
    if (!read_no_window_context(r, c, error)) return failure(error);
    std::vector<Option> options;
    if (!read_options(c, options)) return failure("event option identity or native indices are ambiguous");
    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"inspect_record\",\"date_raw\":" << c.date
        << ",\"record_date_raw\":" << c.record_date << ",\"played_index\":" << c.played
        << ",\"pending_instance_id\":" << c.pending_id << ",\"origin_country_index\":"
        << c.origin_country << ",\"scope_handle\":\"0x" << std::hex << c.scope << std::dec
        << "\",\"scope_country_index\":" << c.scope_country
        << ",\"event_handle\":\"0x" << std::hex << c.event_handle << std::dec
        << "\",\"native_event_key\":\"" << json_escape(r.event_key)
        << "\",\"registered_window\":false,\"options\":[";
    for (std::size_t i = 0; i < options.size(); ++i) {
        Result result{};
        void* command{};
        if (!construct_choice(c, options[i], result, command)) return failure("native choice command allocation failed");
        destroy_choice(command);
        if (i) out << ',';
        out << "{\"index\":" << options[i].index << ",\"native_key\":\""
            << json_escape(options[i].key) << "\",\"eligibility_available\":"
            << (result.eligibility_available ? "true" : "false") << ",\"eligible\":";
        if (result.eligibility_available) out << (result.eligible ? "true" : "false");
        else out << "null";
        out << ",\"constructed\":" << (result.constructed ? "true" : "false")
            << ",\"can_execute\":" << (result.can_execute ? "true" : "false") << '}';
    }
    out << "],\"selection_posted\":false,\"effect_observed\":false}";
    return out.str();
}

std::string choose_record(const Request& r) {
    Context c{};
    std::string error;
    if (!read_no_window_context(r, c, error)) return failure(error);
    std::vector<Option> options;
    if (!read_options(c, options)) return failure("event option identity or native indices are ambiguous");
    const Option* selected{};
    for (const auto& option : options) {
        if (option.index == r.option_index && option.key == r.option_key) {
            if (selected) return failure("option index and native key are ambiguous");
            selected = &option;
        }
    }
    if (!selected) return failure("expected option index and native key do not match this event");
    const auto key = attempt_key(r);
    if (r.action == "select_record") {
        std::lock_guard<std::mutex> lock(posted_mutex);
        if (posted.contains(key)) return failure("choice already posted for this pending event instance");
    }

    Result result{};
    void* command{};
    if (!construct_choice(c, *selected, result, command)) return failure("native choice command allocation failed");
    const bool initially_allowed = iron::events::record_choice::executable_choice(
        record_witness(c, r, *selected, result), r.date, r.played, r.pending_id,
        r.origin_country, r.record_date, r.scope, r.event_handle, r.option_index);
    if (r.action == "probe_record") {
        destroy_choice(command);
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"probe_record\",\"native_event_key\":\""
            << json_escape(r.event_key) << "\",\"pending_instance_id\":" << c.pending_id
            << ",\"scope_handle\":\"0x" << std::hex << c.scope << std::dec
            << "\",\"scope_country_index\":" << c.scope_country
            << ",\"option_index\":" << r.option_index << ",\"option_native_key\":\""
            << json_escape(r.option_key) << "\",\"eligibility_available\":"
            << (result.eligibility_available ? "true" : "false") << ",\"eligible\":";
        if (result.eligibility_available) out << (result.eligible ? "true" : "false");
        else out << "null";
        out << ",\"constructed\":" << (result.constructed ? "true" : "false")
            << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
            << ",\"choice_allowed\":" << (initially_allowed ? "true" : "false")
            << ",\"posted\":false,\"effect_observed\":false}";
        return out.str();
    }
    if (!initially_allowed) {
        destroy_choice(command);
        return failure(result.eligibility_available
            ? "native option eligibility, command construction, or CanExecute rejected record choice"
            : "option needs a window mode byte that is absent from the no-window pending record");
    }

    Context fresh{};
    if (!read_no_window_context(r, fresh, error) || fresh.event != c.event || fresh.scope != c.scope ||
        fresh.record != c.record || fresh.origin_country != c.origin_country ||
        fresh.record_date != c.record_date || fresh.options.data != c.options.data ||
        fresh.options.count != c.options.count) {
        destroy_choice(command);
        return failure(error.empty() ? "pending record or scope changed before queue Post" : error);
    }
    std::vector<Option> fresh_options;
    if (!read_options(fresh, fresh_options)) {
        destroy_choice(command);
        return failure("event options changed before queue Post");
    }
    const Option* fresh_selected{};
    for (const auto& option : fresh_options) {
        if (option.index == r.option_index && option.key == r.option_key) fresh_selected = &option;
    }
    using Eligible = bool(__fastcall*)(void*, void*, unsigned char);
    if (!fresh_selected || fresh_selected->address != selected->address || fresh_selected->mode_gate != 0 ||
        !reinterpret_cast<Eligible>(image + 0x15d4f80)(
            reinterpret_cast<void*>(fresh_selected->address), reinterpret_cast<void*>(fresh.scope), 0)) {
        destroy_choice(command);
        return failure("option identity, no-window mode, or native eligibility changed before queue Post");
    }
    {
        std::lock_guard<std::mutex> lock(posted_mutex);
        if (posted.contains(key)) {
            destroy_choice(command);
            return failure("choice already posted for this pending event instance");
        }
    }
    using Queue = void*(__fastcall*)(void*);
    using Post = bool(__fastcall*)(void*, void*, unsigned char);
    const auto queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(fresh.idler));
    if (!queue) {
        destroy_choice(command);
        return failure("normal command queue is unavailable");
    }
    const bool accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    if (accepted) {
        std::lock_guard<std::mutex> lock(posted_mutex);
        posted.remember(key);
    }
    std::ostringstream out;
    out << "{\"ok\":" << (accepted ? "true" : "false")
        << ",\"operation\":\"select_record\",\"date_raw\":" << fresh.date
        << ",\"record_date_raw\":" << fresh.record_date << ",\"played_index\":" << fresh.played
        << ",\"pending_instance_id\":" << fresh.pending_id << ",\"origin_country_index\":"
        << fresh.origin_country << ",\"scope_handle\":\"0x" << std::hex << fresh.scope << std::dec
        << "\",\"scope_country_index\":" << fresh.scope_country << ",\"native_event_key\":\""
        << json_escape(r.event_key) << "\",\"option_index\":" << r.option_index
        << ",\"option_native_key\":\"" << json_escape(r.option_key)
        << "\",\"eligible\":true,\"constructed\":true,\"can_execute\":true"
        << ",\"posted\":true,\"accepted\":" << (accepted ? "true" : "false")
        << ",\"effect_observed\":false}";
    return out.str();
}
#endif

std::string close_resolved(const Request& r) {
    Context c{};
    std::string error;
    if (!read_context(r, c, error)) return failure(error);
    unsigned char network{}, notification{};
    if (!read(image + 0x33dd099, network) || network != 0 ||
        !read(c.event + 0x41d, notification) || notification != 0) {
        return failure("normal close path is not qualified for this event notification state");
    }
    iron::events::choice::Witness w{};
    w.date = c.date; w.played = c.played; w.scope_country = c.scope_country;
    w.pending_id = c.pending_id; w.origin_country = c.origin_country;
    w.window = c.window; w.event_handle = c.event_handle; w.paused = c.paused == 1;
    w.window_present = true; w.registered = true; w.window_identity = true;
    w.popup_identity = true; w.event_identity = true; w.scope_identity = true; w.active = true;
    w.event_key = r.event_key; w.expected_event_key = r.event_key;
    const bool allowed = iron::events::choice::resolved_window(
        w, r.date, r.played, r.window, r.event_handle, r.pending_id, true, true);
    if (!allowed) return failure("resolved event window witness mismatch");
    bool invoked = false;
    if (r.action == "close_resolved") {
        struct CallbackArgument { Address reserved{}, option{}; } argument{};
        using Dismiss = void(__fastcall*)(void*, const CallbackArgument*);
        reinterpret_cast<Dismiss>(image + 0x12c7580)(reinterpret_cast<void*>(c.window), &argument);
        invoked = true;
        if (!read(c.window + 0x338, c.active)) return failure("post-close window state unreadable");
        std::lock_guard<std::mutex> lock(posted_mutex);
        posted.release(attempt_key(r));
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"" << r.action << "\",\"date_raw\":" << c.date
        << ",\"played_index\":" << c.played << ",\"pending_instance_id\":" << c.pending_id
        << ",\"native_event_key\":\"" << json_escape(r.event_key)
        << "\",\"pending_record_absent\":true,\"native_dismiss_invoked\":"
        << (invoked ? "true" : "false") << ",\"active_after\":"
        << (c.active ? "true" : "false") << ",\"selection_posted\":false"
        << ",\"window_removal_observed\":false}";
    return out.str();
}

std::string status() {
#if IRON_EVENTS_VERSION >= 5
    if (registered_windows_only) {
        return "{\"ok\":true,\"operation\":\"" IRON_EVENTS_OPERATION "\","
            "\"status\":\"registered_window_choices\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,"
            "\"registered_choices\":{\"availability\":\"ready\",\"ready\":true,\"abi_ready\":true,"
            "\"scope\":\"registered CEventWindow with current-country scope\","
            "\"native_eligibility\":true,\"can_execute\":true,\"normal_queue_post\":true},"
            "\"no_window_country_scope_choices\":{\"availability\":\"unavailable\",\"ready\":false},"
            "\"queueCompleteness\":{\"all_country_queues\":false,\"no_window\":false,"
            "\"non_country_no_window\":false},"
            "\"localized_text_available\":false,\"effect_readback_required\":true}";
    }
    return "{\"ok\":true,\"operation\":\"" IRON_EVENTS_OPERATION "\","
        "\"status\":\"experimental_event_choices\",\"ready\":false,\"abi_ready\":true,"
        "\"registered_choices\":{\"availability\":\"experimental\",\"ready\":false,"
        "\"abi_ready\":true,\"scope\":\"registered CEventWindow with current-country scope\"},"
        "\"no_window_country_scope_choices\":{\"availability\":\"experimental\",\"ready\":false,"
        "\"record_scope_field\":\"pending_record+0x10 CEventScope*\",\"scope_country_field\":\"CEventScope+8\","
        "\"requires_scope_country_equal_played\":true,\"mode_gated_options\":\"refused\","
        "\"audience\":\"admin_native_debug\",\"record_date_semantics\":\"unknown\"},"
        "\"queueCompleteness\":{\"all_country_queues\":false,\"no_window\":false,"
        "\"non_country_no_window\":false},"
        "\"localized_text_available\":false,\"effect_readback_required\":true}";
#else
    return "{\"ok\":true,\"operation\":\"" IRON_EVENTS_OPERATION "\","
        "\"status\":\"registered_window_choices\",\"ready\":false,\"abi_ready\":true,"
        "\"registered_choices\":{\"availability\":\"experimental\",\"ready\":false,"
        "\"abi_ready\":true,"
        "\"scope\":\"registered CEventWindow with current-country scope\","
        "\"native_eligibility\":true,\"can_execute\":true,\"normal_queue_post\":true,"
        "\"effect_readback_required\":true},"
        "\"queueCompleteness\":{\"all_country_queues\":false,\"no_window\":false,"
        "\"no_window_choices\":false,"
        "\"registered_windows_only\":true},"
        "\"limitations\":[\"localized event text is unavailable\","
        "\"live non-news acceptance is pending\"]}";
#endif
}

std::string command(const char* payload) {
    Request r{};
    try {
        if (!parse_request(payload, r))
            return failure("expected inspect|probe|select DATE PLAYED WINDOW_HEX HANDLE_HEX PENDING_ID [OPTION_INDEX EVENT_KEY_HEX OPTION_KEY_HEX], or probe_close|close_resolved DATE PLAYED WINDOW_HEX HANDLE_HEX PENDING_ID EVENT_KEY_HEX");
    } catch (...) {
        return failure("malformed event identity or hexadecimal key");
    }
    if (r.action == "status") return status();
    if (r.action == "inspect") return inspect(r);
    if (r.action == "probe" || r.action == "select") return choose(r);
#if IRON_EVENTS_VERSION >= 5
    if (r.no_window && registered_windows_only) {
        return failure("only registered event windows are qualified for this game build");
    }
    if (r.action == "inspect_record") return inspect_record(r);
    if (r.action == "probe_record" || r.action == "select_record") return choose_record(r);
#endif
    return close_resolved(r);
}

const char* __cdecl callback(Address base, const char* payload) {
    static thread_local std::string result;
    result = base == image ? command(payload) : failure("image mismatch");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto* build = iron::game_build::identify(iron::sidecar::hash_file(path));
#if IRON_EVENTS_VERSION >= 5
    if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
    registered_windows_only = build == &iron::game_build::v1_19_5_0;
#else
    if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
    const auto pin = [](Address rva, std::string_view bytes) { return iron::sidecar::pin(image, rva, bytes); };
    if (!pin(0x15d5110, "48895c241848894c24085556574883ec30498bf9498bf08b") ||
        !pin(0x15d66c0, "48895c24184889742420574883ec30488bf1488bfa4883c1") ||
        !pin(0x15d4f80, "80b9f501000000740c443881f4010000740332c0c34881c1") ||
        !pin(0xa58c10, "48895c2408574883ec20488bf98bda4883c138e8c839b2ff") ||
        !pin(0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
        !pin(0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348") ||
        !pin(0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !pin(0x12c7580, "48895c24084889742410574883ec30488bfa488bd9") ||
        !pin(0x12c761c, "488b7f084885ff7466488bd7488bcb") ||
        !pin(0x12c768b, "c6833803000000")) return 13;
#if IRON_EVENTS_VERSION >= 5
    if (registered_windows_only) {
        constexpr Address choice_vtable = 0x29b6ce0;
        // Stock CEventWindow callback builds the choice from its pending ID, event, origin and scope.
        if (!pin(0x12c7654, "448b97f0010000488d4b784c8d4b70448954242848894c24") ||
            !pin(0x12c7686, "e8c5cbff00c6833803000000") ||
            !pin(0x15d53e0, "4055535657415441564157488dac2420ffffff4881ece001") ||
            !pointer_is(image + choice_vtable, image + 0xa58c10) ||
            !pointer_is(image + choice_vtable + 9 * sizeof(Address), image + 0x15d66c0) ||
            !pointer_is(image + choice_vtable + 10 * sizeof(Address), image + 0x15d53e0)) return 13;
    } else if (!pin(0x1e1650, "48895c241048896c241848897424205741544155") ||
               !pin(0x1ffac0, "48895c241848896c242056574154415641574881ec") ||
               !pin(0x57bcd0, "48894c2408534883ec20488bd9488d") ||
               !pin(0x57d130, "48895c241848896c2420565741574883ec20")) return 14;
#endif
    return add(IRON_EVENTS_OPERATION, callback);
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
