#define IRON_TOOLTIP_TEST_HOST
#include "tooltip_v1_sidecar.cpp"
#include <iostream>
#include <stdexcept>
namespace {
std::uintptr_t gui{},state{};int calls{},destroys{};bool drift{},fail{},change_hud{};std::uintptr_t base{};
template<class T>void put(std::uintptr_t at,T v){memcpy(reinterpret_cast<void*>(at),&v,sizeof(v));}
void check(bool v,const char* what){if(!v)throw std::runtime_error(what);}
void bytes(std::uintptr_t at,std::string_view h){auto d=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<h.size();i+=2)*reinterpret_cast<unsigned char*>(at+i/2)=static_cast<unsigned char>((d(h[i])<<4)|d(h[i+1]));}
iron::tooltip::Result* toggle(iron::tooltip::Result* r){++calls;if(!fail){*reinterpret_cast<unsigned char*>(gui+0x188)^=1;r->flag=1;}if(drift)put(state+0x468,124);if(change_hud)put(base+0x33ddb19,static_cast<unsigned char>(1));return r;}
void destroy(iron::tooltip::NativeString*){++destroys;}
bool has(const std::string& s,const char* p){return s.find(p)!=s.npos;}
}
void* TooltipTestFunction(std::uintptr_t rva){if(rva==0x2666b0)return reinterpret_cast<void*>(&toggle);if(rva==0x120530)return reinterpret_cast<void*>(&destroy);throw std::runtime_error("unexpected method");}
int main(){try{
base=reinterpret_cast<std::uintptr_t>(VirtualAlloc(nullptr,0x38a3000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(base!=0,"allocation");
bytes(base+0x2666b0,"48895c2410488974241848894c240857415641574883ec304c8bf133ff897c24");
bytes(base+0x2666f8,"e8d3a7faff488bc8e85bb0faff0fb6501084d20f94c188481084d20f8579010000");
bytes(base+0x210ed0,"488b05a1c91c03c3");bytes(base+0x211760,"488d8178010000c3");
bytes(base+0x2bb5d7,"4533ed418bdd899db80a0000e8e858f5ff488bc8e87061f5ff443868100f840c210000");
bytes(base+0x120530,"40534883ec20488b5118488bd94883fa0f762c488b0948ff");bytes(base+0xe33a10,"488b8160070000c3");
alignas(8) unsigned char g[0x200]{},idler[0x800]{},st[0x600]{};gui=reinterpret_cast<std::uintptr_t>(g);state=reinterpret_cast<std::uintptr_t>(st);auto id=reinterpret_cast<std::uintptr_t>(idler);
put(base+0x33dd878,gui);put(base+0x33ddb08,id);put(base+0x33dd6b0,state);put(id,base+0x29e58d8);put(base+0x29e58d8+0x130,base+0xe33a10);put(id+0x6c1,static_cast<unsigned char>(1));put(gui+0x188,static_cast<unsigned char>(1));put(state+0x468,123);
using iron::tooltip::operation;
check(has(operation(base,"status"),"\"tooltip_enabled\":true")&&calls==0,"status read-only");
check(has(operation(base,"set 1 0"),"\"enabled_state_verified\":true")&&calls==1&&destroys==1&&g[0x188]==0,"disable invokes normal handler and destroys result");
check(has(operation(base,"set 0 0"),"\"already_desired\":true")&&calls==1,"idempotent no toggle");
check(has(operation(base,"set 1 1"),"expected tooltip state mismatch")&&calls==1,"strict expected state");
check(has(operation(base,"set 0 1"),"\"tooltip_enabled\":true")&&calls==2,"normal restoration");
put(id+0x6c1,static_cast<unsigned char>(0));check(has(operation(base,"set 1 0"),"pause the game")&&calls==2,"pause guard");put(id+0x6c1,static_cast<unsigned char>(1));
check(has(operation(base,"set 1 2"),"expected status")&&has(operation(base,"status extra"),"expected status")&&calls==2,"strict payload");
put(gui+0x188,static_cast<unsigned char>(2));check(has(operation(base,"status"),"snapshot unavailable"),"invalid native flag");put(gui+0x188,static_cast<unsigned char>(1));
put(base+0x33dd878,std::uintptr_t{0});check(has(operation(base,"set 1 0"),"snapshot unavailable")&&calls==2,"missing GUI");put(base+0x33dd878,gui);
put(id,base+1);check(has(operation(base,"status"),"snapshot unavailable"),"idler identity");put(id,base+0x29e58d8);
put(base+0x2666b0,static_cast<unsigned char>(0));check(has(operation(base,"set 1 0"),"pins mismatch")&&calls==2,"pin guard");put(base+0x2666b0,static_cast<unsigned char>(0x48));
fail=true;check(has(operation(base,"set 1 0"),"toggle handler failed")&&calls==3&&destroys==3,"failed handler and cleanup");fail=false;
drift=true;check(has(operation(base,"set 1 0"),"stable paused state")&&calls==4,"post-call date guard");drift=false;put(state+0x468,123);check(has(operation(base,"set 0 1"),"\"tooltip_enabled\":true"),"restore after reported date drift");
change_hud=true;check(has(operation(base,"set 1 0"),"HUD state changed"),"HUD preservation guard");change_hud=false;put(base+0x33ddb19,static_cast<unsigned char>(0));check(has(operation(base,"set 0 1"),"\"hud_hidden\":false"),"final restore preserves full HUD");
VirtualFree(reinterpret_cast<void*>(base),0,MEM_RELEASE);std::cout<<"tooltip v1 synthetic: status, disable, restore, expected-state, pause, pins, payload, identity, handler failure, date and HUD guards passed\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
