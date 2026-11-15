#define IRON_RECRUITMENT_TEST_HOST
#include "recruitment_v3_sidecar.cpp"
#include <iostream>
#include <map>
#include <stdexcept>
namespace {
using iron::recruitment::A;
A image{},country{},source{},status{},conv{},line{};
std::map<std::uint64_t,A> pool;
std::vector<A> templates,units,conveyors,lines;
int posts{},allocations{},destroys{};bool eligible=true, deploy_gate=false,wrong_ctor=false;
template<class T> void put(A p,T v){memcpy(reinterpret_cast<void*>(p),&v,sizeof(v));}
void check(bool x,const char*s){if(!x)throw std::runtime_error(s);}
void array_at(A p,const std::vector<A>&v){put(p,reinterpret_cast<A>(v.data()));put(p+8,static_cast<int>(v.size()));put(p+12,static_cast<int>(v.size()));}
void sync(){array_at(country+0x1b8,templates);array_at(country+0x290,units);array_at(status+0x48,conveyors);array_at(conv+0x78,lines);}
void* parse(void*out,const void*){put(reinterpret_cast<A>(out),int{1});return out;}
void* lookup(const void*){return reinterpret_cast<void*>(country);}
void* resolve(const std::uint64_t*h){return reinterpret_cast<void*>(pool[*h]);}
void* xp(void*){return reinterpret_cast<void*>(country+0x1800);}
std::int64_t* fixed(std::int64_t*out,const void*){*out=0;return out;}
void* allocate(std::size_t n){++allocations;return new unsigned char[n]{};}
void* destroy(void*p,unsigned f){check(f==1,"destructor flag");++destroys;delete[] reinterpret_cast<unsigned char*>(p);return p;}
void* ctor(void*p,void*t,int param,A vt){A a=reinterpret_cast<A>(p);std::uint64_t id{};memcpy(&id,reinterpret_cast<void*>(reinterpret_cast<A>(t)+8),8);put(a,image+vt);put(a+0x28,id+(wrong_ctor?1:0));if(vt==0x2abfd10||vt==0x2abff50)put(a+0x30,param);return p;}
void* create(void*p,void*t,int v){return ctor(p,t,v,0x2abfd10);}
void* remove_(void*p,void*t,int v){return ctor(p,t,v,0x2ac0610);}
void* deploy(void*p,void*t,int v){return ctor(p,t,v,0x2ac03d0);}
void* location(void*p,void*t,int v){return ctor(p,t,v,0x2abff50);}
bool can(void*,void*error){check(error==nullptr,"gate error text must be null");return eligible;}
bool line_gate(void*,void*error){check(error==nullptr,"line gate error text must be null");return deploy_gate;}
void* queue(void*){return reinterpret_cast<void*>(status);}
bool post(void*,void*p,unsigned char flag){check(!flag,"normal post flag");++posts;A vt{};memcpy(&vt,p,8);if(vt==image+0x2abfd10){conveyors.push_back(conv);lines.push_back(line);}else if(vt==image+0x2ac0610){conveyors.clear();lines.clear();}else if(vt==image+0x2abff50){int loc{};memcpy(&loc,reinterpret_cast<char*>(p)+0x30,4);put(conv+0x4c,loc);}sync();destroy(p,1);return true;}
}
void* RecruitmentTestFunction(A rva){switch(rva){
case 0x1168ae0:return reinterpret_cast<void*>(&parse);case 0xc07690:return reinterpret_cast<void*>(&lookup);case 0x2284870:return reinterpret_cast<void*>(&resolve);case 0x7171e0:return reinterpret_cast<void*>(&xp);case 0x2572db0:return reinterpret_cast<void*>(&fixed);case 0x25a01dc:return reinterpret_cast<void*>(&allocate);
case 0x1c2ebd0:return reinterpret_cast<void*>(&create);case 0x1c2ef50:return reinterpret_cast<void*>(&remove_);case 0x1c2edb0:return reinterpret_cast<void*>(&deploy);case 0x1c2f1f0:return reinterpret_cast<void*>(&location);case 0x1c2dd80:case 0x1c316e0:case 0x1c31950:return reinterpret_cast<void*>(&can);case 0xd47cb0:return reinterpret_cast<void*>(&line_gate);case 0xb8e400:return reinterpret_cast<void*>(&queue);case 0x22c4250:return reinterpret_cast<void*>(&post);default:throw std::runtime_error("unexpected engine function");}}
int main(){try{
 image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x3500000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image allocation");
memcpy(reinterpret_cast<void*>(image+0x1168ae0), "\x40\x53\x48\x83\xec\x50\x48\x8b\xd9\x48\x8d\x4c\x24\x30\xe8\xdd\x6e\xfb\xfe\x90", 20);
memcpy(reinterpret_cast<void*>(image+0xc07690), "\x48\x89\x5c\x24\x10\x57\x48\x83\xec\x30\x80\x3d\x70\x7f\xa8\x02\x00\x48\x8b\xd9", 20);
memcpy(reinterpret_cast<void*>(image+0x2284870), "\x48\x83\xec\x28\x8b\x01\x3d\x68\x12\x00\x00\x76\x24\x48\x8b\x05\x6c\xb3\x27\x01", 20);
memcpy(reinterpret_cast<void*>(image+0x7171e0), "\x48\x8b\x81\x88\x15\x00\x00\xc3\xcc\xcc\xcc\xcc\xcc\xcc\xcc\xcc\x48\x8b\x41\x30", 20);
memcpy(reinterpret_cast<void*>(image+0x2572db0), "\x40\x53\x48\x83\xec\x30\x4c\x8b\x02\x48\x8b\xd9\x49\x8b\xc0\x48\xc1\xf8\x0f\x48", 20);
memcpy(reinterpret_cast<void*>(image+0x25a01dc), "\x40\x53\x48\x83\xec\x20\x48\x8b\xd9\xeb\x0f\x48\x8b\xcb\xe8\x9d\xea\x04\x00\x85", 20);
memcpy(reinterpret_cast<void*>(image+0x1c2ebd0), "\x48\x89\x5c\x24\x10\x48\x89\x4c\x24\x08\x57\x48\x83\xec\x30\x41\x8b\xd8\x48\x8b", 20);
memcpy(reinterpret_cast<void*>(image+0x1c2ef50), "\x48\x89\x4c\x24\x08\x53\x48\x83\xec\x30\x48\x8b\xd9\xc6\x41\x08\x00\xc7\x41\x0c", 20);
memcpy(reinterpret_cast<void*>(image+0x1c2edb0), "\x48\x89\x4c\x24\x08\x53\x48\x83\xec\x30\x48\x8b\xd9\xc6\x41\x08\x00\xc7\x41\x0c", 20);
memcpy(reinterpret_cast<void*>(image+0x1c2f1f0), "\x48\x89\x5c\x24\x10\x48\x89\x4c\x24\x08\x57\x48\x83\xec\x30\x41\x8b\xf8\x48\x8b", 20);
memcpy(reinterpret_cast<void*>(image+0x1c2dd80), "\x48\x83\xc1\x28\xe9\x97\xd0\xb1\xfe\xcc\xcc\xcc\xcc\xcc\xcc\xcc\x48\x89\x6c\x24", 20);
memcpy(reinterpret_cast<void*>(image+0x1c316e0), "\x48\x83\xc1\x28\xe9\x17\xfe\xff\xff\xcc\xcc\xcc\xcc\xcc\xcc\xcc\x40\x53\x48\x83", 20);
memcpy(reinterpret_cast<void*>(image+0x1c31950), "\x48\x8b\xc4\x48\x89\x58\x10\x48\x89\x70\x18\x48\x89\x78\x20\x55\x41\x54\x41\x55", 20);
memcpy(reinterpret_cast<void*>(image+0xb8e400), "\x48\x8b\x89\x30\x05\x00\x00\x48\x8b\x01\x48\xff\xa0\x88\x00\x00\x00\xcc\xcc\xcc", 20);
memcpy(reinterpret_cast<void*>(image+0x22c4250), "\x48\x89\x5c\x24\x08\x55\x56\x57\x48\x8d\xac\x24\x70\xff\xff\xff\x48\x81\xec\x90", 20);
memcpy(reinterpret_cast<void*>(image+0xd47cb0), "\x48\x89\x5c\x24\x10\x57\x48\x83\xec\x40\x48\x8b\xfa\x48\x8b\xd9\x48\x8b\x49\x30", 20);
memcpy(reinterpret_cast<void*>(image+0xd477b0), "\x48\x89\x5c\x24\x10\x48\x89\x74\x24\x20\x55\x57\x41\x54\x41\x56\x41\x57\x48\x8d", 20);
memcpy(reinterpret_cast<void*>(image+0xd4a190), "\x40\x57\x48\x83\xec\x30\x83\x79\x4c\x00\x48\x8b\xf9\x7f\x08\x32\xc0\x48\x83\xc4", 20);
memcpy(reinterpret_cast<void*>(image+0xd48ad0), "\x48\x89\x5c\x24\x08\x55\x56\x57\x41\x54\x41\x55\x41\x56\x41\x57\x48\x8d\x6c\x24", 20);
memcpy(reinterpret_cast<void*>(image+0xd70c90), "\x48\x89\x5c\x24\x08\x48\x89\x74\x24\x18\x57\x48\x83\xec\x20\x41\x8b\xd8\x48\x8b", 20);
memcpy(reinterpret_cast<void*>(image+0xd74700), "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x30\x80\x3d\x00\xaf\x91\x02\x00\x48\x8b\xf9", 20);
memcpy(reinterpret_cast<void*>(image+0xd71a10), "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x30\x80\x3d\xf0\xdb\x91\x02\x00\x48\x8b\xf9", 20);
memcpy(reinterpret_cast<void*>(image+0xd4b400), "\x40\x53\x48\x83\xec\x20\x48\x8b\xd9\x89\x51\x4c\xe8\xaf\xe4\xff\xff\x48\x85\xc0", 20);
memcpy(reinterpret_cast<void*>(image+0xe220f0), "\x40\x53\x48\x83\xec\x20\x48\x8d\x05\xa3\xd3\x97\x01\x48\x8b\xd9\x48\x89\x01\xf6", 20);
memcpy(reinterpret_cast<void*>(image+0x244930), "\x40\x53\x48\x83\xec\x20\x48\x8d\x05\x63\xab\x55\x02\x48\x8b\xd9\x48\x89\x01\xf6", 20);
memcpy(reinterpret_cast<void*>(image+0x244930), "\x40\x53\x48\x83\xec\x20\x48\x8d\x05\x63\xab\x55\x02\x48\x8b\xd9\x48\x89\x01\xf6", 20);
memcpy(reinterpret_cast<void*>(image+0xe220f0), "\x40\x53\x48\x83\xec\x20\x48\x8d\x05\xa3\xd3\x97\x01\x48\x8b\xd9\x48\x89\x01\xf6", 20);
 for(A vt:{0x2abfd10,0x2ac0610,0x2ac03d0,0x2abff50})put(image+vt,reinterpret_cast<A>(&destroy));
 alignas(8) unsigned char st[0x600]{},c[0x1900]{},clock[0x700]{},t[0x260]{},ds[0x100]{},co[0xa0]{},li[0x40]{};
 country=reinterpret_cast<A>(c);source=reinterpret_cast<A>(t);status=reinterpret_cast<A>(ds);conv=reinterpret_cast<A>(co);line=reinterpret_cast<A>(li);A countries[]{0,country};
 put(image+0x33dd6b0,reinterpret_cast<A>(st));put(image+0x33ddb10,reinterpret_cast<A>(clock));put(reinterpret_cast<A>(st)+0x468,int{123});put(reinterpret_cast<A>(st)+0x520,int{1});put(reinterpret_cast<A>(st)+0x310,reinterpret_cast<A>(countries));put(reinterpret_cast<A>(st)+0x31c,int{2});put(country,image+0x2864730);put(country+8,int{1});put(country+0xf70,status);put(reinterpret_cast<A>(clock),image+0x29e58d8);put(reinterpret_cast<A>(clock)+0x6c1,static_cast<unsigned char>(1));
 put(source,image+0x29cc350);put(source+8,std::uint64_t{0x100000031});put(source+0x18,image+0x29cc300);put(source+0x18+0x1d4,int{1});put(source+0x20+24,std::uint64_t{15});pool[0x100000031]=source;templates={source};
 put(conv,image+0x29daa08);put(conv+8,std::uint64_t{0x20000003f});put(conv+0x20,source);put(conv+0x28+24,std::uint64_t{15});pool[0x20000003f]=conv;
 put(line,image+0x29da9b0);put(line+8,std::uint64_t{0x30000003f});put(line+0x38,conv);put(line+0x28,int{1});pool[0x30000003f]=line;sync();
 auto op=[&](std::string_view s){return iron::recruitment::operation(image,s);};
 check(op("status").find("experimental\":false")!=std::string::npos,"formal primitive metadata");
 check(op("list ITA 123").find("conveyors\":[]")!=std::string::npos,"empty registered queue");
 check(op("build_create ITA 123 0 0x100000031").find("can_execute\":true")!=std::string::npos&&posts==0,"create normal build only");
 wrong_ctor=true;check(op("post_create ITA 123 0 0x100000031").find("identity mismatch")!=std::string::npos&&posts==0,"constructor fullref mismatch");wrong_ctor=false;
 eligible=false;check(op("post_create ITA 123 0 0x100000031").find("posted\":false")!=std::string::npos&&posts==0,"normal can denial");eligible=true;
 check(op("post_create ITA 123 0 0x100000031").find("posted\":true")!=std::string::npos&&posts==1,"normal create queued");
 check(op("list ITA 123").find("0x30000003f")!=std::string::npos,"independent line identity");
 check(op("post_deploy ITA 123 1 0x20000003f").find("normal line deployment gate rejected")!=std::string::npos&&posts==1,"cannot force untrained deployment");
 check(op("build_location ITA 123 1 0x20000003f 2").find("can_execute\":true")!=std::string::npos&&posts==1,"normal legal location build");
 check(op("post_location ITA 123 1 0x20000003f 2").find("posted\":true")!=std::string::npos&&posts==2,"location post");
 check(op("post_remove ITA 123 1 0x20000003f").find("posted\":true")!=std::string::npos&&posts==3,"normal remove cleanup");
 check(op("list ITA 123").find("conveyors\":[]")!=std::string::npos,"cleanup independent inventory");
 check(op("build_create ITA 123 1 0x100000031").find("count changed")!=std::string::npos,"stale inventory guard");
 check(op("build_create ITA 123 0 0x200000031").find("absent from own")!=std::string::npos,"foreign handle guard");
 check(op("list ITA 124").find("identity mismatch")!=std::string::npos,"date guard");
 check(op("post_location ITA 123 0 0x20000003f 0").find("invalid exact")!=std::string::npos,"zero location rejected");
 check(allocations==destroys,"normal command ownership balanced");VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"recruitment v3 fake engine: 17 checks passed\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
