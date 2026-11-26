// Reuse the validated bilateral guarantee layout without changing revoke registration.
#define DllMain RevokeGuaranteeEntry
#include "diplomatic_guarantee_revoke_sidecar.cpp"
#undef DllMain

namespace {
namespace creation {
constexpr char name[] = "native_diplomatic_guarantee_create_v1";
constexpr char action_name[] = "create_outgoing_guarantee";

struct Frozen {
    Runtime runtime;
    Address outgoing_slot{};
    std::vector<Relation> actor_guarantees;
    bool operator==(const Frozen&) const = default;
};
struct PostKey {
    int actor{}, recipient{}, date{};
    bool operator==(const PostKey&) const = default;
};
std::vector<PostKey> posted;

bool read_frozen(std::string_view actor, std::string_view recipient, int date, Frozen& value) {
    if (!freeze(actor, recipient, value.runtime)) return false;
    const auto& raw = value.runtime;
    if (!raw.pair.paused || raw.pair.date_raw != date || raw.pair.played != raw.pair.actor
        || !read(raw.pair_address + 0x290, value.outgoing_slot)) return false;
    PtrVector relations;
    if (!vector(raw.actor_diplomacy + 0x20, relations)) return false;
    for (int i = 0; i < relations.count; ++i) {
        Address object{}, vtable{};
        if (!read(relations.data + static_cast<Address>(i) * 8, object) || !read(object, vtable)) return false;
        if (vtable != image + guarantee_relation) continue;
        int first{}, second{}, start{};
        if (!read(object + 0x10, first) || !read(object + 0x14, second) || !read(object + 0x20, start)) return false;
        if (first != raw.pair.actor) continue;
        if (second <= 0 || first == second || start <= 0) return false;
        if (std::any_of(value.actor_guarantees.begin(), value.actor_guarantees.end(), [second](const Relation& item) {
            return item.second == second;
        })) return false;
        value.actor_guarantees.push_back({object, guarantee_relation, raw.pair.actor, first, second, start});
    }
    const auto own = outgoing(raw);
    const bool actor_directory_has_target = std::any_of(value.actor_guarantees.begin(), value.actor_guarantees.end(),
        [&raw](const Relation& item) { return item.second == raw.pair.recipient; });
    return actor_directory_has_target == (own != nullptr) && value.outgoing_slot == (own ? own->handle : 0);
}

void* create_command(const Runtime& runtime, Quote& quote) {
    using ActionCtor = void* (__fastcall*)(void*, const void*, const void*, ActionDate*);
    using CommandCtor = void* (__fastcall*)(void*, void*);
    using StockGate = bool (__fastcall*)(void*, void*, void*);
    using Eligible = bool (__fastcall*)(void*);
    using Cost = Raw* (__fastcall*)(void*, Raw*, void*);
    using Threat = Raw* (__fastcall*)(Raw*, const void*, const void*);
    using Pending = bool (__fastcall*)(void*, void*);
    const auto allocate = engine<Allocate>(0x25a01dc);
    const auto action = allocate(0x78);
    if (!action) return nullptr;
    const auto address = reinterpret_cast<Address>(action);
    const auto from = reinterpret_cast<void*>(runtime.actor + 8);
    const auto to = reinterpret_cast<void*>(runtime.peer + 8);
    const auto destroy = engine<Destroy>(0x31b760);
    ActionDate date{image + 0x27963d0, runtime.pair.date_raw, 0, image + 0x2796400};
    int token{}, sender{}, recipient{}, raw{};
    unsigned char mode{}, free_action{}, generates_threat{};
    if (engine<ActionCtor>(0x1181490)(action, from, to, &date) != action || !typed(address, guarantee_action)
        || !read(address + 8, token) || token != guarantee_token
        || !read(address + 0x14, sender) || sender != runtime.pair.actor
        || !read(address + 0x1c, recipient) || recipient != runtime.pair.recipient
        || !read(address + 0x30, raw) || raw != runtime.pair.date_raw
        || !read(address + 0x11, free_action) || free_action
        || !read(address + 0x72, mode) || mode != 1
        || !read(runtime.actor + 0x145a, generates_threat) || generates_threat > 1) {
        destroy(action, 1);
        return nullptr;
    }
    // Mode 1 is the ordinary create button. Keep the constructor's selector.
    if (engine<Cost>(0x11af240)(action, &quote.cost, nullptr) != &quote.cost || quote.cost < 0
        || (generates_threat && engine<Threat>(0x1186600)(&quote.tension, from, to) != &quote.tension)) {
        destroy(action, 1);
        return nullptr;
    }
    quote.normal_ui = !engine<Eligible>(0x11b8460)(action)
        && engine<StockGate>(0x11bba00)(action, nullptr, nullptr) && engine<Eligible>(0x11c22b0)(action)
        && !engine<Pending>(0xd98570)(reinterpret_cast<void*>(runtime.actor_diplomacy), action)
        && runtime.actor_pp >= quote.cost;
    const auto command = allocate(0x30);
    if (!command) {
        destroy(action, 1);
        return nullptr;
    }
    Address attached{};
    if (engine<CommandCtor>(0x1180ee0)(command, action) != command
        || !typed(reinterpret_cast<Address>(command), 0x2a073c8)
        || !read(reinterpret_cast<Address>(command) + 0x28, attached) || attached != address) {
        engine<Destroy>(0x1183a40)(command, 1);
        return nullptr;
    }
    quote.can = engine<CanExecute>(0x11c2420)(command, nullptr);
    return command;
}

void rows(std::ostream& out, const std::vector<Relation>& values) {
    out << '[';
    bool first = true;
    for (const auto& row : values) {
        if (!first) out << ',';
        first = false;
        out << "{\"handle\":\"0x" << std::hex << row.handle << "\",\"vtable_rva\":\"0x" << row.vtable_rva << std::dec
            << "\",\"owner_index\":" << row.owner << ",\"first_index\":" << row.first
            << ",\"second_index\":" << row.second << ",\"start_date_raw\":" << row.start_date_raw << '}';
    }
    out << ']';
}

void snapshot(std::ostream& out, const Frozen& frozen) {
    const auto& runtime = frozen.runtime;
    const auto& pair = runtime.pair;
    out << "{\"date_raw\":" << pair.date_raw << ",\"paused\":true,\"played_index\":" << pair.played
        << ",\"actor_index\":" << pair.actor << ",\"recipient_index\":" << pair.recipient
        << ",\"bilateral_inventory_complete\":true,\"actor_pp_raw\":" << runtime.actor_pp
        << ",\"world_tension_raw\":" << runtime.tension << ",\"relations\":";
    rows(out,pair.rows);
    out << ",\"own_outgoing_guarantees\":";
    rows(out,frozen.actor_guarantees);
    out << '}';
}

std::string dispatch(std::string_view wire) {
    if (wire == "status") {
        return "{\"ok\":true,\"operation\":\"native_diplomatic_guarantee_create_v1\",\"kind\":\"native_diplomatic_guarantee_create_status\","
            "\"ready\":true,\"experimental\":false,\"abi_ready\":true,\"normal_command_queue\":true,\"create_outgoing_guarantee\":true}";
    }
    std::istringstream in{std::string(wire)};
    std::string verb, actor, peer, extra;
    int date{}, count{};
    Raw pp{}, tension{}, cost{}, quote_tension{};
    if (!(in >> verb >> date >> actor >> peer) || date <= 0 || !tag(actor) || !tag(peer) || actor == peer)
        return reject("expected current actor and normal target with exact paused date");
    const bool query = verb == "read_guarantee";
    const bool post = verb == "post_create";
    if ((!query && !post && verb != "probe_create") || (!query && (
        !(in >> count >> pp >> tension >> cost >> quote_tension) || count < 0 || cost < 0)) || (in >> extra))
        return reject("expected exact existing guarantee count and stock political power and tension quote");
    Frozen frozen;
    if (!read_frozen(actor, peer, date, frozen)) return reject("played actor or complete current pair unavailable");
    const auto& current = frozen.runtime;
    const auto destroy = engine<Destroy>(0x1183a40);
    Quote quote;
    if (query) {
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"native_diplomatic_guarantee_create_read\",\"snapshot\":";
        snapshot(out,frozen);
        out << ",\"quote\":";
        if (!frozen.outgoing_slot) {
            const auto command = create_command(current, quote);
            if (!command) return reject("ordinary create-guarantee command unavailable");
            emit_quote(out,quote);
            destroy(command,1);
        } else out << "null";
        out << '}';
        return out.str();
    }
    if (frozen.outgoing_slot || frozen.actor_guarantees.size() != static_cast<std::size_t>(count)
        || current.actor_pp != pp || current.tension != tension)
        return reject("target already guaranteed or initial count, political power, or world tension changed");
    const PostKey key{current.pair.actor, current.pair.recipient, date};
    if (std::find(posted.begin(), posted.end(), key) != posted.end())
        return reject("Post already attempted; reconcile independently without resend");
    const auto command = create_command(current, quote);
    if (!command) return reject("could not construct ordinary create-guarantee command");
    if (quote.cost != cost || quote.tension != quote_tension) {
        destroy(command, 1);
        return reject("stock guarantee cost or tension contribution quote changed");
    }
    bool submitted = false, accepted = false;
    if (post && quote.normal_ui && quote.can) {
        Frozen fresh;
        if (!read_frozen(actor,peer,date,fresh) || fresh != frozen) {
            destroy(command, 1);
            return reject("guarantees, bilateral relationships, or stock balances changed before Post");
        }
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = engine<Queue>(0xb8e400)(reinterpret_cast<void*>(current.idler));
        if (!queue) {
            destroy(command, 1);
            return reject("normal player command queue unavailable");
        }
        posted.push_back(key);
        submitted = true;
        accepted = engine<Post>(0x22c4250)(queue, command, 0);
    } else destroy(command, 1);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"native_diplomatic_guarantee_create_attempt\",\"action\":\"" << action_name
        << "\",\"command_created\":true,\"post_attempted\":" << (submitted ? "true" : "false")
        << ",\"queue_accepted\":" << (accepted ? "true" : "false") << ",\"effect_verified\":false,\"quote\":";
    emit_quote(out,quote);
    out << ",\"before\":";
    snapshot(out,frozen);
    out << '}';
    return out.str();
}

const char* __cdecl run(Address base, const char* data) {
    static thread_local std::string result;
    result = base == image && data ? dispatch(data) : reject("image context mismatch");
    return result.c_str();
}

DWORD WINAPI initialize_creation(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)
        || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x1380b34, "e85709e0ff488bd8e90e030000")
        || !pin(image, 0x1181490, "48895c24104c894c242048894c2408574883ec60")
        || !pin(image, 0x11b8460, "48895c2408574883ec30488bd9488b0d94562202")
        || !pin(image, 0x11bba00, "48895c24084c89442418555657415441554156415748")
        || !pin(image, 0x11c22b0, "40534881ec90010000488bd94883c1148b018b531c3b")
        || !pin(image, 0x11af240, "48895c24104c89442418555657415441554156415748")
        || !pin(image, 0x1186600, "48895c2410574883ec20488bd948c70100000000")
        || !pin(image, 0x11c2420, "48895c2410488974241848897c242055488bec4883ec")
        || !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90010000")
        || !pin(image, 0xd98570, "48895c2408574883ec20837a2000488bf98b5a08")
        || !pin(image, 0x1dd880, "40534883ec30803d841d4b0300488bd9")) return 13;
    return add(name,run);
}
}
}

BOOL WINAPI DllMain(HINSTANCE dll, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(dll);
        const auto thread = CreateThread(nullptr, 0, creation::initialize_creation, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
