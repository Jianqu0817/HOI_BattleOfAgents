#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "air_v6_inventory.hpp"
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
using namespace iron::air_v6_inventory;

constexpr char operation[] = "native_air_combat_report_v1";
constexpr char schema[] = "iron.native-air-combat-report.v1";
constexpr std::array<int, 24> chart_metrics{
    0, 1, 2, 3, 10, 17, 24, 39, 36, 37, 38, 40,
    41, 42, 43, 44, 51, 58, 65, 80, 77, 78, 79, 81
};

std::uintptr_t registered_image{};

bool paused_at(std::uintptr_t image, const Country& owner, unsigned date) {
    std::uintptr_t clock{};
    int player{};
    unsigned current{};
    unsigned char paused{};
    return date && read(owner.state+0x520,player) && player==owner.index
        && read(owner.state+0x468,current) && current==date
        && read(image+0x33ddb10,clock) && typed(image,clock,0x29e58d8)
        && read(clock+0x6c1,paused) && paused==1;
}

bool chart(std::uintptr_t image, std::uintptr_t report, std::ostream& out) {
    using Total = std::int64_t* (__fastcall*)(std::uintptr_t, std::int64_t*, int, int);
    const auto total = reinterpret_cast<Total>(image+0x15b3240);
    out << '[';
    // The Days, Months and Years buttons pass these three indices to the same stock getter.
    for (int period=0; period<3; ++period) {
        std::uintptr_t ring{};
        int capacity{}, next{};
        unsigned char full{};
        if (!read(report+0x10+8*static_cast<std::uintptr_t>(period),ring) || !ring
            || !read(ring+0x20,capacity) || !read(ring+0x24,next) || !read(ring+0x28,full)
            || capacity<=0 || capacity>1000 || next<0 || next>=capacity || full>1) return false;
        if (period) out << ',';
        out << "{\"samples\":" << (full ? capacity : next) << ",\"values_raw\":[";
        for (std::size_t column=0; column<chart_metrics.size(); ++column) {
            std::int64_t value{};
            if (total(report,&value,period,chart_metrics[column])!=&value || value<0) return false;
            if (column) out << ',';
            out << value;
        }
        out << "]}";
    }
    out << ']';
    return true;
}

std::string request(std::uintptr_t image, const char* wire) {
    const auto args = words(wire);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_air_combat_report_v1\",\"ready\":true,\"read_only\":true}";
    if (args.size()<3 || args.size()>19 || args[0]!="regions")
        return error("expected regions TAG date and at most 16 strategic region IDs");
    Country owner;
    unsigned date{};
    if (!country(image,args[1],owner) || !number(args[2],date) || !paused_at(image,owner,date))
        return error("requires the current paused player and exact game date");
    std::uintptr_t manager{};
    std::vector<std::uintptr_t> countries, areas, reports;
    if (!read(owner.state+0x690,manager) || !typed(image,manager,0x29d5218)
        || !array(manager+0x30,countries) || static_cast<std::size_t>(owner.index)>=countries.size()
        || !array(owner.state+0x2e0,areas)) return error("strategic air or world region table unavailable");
    const auto player_air = countries[owner.index];
    if (!typed(image,player_air,0x29d50f8) || !array(player_air+0x158,reports))
        return error("current player's original air statistics table unavailable");

    std::vector<unsigned> seen;
    std::ostringstream out;
    out << "{\"ok\":true,\"read_only\":true,\"schema\":\"" << schema << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"regions\":[";
    for (std::size_t i=3;i<args.size();++i) {
        unsigned region{}, original_id{};
        if (!number(args[i],region) || !region || region>=areas.size() || !typed(image,areas[region],0x29ea078)
            || !read(areas[region]+0x58,original_id) || original_id!=region || region>=reports.size())
            return error("requested region is not on the original strategic map");
        for (unsigned prior:seen) if (prior==region) return error("duplicate strategic region");
        seen.push_back(region);
        if (i!=3) out << ',';
        out << "{\"region_id\":" << region << ",\"totals\":";
        // The region tooltip's original lookup 0xcb1900 uses the public map ID, not the air-power ordinal.
        if (!reports[region]) out << "null";
        else if (!chart(image,reports[region],out)) return error("original air statistics sample data unavailable");
        out << '}';
    }
    if (!paused_at(image,owner,date)) return error("current player or date changed");
    return out.str()+"]}";
}

const char* __cdecl callback(std::uintptr_t image,const char* wire) {
    static thread_local std::string out;
    out = image==registered_image ? request(image,wire) : error("image base mismatch");
    return out.c_str();
}

DWORD WINAPI initialize(void*) {
    registered_image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t executable[32768]{};
    if (!GetModuleFileNameW(nullptr,executable,32768)
        || iron::game_build::identify(iron::sidecar::hash_file(executable))!=&iron::game_build::v1_19_5_0) return 12;
    using iron::sidecar::pin;
    if (!pin(registered_image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd6efb")
        || !pin(registered_image,0xc07690,"48895c2410574883ec30803d707fa8020048")
        || !pin(registered_image,0xcb1900,"48635258488b8158010000488b04d0c38d04")
        || !pin(registered_image,0x15b3240,"48895c2418574963c04533d24c89124c8bda")
        || !pin(registered_image,0x19149cd,"458b8734160000488d55d8488b8d60010000")) return 13;
    std::array<int,24> original_metrics{};
    if (!read(registered_image+0x2a89090,original_metrics) || original_metrics!=chart_metrics) return 13;
    return add(operation,callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if (reason==DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const HANDLE thread = CreateThread(nullptr,0,initialize,nullptr,0,nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
