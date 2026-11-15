#define IRON_TOOLTIP_TEST_HOST
#include "tooltip_probe_v1_sidecar.cpp"
#include <iostream>
#include <stdexcept>
namespace {
std::uintptr_t window{},state{},base{};int shows{};bool fail{},drift{},hud_drift{};
template<class T>void put(std::uintptr_t at,T v){memcpy(reinterpret_cast<void*>(at),&v,sizeof(v));}
void check(bool v,const char* what){if(!v)throw std::runtime_error(what);}
void bytes(std::uintptr_t at,std::string_view h){auto d=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<h.size();i+=2)*reinterpret_cast<unsigned char*>(at+i/2)=static_cast<unsigned char>((d(h[i])<<4)|d(h[i+1]));}
bool has(const std::string& s,const char* p){return s.find(p)!=s.npos;}
void show_window(void* object){check(reinterpret_cast<std::uintptr_t>(object)==window,"exact this");++shows;auto& f=*reinterpret_cast<unsigned char*>(window+0x75);if(!fail&&!(f&0x10))f|=8;if(drift)put(state+0x468,124);if(hud_drift)put(base+0x33ddb19,static_cast<unsigned char>(1));}
}
void* TooltipTestFunction(std::uintptr_t rva){if(rva==0x2312270)return reinterpret_cast<void*>(&show_window);throw std::runtime_error("probe must only call normal show");}
int main(){try{
base=reinterpret_cast<std::uintptr_t>(VirtualAlloc(nullptr,0x38a3000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(base!=0,"allocation");
bytes(base+0x2666b0,"48895c2410488974241848894c240857415641574883ec304c8bf133ff897c24");
bytes(base+0x2666f8,"e8d3a7faff488bc8e85bb0faff0fb6501084d20f94c188481084d20f8579010000");
bytes(base+0x210ed0,"488b05a1c91c03c3");bytes(base+0x211760,"488d8178010000c3");
bytes(base+0x2bb5d7,"4533ed418bdd899db80a0000e8e858f5ff488bc8e87061f5ff443868100f840c210000");
bytes(base+0x120530,"40534883ec20488b5118488bd94883fa0f762c488b0948ff");bytes(base+0xe33a10,"488b8160070000c3");
bytes(base+0x2311eb0,"40534883ec2033d2488bd9e8a0a20000488b03488bcb4883c4205b48ffa080020000");
bytes(base+0x231c160,"440fb641750fb6c24180e0f7c0e003440ac04488417584d2740c488bd1488b4968e97a04faffc3");
bytes(base+0x174a9c0,"488b8988000000488b0148ff6060");bytes(base+0x2bb602,"488b8ee8040000488b01ff9080000000");
alignas(8) unsigned char w[0x200]{},g[0x200]{},idler[0x800]{},st[0x600]{};window=reinterpret_cast<std::uintptr_t>(w);put(window,base+0x2bb7e50);put(window+0x75,static_cast<unsigned char>(0x29));
put(base+0x2bb7e50+0x80,base+0x2311eb0);put(base+0x2bb7e50+0x280,base+0x174a9c0);auto gui=reinterpret_cast<std::uintptr_t>(g);state=reinterpret_cast<std::uintptr_t>(st);auto id=reinterpret_cast<std::uintptr_t>(idler);
put(id+0x4e8,window);put(base+0x33dd878,gui);put(base+0x33ddb08,id);put(base+0x33dd6b0,state);put(id,base+0x29e58d8);put(base+0x29e58d8+0x130,base+0xe33a10);put(id+0x6c1,static_cast<unsigned char>(1));put(gui+0x188,static_cast<unsigned char>(1));put(state+0x468,123);
bytes(base+0x2312270,"40534883ec20f6417510488bd97519b201e8da9e0000488b03488bcb4883c4205b48ffa0780200004883c4205bc3");
bytes(base+0x2311ee0,"488b8988000000488b0148ff6058");put(base+0x2bb7e50+0x78,base+0x2312270);put(base+0x2bb7e50+0x278,base+0x2311ee0);
put(gui+0x188,static_cast<unsigned char>(0));put(window+0x75,static_cast<unsigned char>(0x21));
using iron::tooltip_probe::operation;
check(has(operation(base,"status"),"\"tooltip_window_visible\":false")&&shows==0,"status read-only");
check(has(operation(base,"show_existing"),"\"window_show_verified\":true")&&shows==1&&w[0x75]==0x29,"normal show sets only visible bit");
check(has(operation(base,"show_existing"),"\"already_visible\":true")&&shows==1,"already visible does not reshow");
put(window+0x75,static_cast<unsigned char>(0x21));put(gui+0x188,static_cast<unsigned char>(1));check(has(operation(base,"show_existing"),"disable ordinary")&&shows==1,"enabled guard");put(gui+0x188,static_cast<unsigned char>(0));
put(id+0x6c1,static_cast<unsigned char>(0));check(has(operation(base,"show_existing"),"pause the game")&&shows==1,"pause guard");put(id+0x6c1,static_cast<unsigned char>(1));
put(window+0x75,static_cast<unsigned char>(0x31));check(has(operation(base,"show_existing"),"show effect was not observed")&&shows==2,"normal lock remains honored");put(window+0x75,static_cast<unsigned char>(0x21));
fail=true;check(has(operation(base,"show_existing"),"show effect was not observed"),"failed show readback");fail=false;
put(base+0x2bb7e50+0x78,base+1);auto prior=shows;check(has(operation(base,"show_existing"),"snapshot unavailable")&&shows==prior,"show slot guard");put(base+0x2bb7e50+0x78,base+0x2312270);
put(window,base+1);check(has(operation(base,"show_existing"),"snapshot unavailable")&&shows==prior,"window type guard");put(window,base+0x2bb7e50);
put(base+0x2312270,static_cast<unsigned char>(0));check(has(operation(base,"show_existing"),"pins mismatch")&&shows==prior,"show byte pin");put(base+0x2312270,static_cast<unsigned char>(0x40));
check(has(operation(base,"show_existing extra"),"expected status")&&has(operation(base,"set 0 1"),"expected status"),"probe has no toggle interface");
drift=true;check(has(operation(base,"show_existing"),"stable paused state"),"date guard");drift=false;put(state+0x468,123);put(window+0x75,static_cast<unsigned char>(0x21));
hud_drift=true;check(has(operation(base,"show_existing"),"HUD changed"),"HUD guard");
VirtualFree(reinterpret_cast<void*>(base),0,MEM_RELEASE);std::cout<<"tooltip probe synthetic: status, normal show, disabled/pause/type/slot/pins/lock guards, idempotency, failure, date/HUD checks passed\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
