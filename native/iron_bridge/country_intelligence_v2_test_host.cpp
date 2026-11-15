#define IRON_COUNTRY_INTELLIGENCE_TEST_HOST
#include "country_intelligence_v2_sidecar.cpp"
#include <iostream>
#include <stdexcept>
namespace {
std::uintptr_t own{},foreign{},world{};
std::int64_t intel_value=35000;
int low=50,high=100,calls{};
unsigned char allowed=1;
bool drift{};
void check(bool value,const char* message){if(!value)throw std::runtime_error(message);}
template<class T>void put(std::uintptr_t address,T value){memcpy(reinterpret_cast<void*>(address),&value,sizeof(value));}
void* parse(void* output,const iron::country_intelligence::NativeString* text){int index=memcmp(text->text,"ITA",3)==0?1:memcmp(text->text,"ENG",3)==0?2:0;memcpy(output,&index,4);return output;}
int lookup_index(const void* tag){return *static_cast<const int*>(tag)*7;}
void* lookup(const void* tag){int index{};memcpy(&index,tag,4);return reinterpret_cast<void*>(index==1?own:index==2?foreign:0);}
std::int64_t* intel(std::int64_t* result,const void* observer,const void* target,int domain){check(*static_cast<const int*>(observer)==1&&*static_cast<const int*>(target)==2&&domain==1&&*(static_cast<const int*>(observer)+1)==7&&*(static_cast<const int*>(target)+1)==14,"normal expanded observer/target/domain arguments");++calls;*result=intel_value;return result;}
iron::country_intelligence::Range* estimate(iron::country_intelligence::Range* result,const void*,const void*,unsigned char ignore,unsigned char* disclosed){check(ignore==0,"intel bypass flag forbidden");++calls;result->low=low;result->high=high;*disclosed=allowed;if(drift)put(world+0x468,unsigned{124});return result;}
void bytes(std::uintptr_t address,std::string_view hex){auto digit=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<hex.size();i+=2)*reinterpret_cast<unsigned char*>(address+i/2)=static_cast<unsigned char>((digit(hex[i])<<4)|digit(hex[i+1]));}
}
void* CountryIntelligenceTestFunction(std::uintptr_t rva){switch(rva){case 0xc08790:return reinterpret_cast<void*>(&lookup_index);case 0x1168ae0:return reinterpret_cast<void*>(&parse);case 0xc07690:return reinterpret_cast<void*>(&lookup);case 0x14cb760:return reinterpret_cast<void*>(&intel);case 0x14ceea0:return reinterpret_cast<void*>(&estimate);default:throw std::runtime_error("unexpected engine entry");}}
int main(){try{
 using namespace iron::country_intelligence;
 A image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image allocation");
 bytes(image+0xc08790,"40534883ec3048833d124f7d0200488bd975088b");bytes(image+0x1168ae0,"40534883ec50488bd9488d4c2430e8dd6efbfe90");bytes(image+0xc07690,"48895c2410574883ec30803d707fa80200488bd9");
 bytes(image+0x14cb760,"48895c240848896c24104889742418574883ec40");bytes(image+0x14ceea0,"48895c241048896c241848897424205741564157");bytes(image+0x14cef14,"488d5424504533c0488bc8e86c9527ff803d7feb");
 bytes(image+0x14cb070,"895424105541544155488bec4883ec60488b4540");bytes(image+0x14cb276,"4c8b353324f101498d8e60040000e86745cbfe41");bytes(image+0x14cb38e,"498b7500488b0d1723f10148c1fe0fe8be61d2fe");bytes(image+0x1f1560,"8b8120070000c3cccccccccccccccccc48895c24");
 bytes(image+0x1f2c395,"41b9010000004c8d442448488d542450488d4c24");bytes(image+0x1f2c3bc,"488d855005000048894424204533c94d8d46e848");bytes(image+0x716c40,"488d8190020000c3cccccccccccccccc4883ec38");
 alignas(8)unsigned char state[0x600]{},own_country[0x20]{},foreign_country[0x20]{},clock[0x700]{};
 world=reinterpret_cast<A>(state);own=reinterpret_cast<A>(own_country);foreign=reinterpret_cast<A>(foreign_country);A cl=reinterpret_cast<A>(clock),countries[]={0,own,foreign};
 put(image+0x33dd6b0,world);put(image+0x33ddb10,cl);put(world+0x468,unsigned{123});put(world+0x520,int{1});put(world+0x310,reinterpret_cast<A>(countries));put(world+0x31c,int{3});put(own,image+0x2864730);put(foreign,image+0x2864730);put(own+8,int{1});put(foreign+8,int{2});put(cl,image+0x29e58d8);put(cl+0x6c1,static_cast<unsigned char>(1));
 auto result=operation(image,"read ITA ENG 123");check(result.find("35000")!=result.npos&&result.find("\"lower\":50")!=result.npos&&result.find("\"upper\":100")!=result.npos&&calls==2,"normal permitted estimate not truth");
 allowed=0;low=192837;high=192838;result=operation(image,"read ITA ENG 123");check(result.find("192837")==result.npos&&result.find("\"lower\":null")!=result.npos&&result.find("unknown_insufficient_intel")!=result.npos,"unpermitted internal true bounds cannot leak");
 allowed=1;low=high=0;check(operation(image,"read ITA ENG 123").find("\"lower\":0")!=std::string::npos,"permitted known zero retained");
 intel_value=-1;check(operation(image,"read ITA ENG 123").find("\"army_intel_raw\":null")!=std::string::npos,"unknown intel remains null");intel_value=35000;
 low=10;high=9;check(operation(image,"read ITA ENG 123").find("range invalid")!=std::string::npos,"invalid permitted bounds reject");low=50;high=100;
 int before=calls;check(operation(image,"read ITA ENG 124").find("paused game date")!=std::string::npos&&calls==before,"stale date before getters");
 put(world+0x520,int{2});before=calls;check(operation(image,"read ITA ENG 123").find("identity mismatch")!=std::string::npos&&calls==before,"foreign observer cannot use own perspective");put(world+0x520,int{1});
 put(cl+0x6c1,static_cast<unsigned char>(0));check(operation(image,"read ITA ENG 123").find("paused game date")!=std::string::npos,"pause gate");put(cl+0x6c1,static_cast<unsigned char>(1));
 before=calls;check(operation(image,"read ITA XXX 123").find("identity mismatch")!=std::string::npos&&calls==before,"unknown target before getters");
 drift=true;check(operation(image,"read ITA ENG 123").find("changed during")!=std::string::npos,"postread context gate");drift=false;put(world+0x468,unsigned{123});
 allowed=2;check(operation(image,"read ITA ENG 123").find("contract mismatch")!=std::string::npos,"eligibility must be boolean");allowed=1;
 check(operation(image,"status").find("read_only\":true")!=std::string::npos&&operation(image,"read ita ENG 123").find("expected")!=std::string::npos&&operation(image,"read ITA ENG 123 ignore").find("expected")!=std::string::npos,"strict protocol no bypass input");
 put(image+0x14cb760,static_cast<unsigned char>(0));before=calls;check(operation(image,"read ITA ENG 123").find("witnesses mismatch")!=std::string::npos&&calls==before,"PE gate before getters");
 VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"country intelligence v2 host: 13 checks passed\n";return 0;
 }catch(const std::exception& error){std::cerr<<error.what()<<'\n';return 1;}}
