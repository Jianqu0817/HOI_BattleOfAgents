#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <array>
#include <cstring>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#include "command_production.hpp"
namespace {
std::uintptr_t image{};
bool military_only_writes = false;
template<class T> bool read(std::uintptr_t a,T& v){SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(a),&v,sizeof(v),&n)&&n==sizeof(v);}
bool native_read(void*,std::string_view tag,iron::ProductionSnapshot& out){
 struct NativeString{char text[16]{};std::uint64_t size{},capacity=15;} name;memcpy(name.text,tag.data(),tag.size());name.size=tag.size();
 alignas(8) std::array<unsigned char,16> native_tag{};
 using Parse=void*(__fastcall*)(void*,const NativeString*);reinterpret_cast<Parse>(image+0x1168ae0)(native_tag.data(),&name);memcpy(&out.country,native_tag.data(),4);
 std::uintptr_t state{},table{},country{},vt{},idler{},manager{},owner{},data{};int count{},capacity{},checked{};unsigned char paused{};
 if(out.country<=0||!read(image+0x33dd6b0,state)||!state||!read(state+0x310,table)||!table||!read(state+0x31c,count)||out.country>=count||!read(table+out.country*8,country)||!country||!read(country,vt)||vt!=image+0x2864730||!read(country+8,checked)||checked!=out.country||!read(state+0x520,out.played)||!read(state+0x468,out.date_raw)||!read(image+0x33ddb10,idler)||!idler||!read(idler,vt)||vt!=image+0x29e58d8||!read(idler+0x6c1,paused)||paused>1||!read(country+0xf68,manager)||!manager||!read(manager+0x2a8,owner)||owner!=country||!read(manager+0x58,data)||!read(manager+0x60,capacity)||!read(manager+0x64,count)||count<0||count>100000||capacity<count||(count&&!data))return false;
 out.paused=paused==1;out.lines.reserve(count);
 for(int i=0;i<count;++i){iron::ProductionLine l;std::uintptr_t line_owner{},resolved{};if(!read(data+i*8,l.pointer)||!l.pointer||!read(l.pointer,vt)||!read(l.pointer+8,l.handle)||!read(l.pointer+0x20,line_owner)||line_owner!=manager||!read(l.pointer+0x44,l.priority)||l.priority!=i||!read(l.pointer+0xe8,l.requested)||l.requested<0||!read(l.pointer+0x18,l.active)||l.active<0||!read(l.pointer+0x1c,l.auxiliary)||l.auxiliary<0)return false;
  const auto type=static_cast<unsigned>(l.handle);
  // Naval refits are interleaved with ordinary lines in the real queue. Keep
  // their place and assignment counts; the legacy command keeps them read-only.
  if(vt!=image+0x29f8520&&vt!=image+0x29f86a0&&vt!=image+0x29f8800&&vt!=image+0x29f8c60)return false;
  if((vt==image+0x29f8520&&type!=56)||(vt==image+0x29f86a0&&type!=57)||(vt==image+0x29f8c60&&type!=71))return false;
  using Resolve=void*(__fastcall*)(const std::uint64_t*);resolved=reinterpret_cast<std::uintptr_t>(reinterpret_cast<Resolve>(image+0x2284870)(&l.handle));if(resolved!=l.pointer)return false;
  out.lines.push_back(l);
 }
 return true;
}
bool native_command(void*,const iron::ProductionLine& line,bool priority,int value,bool post,iron::ProductionCommandResult& out){
 if (military_only_writes && static_cast<unsigned>(line.handle) != 56) return false;
 std::uintptr_t idler{};if(!read(image+0x33ddb10,idler)||!idler)return false;
 using GetQueue=void*(__fastcall*)(void*);auto queue=reinterpret_cast<GetQueue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue)return false;
 using Allocate=void*(__fastcall*)(std::size_t);auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(0x38);if(!command)return false;
 using Ctor=void*(__fastcall*)(void*,void*,int);reinterpret_cast<Ctor>(image+(priority?0x11cdac0:0x11cd3e0))(command,reinterpret_cast<void*>(line.pointer),value);
 const auto address=reinterpret_cast<std::uintptr_t>(command);std::uintptr_t vt{};std::uint64_t handle{};int native_value{};
 out.constructed_verified=read(address,vt)&&vt==image+(priority?0x2a11008:0x2a113c8)&&read(address+0x28,handle)&&handle==line.handle&&read(address+0x30,native_value)&&native_value==value;
 using Destroy=void*(__fastcall*)(void*,unsigned);auto destroy=reinterpret_cast<Destroy>(image+0xe220f0);
 if(!out.constructed_verified){destroy(command,1);return false;}
 using CanExecute=bool(__fastcall*)(void*,void*);out.can_execute=reinterpret_cast<CanExecute>(image+(priority?0x11ee6b0:0x11edcc0))(command,nullptr);
 if(post&&out.can_execute){using Post=bool(__fastcall*)(void*,void*,unsigned char);out.posted=true;out.queue_accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);}
 else destroy(command,1);
 return true;
}
const char* __cdecl callback(std::uintptr_t base,const char* payload){static thread_local std::string result;iron::ProductionApi api{nullptr,native_read,native_command};result=base==image?iron::production_command(api,payload):"{\"ok\":false,\"error\":\"image mismatch\"}";return result.c_str();}
DWORD WINAPI initialize(void*){
 auto main=GetModuleHandleW(nullptr);image=reinterpret_cast<std::uintptr_t>(main);auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;
 wchar_t path[32768]{};
 if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
 const auto build = iron::game_build::identify(iron::sidecar::hash_file(path));
 if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
 if(!iron::sidecar::pin(image,0x11cd3e0,"48895c241048894c2408574883ec30418bf8")||!iron::sidecar::pin(image,0x11cdac0,"48895c241048894c2408574883ec30418bf8")||!iron::sidecar::pin(image,0x11edcc0,"48895c2408574883ec20488bf94883c128")||!iron::sidecar::pin(image,0x11ee6b0,"4883ec28837930007c13")||!iron::sidecar::pin(image,0x2284870,"4883ec288b013d68120000")||!iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048"))return 13;
 if (build == &iron::game_build::v1_19_5_0) {
     using iron::sidecar::pin;
     if (!pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24")
             || !pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000")
             || !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348")
             || !pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6c201740a")
             || !pin(image, 0x11dc3e0, "48895c24104889742418574883ec20488bf14883c1288339")
             || !pin(image, 0x11df6c0, "48895c24104889742418574883ec20488bd94883c1288339"))
         return 14;
     constexpr std::uintptr_t tables[][4] = {
         {0x2a113c8, 0xe220f0, 0x11edcc0, 0x11dc3e0},
         {0x2a11008, 0xe220f0, 0x11ee6b0, 0x11df6c0},
     };
     for (const auto& table : tables) {
         std::uintptr_t destroy{}, can{}, execute{};
         if (!read(image + table[0], destroy) || destroy != image + table[1]
                 || !read(image + table[0] + 9 * sizeof(std::uintptr_t), can) || can != image + table[2]
                 || !read(image + table[0] + 10 * sizeof(std::uintptr_t), execute) || execute != image + table[3])
             return 15;
     }
     military_only_writes = true;
 }
 return add("native_production_v1",callback);
}
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
