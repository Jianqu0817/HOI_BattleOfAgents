#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <unordered_set>
#include "air_v6_inventory.hpp"
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
using namespace iron::air_v6_inventory;
using Address = std::uintptr_t;
using Handle = std::uint64_t;
constexpr auto operation_name = "native_air_transfer_cancel_v1";
constexpr auto scope = "played_own_unattached_ground_wing_transfer";
constexpr Address vtable = 0x2a96d68, ctor = 0x19cc750, checker = 0x19d4670, destructor = 0xe220f0;
Address registered_image{};

struct Transfer {
    Wing wing;
    bool army_attached{};
    bool cancellation_pending{};
    std::int64_t progress{};
};

bool inventory(Address image, const Country& owner, std::vector<Transfer>& result) {
    std::vector<Base> ground_bases;
    std::vector<Wing> owned;
    if (!bases(image, owner, ground_bases) || !wings(image, owner, owned)) return false;
    std::unordered_set<Handle> ground, identities;
    for (const auto& base : ground_bases) {
        if (static_cast<unsigned>(base.handle) != 65 || !ground.insert(base.handle).second) return false;
    }
    for (const auto& wing : owned) {
        if (!ground.contains(wing.base)) continue;
        if (static_cast<unsigned>(wing.handle) != 69 || !identities.insert(wing.handle).second) return false;
        Transfer transfer{wing};
        Address army{};
        unsigned char pending{};
        if (!read(wing.pointer + 0x9b8, army) || !read(wing.pointer + 0x78, pending)
                || pending > 1 || !read(wing.pointer + 0x50, transfer.progress)) return false;
        transfer.army_attached = army != 0;
        transfer.cancellation_pending = pending != 0;
        result.push_back(transfer);
    }
    return true;
}
void describe(std::ostream& out, const Transfer& transfer) {
    out << R"({"wing_handle":"0x)" << std::hex << transfer.wing.handle
        << R"(","base_handle":"0x)" << transfer.wing.base
        << R"(","destination_handle":"0x)" << transfer.wing.destination << std::dec
        << R"(","aircraft_count":)" << transfer.wing.count
        << R"(,"army_attached":)" << (transfer.army_attached ? "true" : "false")
        << R"(,"cancellation_pending":)" << (transfer.cancellation_pending ? "true" : "false")
        << R"(,"transfer_progress_raw":)" << transfer.progress << '}';
}

std::string build_or_post(Address image, Address idler, const Transfer& transfer, bool post) {
    using Queue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using Constructor = void* (__fastcall*)(void*, void*);
    using Can = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    using Destroy = void (__fastcall*)(void*, unsigned);
    auto* queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) return error("normal command queue unavailable");
    auto* command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0x38);
    if (!command) return error("game allocator returned null");
    reinterpret_cast<Constructor>(image + ctor)(command, reinterpret_cast<void*>(transfer.wing.pointer));
    const auto address = reinterpret_cast<Address>(command);
    const auto destroy = reinterpret_cast<Destroy>(image + destructor);
    Handle command_wing{};
    unsigned char default_flag{};
    if (!typed(image, address, vtable) || !read(address + 0x28, command_wing)
            || command_wing != transfer.wing.handle || !read(address + 0x30, default_flag) || default_flag != 0) {
        destroy(command, 1);
        return error("ordinary cancel constructor fields differ");
    }
    const bool can = reinterpret_cast<Can>(image + checker)(command, nullptr);
    bool queued = false;
    if (post && can) queued = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    else destroy(command, 1);
    std::ostringstream out;
    out << R"({"ok":)" << (!post || queued ? "true" : "false")
        << R"(,"operation":")" << operation_name << R"(","scope":")" << scope
        << R"(","constructed_verified":true,"can_execute":)" << (can ? "true" : "false")
        << R"(,"posted":)" << (post && can ? "true" : "false")
        << R"(,"queue_accepted":)" << (queued ? "true" : "false")
        << R"(,"effect_status":"unknown","before":)";
    describe(out, transfer);
    out << '}';
    return out.str();
}

