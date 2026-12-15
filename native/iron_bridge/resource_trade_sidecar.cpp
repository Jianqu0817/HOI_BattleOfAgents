#include "resource_trade_command.hpp"
#ifndef IRON_RESOURCE_TRADE_HOST
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#endif
#include <string>
#if IRON_RESOURCE_TRADE_VERSION >= 7
#define RESOURCE_TRADE_OPERATION "native_resource_trade_v7"
#elif IRON_RESOURCE_TRADE_VERSION >= 6
#define RESOURCE_TRADE_OPERATION "native_resource_trade_v6"
#elif IRON_RESOURCE_TRADE_VERSION == 5
#define RESOURCE_TRADE_OPERATION "native_resource_trade_v5"
#elif IRON_RESOURCE_TRADE_VERSION == 4
#define RESOURCE_TRADE_OPERATION "native_resource_trade_v4"
#elif IRON_RESOURCE_TRADE_VERSION == 3
#define RESOURCE_TRADE_OPERATION "native_resource_trade_exp_v3"
#elif IRON_RESOURCE_TRADE_VERSION == 2
#define RESOURCE_TRADE_OPERATION "native_resource_trade_exp_v2"
#else
#define RESOURCE_TRADE_OPERATION "native_resource_trade_exp_v1"
#endif
namespace {
std::uintptr_t resource_trade_image{};
const char* resource_trade_callback(std::uintptr_t base,const char* payload){
 static thread_local std::string result;
 result=base==resource_trade_image?iron::resource_trade(base,payload):"{\"ok\":false,\"error\":\"image mismatch\"}";
#if IRON_RESOURCE_TRADE_VERSION == 5
 if(base==resource_trade_image && std::string_view(payload)=="status")result=R"({"ok":true,"operation":"native_resource_trade_v5","ready":true,"abi_ready":true,"experimental":false,"live_validated":true,"normal_command_queue":true,"existing_manual_positive_adjust":true,"new_contract":true,"cancel_contract":true,"selected_resource_only":true,"candidate_scope":"selected_resource_initialized_normal_rows","fresh_ui_gate":true,"native_quote":true,"cancel_requires_current_normal_exporter_gate":true,"convoy_cost":null,"validated_scope":{"buyer_native_index":16,"exporter_native_index":1,"resource_native_index":7,"quantity_sequence":[16,0,16],"date_raw":60793818},"evidence":"runs/full_api_20261112/continuous_20261113/trade_lifecycle/live_acceptance.json + save_acceptance.json"})";
#endif
#if IRON_RESOURCE_TRADE_VERSION == 2
 if(base==resource_trade_image && std::string_view(payload)=="status")result=R"({"ok":true,"operation":"native_resource_trade_exp_v2","ready":false,"experimental":true,"live_validated":false,"inspect_own_imports":true,"native_quote":true,"build_only":true,"post":false,"normal_ui_candidate_snapshot":true,"candidate_scope":"selected_resource_cached_rows","missing":"fresh normal gate and command post readback"})";
#endif
#if IRON_RESOURCE_TRADE_VERSION == 3
 if(base==resource_trade_image && std::string_view(payload)=="status")result=R"({"ok":true,"operation":"native_resource_trade_exp_v3","ready":false,"experimental":true,"live_validated":false,"normal_ui_candidate_snapshot":true,"fresh_ui_gate":true,"native_quote":true,"trade_build":true,"trade_post":true,"candidate_scope":"selected_resource_initialized_normal_rows","missing":"live normal command effect and rejection readback"})";
#endif
#if IRON_RESOURCE_TRADE_VERSION == 4
 if(base==resource_trade_image && std::string_view(payload)=="status")result=R"({"ok":true,"operation":"native_resource_trade_v4","ready":true,"abi_ready":true,"experimental":false,"live_validated":true,"normal_command_queue":true,"existing_manual_positive_adjust":true,"selected_resource_only":true,"resource_scope":"currently_selected_normal_resource","validated_scope":{"buyer_native_index":16,"exporter_native_index":1,"resource_native_index":7,"quantity_sequence":[16,8,16],"date_raw":60793800},"new_contract":false,"cancel_contract":false,"other_resources_validated":false,"normal_ui_candidate_snapshot":true,"fresh_ui_gate":true,"native_quote":true,"trade_build":true,"trade_post":true,"restore_semantics":"economic quantities and native contract fields; rebuilt contract identity and recalc metadata may change","evidence":"runs/full_api_20261112/resume_20261112/trade_live/acceptance.json + save_acceptance.json"})";
#endif
#if IRON_RESOURCE_TRADE_VERSION == 6
 if(base==resource_trade_image && std::string_view(payload)=="status")result=R"({"ok":true,"operation":"native_resource_trade_v6","ready":false,"abi_ready":true,"experimental":true,"live_validated":false,"normal_command_queue":true,"all_initialized_resources":true,"presentation_selection_restored":true,"normal_cancel_own_contract_route":true,"fresh_positive_trade_gate":true,"new_contract":true,"cancel_contract":true,"existing_manual_positive_adjust":true,"convoy_cost":null})";
#endif
#if IRON_RESOURCE_TRADE_VERSION >= 7
 if(base==resource_trade_image && std::string_view(payload)=="status")result=R"({"ok":true,"operation":"native_resource_trade_v7","ready":true,"abi_ready":true,"experimental":false,"live_validated":true,"normal_command_queue":true,"all_initialized_resources":true,"presentation_selection_restored":true,"normal_cancel_own_contract_route":true,"fresh_positive_trade_gate":true,"new_contract":true,"cancel_contract":true,"existing_manual_positive_adjust":true,"convoy_cost":null,"unavailable_exporter_natural_live_case_validated":false,"unavailable_exporter_evidence":"normal PE cancellation route and missing-UI-row host; current fixture has no natural unavailable exporter contract","validated_scope":{"buyer_native_index":16,"date_raw":60793823,"adjust_resource":6,"adjust_exporter":48,"adjust_quantities":[24,16,24],"new_cancel_resource":2,"new_cancel_exporter":1,"new_quantity":8,"discovered_resource_indices":[1,2,3,4,5,6,7]},"evidence":"runs/full_api_20261112/continuous_20261113/trade_v6/live_acceptance.json","validation_implementation":"v6a identical trade path; v7 adds explicit resource catalog and distinct registration"})";
#endif
 return result.c_str();
}
#ifndef IRON_RESOURCE_TRADE_HOST
DWORD WINAPI resource_trade_initialize(void*){
 resource_trade_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
 auto bridge=GetModuleHandleW(L"iron_bridge.dll");
 auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;
 if(!add)return 11;
 wchar_t path[32768]{};
 if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
 const auto build = iron::game_build::identify(iron::sidecar::hash_file(path));
#if IRON_RESOURCE_TRADE_VERSION == 4 || IRON_RESOURCE_TRADE_VERSION == 5
 if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
#else
 if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
 auto pin=[&](std::uintptr_t rva,const char*hex){return iron::sidecar::pin(resource_trade_image,rva,hex);};
 if(!pin(0x16d9eb0,"c6410800488d05cd543801c7410cffffffff4533d24c895110488901c74118ffff00004c89511c8b02894128418b0089412c8b442428894138488bc14c894930c3"))return 13;
 if(!pin(0x16dabf0,"40534883ec20488bd94883c1288339007e3ee8e9cf52ff488bc8e8a1d306ff84c0742d837b2c0048"))return 13;
 if(!pin(0xd07480,"40574883ec304883bae000000000488bf97e6048837c2460007e58488d4c2448c744242001000000"))return 13;
 if(!pin(0xd10330,"48895c240848896c2410488974241848897c242041564883ec20488b9940070000498be84863814c0700004c8bf2488d34c3483bde7443660f1f8400"))return 13;
 if(!pin(0xc08790,"40534883ec3048833d124f7d0200488bd975088b014883c4"))return 13;
 if(!pin(0xe22190,"40534883ec20488d0503d39701488bd9488901f6c201740a"))return 13;
 if(!pin(0x25a01dc,"40534883ec20488bd9eb0f488bcbe89dea040085c0741348"))return 13;
 if(!pin(0x1d45504,"4d8b86701100004983c008895c24204c8bc8488bd6498bcfe88f4999ff"))return 13;
 if(!pin(0x1d46b52,"488b8e60110000e8a2f094ff48895c24204c8d4d674c8d457f488bd0488d4c2430e80809fcfe488b0849be09e1d1c6"))return 13;
 if(!pin(0x1d45817,"040000e861f9e4feeb1e498b8e5811000048"))return 13;
 if(!pin(0xd15817,"4885ff0f84b5feffff4585ff7f4c488bd7488bcee8905b0000488d4d48e8"))return 13;
#if IRON_RESOURCE_TRADE_VERSION >= 2
 if(!pin(0xe31135,"488bd7488bc8e80038d8ff90488987b8060000"))return 13;
 if(!pin(0xbb6144,"4c8bc6488b9680010000488bc8e82aeaad00eb03498bc748898640010000c644242000ba39"))return 13;
 if(!pin(0x1d4c720,"405356574883ec30803de22e940100488bd90f84dd000000803df10969010075"))return 13;
 if(!pin(0x16983c6,"4d8b87d8220000488bd6498bcde898456b0084c00f84effdffff"))return 13;
#endif
#if IRON_RESOURCE_TRADE_VERSION >= 3
 if(!pin(0x1d4c970,"48895c24185556574154415541564157488dac24e0feffff4881ec200200000f29b424100200004d8be84c8bf2488bf9"))return 13;
 if(!pin(0xd0c900,"48895c24104c894c24204c8944241848894c24085556574154415541564157488dac24f0fdffff4881ec10030000488b"))return 13;
 if(!pin(0x2572ef0,"4c8b0148b809e1d1c6116bf12949f7e848c1fa0e488bc248c1e83f4803d04869c2a08601004c2bc04981f850c300007c"))return 13;
 if(!pin(0xed9640,"40534883ec3049ba09e1d1c6116bf129498bc248f7a9a8030000498bc24c8bca"))return 13;
 if(!pin(0xb8e400,"488b8930050000488b0148ffa0880000"))return 13;
 if(!pin(0x22c4250,"48895c2408555657488dac2470ffffff4881ec90010000488bfa488bd933f689"))return 13;
 if(!pin(0x1d46e59,"4c8d4c2438488d4424304c897424284c8bc54889442420488d542460488bcee8835afcfe488b8f5811"))return 13;
 if(!pin(0x16965d8,"4c8b80f81100004180b8d107000000753e"))return 13;
#endif
#if IRON_RESOURCE_TRADE_VERSION >= 6
 if(!pin(0x1d4c960,"488b5120488b89880b0000e930b094ff")||
 !pin(0x16979a0,"40534883ec30488bd9483b91d8220000745a488b4130488991d8220000")||
 !pin(0x1697910,"48895c2408574883ec20488bf9488d158c206b00")||
 !pin(0x1d496bc,"488bb8f811000080bfd1070000000f8581010000")||
 !pin(0x1d49790,"488b87400700004c8b04c8488b452049398090000000750a4c890241ffc14883c208")||
 !pin(0x1d4980d,"498bcce80baafcfec7442420000000004c8bcb4c8bc0498bd5488bcee8820699ff90"))return 13;
#endif
#if IRON_RESOURCE_TRADE_VERSION == 4 || IRON_RESOURCE_TRADE_VERSION == 5
 if (build == &iron::game_build::v1_19_5_0) {
     // All three ordinary operations use the same CCreateTradeCommand dispatch.
     constexpr std::uintptr_t trade_vtable = 0x2a5f388;
     constexpr unsigned slots[] = {0, 9, 10};
     constexpr std::uintptr_t methods[] = {0xe22190, 0x16dabf0, 0x16da8a0};
     if (!pin(0x16da8a0, "48895c2410488974241848897c242041564883ec20448b49")) return 14;
     for (unsigned i = 0; i < std::size(slots); ++i) {
         std::uintptr_t method{};
         SIZE_T bytes{};
         const auto slot = resource_trade_image + trade_vtable + slots[i] * sizeof(method);
         if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(slot), &method,
                 sizeof(method), &bytes) || bytes != sizeof(method) || method != resource_trade_image + methods[i])
             return 14;
     }
 }
#endif
 return add(RESOURCE_TRADE_OPERATION,resource_trade_callback);
}
#endif
}
#ifndef IRON_RESOURCE_TRADE_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){
 if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,resource_trade_initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;
}
#endif
