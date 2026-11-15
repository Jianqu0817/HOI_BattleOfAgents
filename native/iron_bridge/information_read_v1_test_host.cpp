#define IRON_INFORMATION_READ_TEST_HOST
#include "information_read_v1_sidecar.cpp"
#include <iostream>
#include <stdexcept>
namespace {
void check(bool ok,const char* name){if(!ok)throw std::runtime_error(name);}
template<class T>void put(std::uintptr_t p,const T& v){memcpy(reinterpret_cast<void*>(p),&v,sizeof(v));}
void bytes(std::uintptr_t p,std::string_view h){auto digit=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<h.size();i+=2)*reinterpret_cast<unsigned char*>(p+i/2)=static_cast<unsigned char>((digit(h[i])<<4)|digit(h[i+1]));}
void name(std::uintptr_t p,const char* s){auto n=strlen(s);check(n<=15,"fake inline key length");memcpy(reinterpret_cast<void*>(p),s,n);put(p+16,static_cast<std::uint64_t>(n));put(p+24,std::uint64_t{15});}
}
int main(){using namespace iron::information_read;try{
 auto image=reinterpret_cast<std::uintptr_t>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image");
 bytes(image+0x705674,"488b05059bcd024885c00f859f00");bytes(image+0x70513d,"488d052ce81502488901448979084883");bytes(image+0x70519c,"4489be90000000899e98000000");bytes(image+0x707d98,"498b5e104963461c488d3cc3");bytes(image+0x707f53,"458bc441ffc4488d542430488bc8e8aad1ffff");
 alignas(8) unsigned char state[0x500]{},catalog[0x40]{},null_tactic[0x178]{},tactic[0x178]{};
 std::uintptr_t rows[]={reinterpret_cast<std::uintptr_t>(null_tactic),reinterpret_cast<std::uintptr_t>(tactic)};
 put(image+0x33dd6b0,reinterpret_cast<std::uintptr_t>(state));put(image+0x33df180,reinterpret_cast<std::uintptr_t>(catalog));put(reinterpret_cast<std::uintptr_t>(state)+0x468,unsigned{60793818});
 auto c=reinterpret_cast<std::uintptr_t>(catalog),a=rows[0],b=rows[1];put(c+0x10,reinterpret_cast<std::uintptr_t>(rows));put(c+0x18,int{2});put(c+0x1c,int{2});
 put(a,image+0x28639d0);put(a+0x98,unsigned{0});name(a+0x10,"nullCombat");put(b,image+0x2863970);put(b+0x98,unsigned{1});name(b+0x10,"tactic_attack");
 auto result=operation(image,"tactics 60793818");check(result.find("\"ok\":true")!=std::string::npos,"valid catalog");check(result.find("tactic_attack")!=std::string::npos,"key readback");
 check(operation(image,"tactics 60793819").find("date changed")!=std::string::npos,"date guard");
 put(b+0x98,unsigned{2});check(operation(image,"tactics 60793818").find("validation failed")!=std::string::npos,"ID vector index guard");put(b+0x98,unsigned{1});
 put(b,std::uintptr_t{0});check(operation(image,"tactics 60793818").find("validation failed")!=std::string::npos,"typed row guard");put(b,image+0x2863970);
 name(b+0x10,"bad\"key");check(operation(image,"tactics 60793818").find("validation failed")!=std::string::npos,"key escaping guard");name(b+0x10,"tactic_attack");
 put(c+0x1c,int{1025});check(operation(image,"tactics 60793818").find("malformed")!=std::string::npos,"bounded count");put(c+0x1c,int{2});
 check(operation(image,"tactics 60793818 extra").find("invalid")!=std::string::npos,"no trailing payload");
 *reinterpret_cast<unsigned char*>(image+0x705674)=0;check(operation(image,"tactics 60793818").find("witnesses mismatch")!=std::string::npos,"PE witness fail closed");
 VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"information read v1 fakehost: 8 checks passed\n";return 0;
 }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