std::string operation(Address image, std::string_view payload) {
    const auto args = words(payload);
    if (args.size() == 1 && args[0] == "status")
        return R"({"ok":true,"operation":"native_air_transfer_cancel_v1","ready":true,"abi_ready":true,"normal_command_queue":true,"in_transit_cancel":true,"live_validated":true,"experimental":false})";
    const bool listing = args.size() == 2 && args[0] == "list";
    if (!listing && (args.size() != 6 || (args[0] != "buildCancel" && args[0] != "postCancel")))
        return error("expected list TAG or buildCancel/postCancel TAG DATE WING SOURCE DESTINATION");
    Country owner;
    Address idler{};
    unsigned date{};
    unsigned char paused{};
    if (!country(image, args[1], owner) || owner.index != owner.played || !read(owner.state + 0x468, date)
            || !read(image + 0x33ddb10, idler) || !typed(image, idler, 0x29e58d8)
            || !read(idler + 0x6c1, paused) || paused != 1)
        return error("current played country and paused clock required");
    std::vector<Transfer> rows;
    if (!inventory(image, owner, rows)) return error("own ground-wing transfer inventory unavailable");
    if (listing) {
        std::ostringstream out;
        out << R"({"ok":true,"operation":")" << operation_name << R"(","scope":")" << scope
            << R"(","country":")" << args[1] << R"(","date_raw":)" << date
            << R"(,"paused":true,"played":true,"wings":[)";
        for (std::size_t i = 0; i < rows.size(); ++i) {
            if (i) out << ',';
            describe(out, rows[i]);
        }
        out << "]}";
        return out.str();
    }
    unsigned expected_date{};
    Handle wing{}, source{}, destination{};
    if (!number(args[2], expected_date) || expected_date != date || !handle(args[3], wing)
            || !handle(args[4], source) || !handle(args[5], destination) || !destination || source == destination
            || static_cast<unsigned>(wing) != 69 || static_cast<unsigned>(source) != 65
            || static_cast<unsigned>(destination) != 65)
        return error("same-hour wing and exact distinct native ground airports required");
    const auto found = std::find_if(rows.begin(), rows.end(), [wing](const Transfer& row) {
        return row.wing.handle == wing;
    });
    if (found == rows.end() || found->wing.base != source || found->wing.destination != destination
            || found->army_attached || found->cancellation_pending || !found->wing.count)
        return error("cancellation needs the same own unattached in-transit wing and no existing cancel request");
    return build_or_post(image, idler, *found, args[0] == "postCancel");
}

bool native_pins(Address image) {
    using iron::sidecar::pin;
    return pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24")
        && pin(image, 0xc07690, "48895c2410574883ec30803d707fa80200488bd90f84dd00")
        && pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000")
        && pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348")
        && pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048")
        && pin(image, ctor, "48894c2408534883ec20488bd9c6410800c7410cffffffff")
        && pin(image, checker, "40534883ec20488d5928488bcbe88e8081ff84c0743e833b")
        && pin(image, destructor, "40534883ec20488d05a3d39701488bd9488901f6c201740a")
        && pin(image, 0x19d1980, "48895c2408574883ec20488bf94883c12883390075068379")
        && pin(image, 0xfe1730, "40534883ec20c6417801488bd948837950007f05e8770000")
        && typed(image, image + vtable, destructor)
        && typed(image, image + vtable + 9 * sizeof(Address), checker)
        && typed(image, image + vtable + 10 * sizeof(Address), 0x19d1980);
}

const char* __cdecl callback(Address image, const char* payload) {
    static thread_local std::string result;
    result = image == registered_image ? operation(image, payload) : error("image base mismatch");
    return result.c_str();
}
DWORD WINAPI initialize(void*) {
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)
            || iron::game_build::identify(iron::sidecar::hash_file(path)) != &iron::game_build::v1_19_5_0)
        return 12;
    registered_image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    if (!native_pins(registered_image)) return 13;
    return add(operation_name, callback);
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
