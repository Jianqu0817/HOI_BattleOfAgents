#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>
#include "command_research_focus.hpp"
#include "research_focus_witnesses.hpp"
namespace  {
    using U=std::uintptr_t;
    U b{},country{},gs{},idler{},status{},progress{},slot{},tech{},templ{},foc{},tree{},table{},slotarray{},techarray{};
    bool can=true,accept=true;
    int allocations{},deletes{},posts{};
    template<class T>void wr(U p,T v) {
        memcpy(reinterpret_cast<void*>(p),&v,sizeof(v));
    }
    U mem(size_t n) {
        return reinterpret_cast<U>(calloc(1,n));
    }
    void vtable(U p,U r) {
        wr(p,b+r);
    }
    void text(U p,const char* s) {
        size_t n=strlen(s);
        wr(p+16,n);
        wr(p+24,n>15?n:size_t(15));
        if(n>15)wr(p,s);
        else memcpy(reinterpret_cast<void*>(p),s,n);
    }
    void* parse(void* out,const void* s) {
        int n=memcmp(s,"GER",3)==0?1:2;
        memcpy(out,&n,4);
        return out;
    }
    void* countryof(const void*) {
        return reinterpret_cast<void*>(country);
    }
    void* db() {
        return reinterpret_cast<void*>(1);
    }
    void* techlookup(void*,const void* p) {
        const char* s=reinterpret_cast<const char*>(p);
        size_t cap{};
        memcpy(&cap,s+24,8);
        if(cap>15)memcpy(&s,p,8);
        return strcmp(s,"basic_machine_tools")==0?reinterpret_cast<void*>(templ):nullptr;
    }
    void* focuslookup(void*,const char* s) {
        return strcmp(s,"GER_test_focus")==0?reinterpret_cast<void*>(foc):nullptr;
    }
    void* alloc(size_t n) {
        ++allocations;
        return calloc(1,n);
    }
    void* destroy(void* p,unsigned) {
        ++deletes;
        free(p);
        return nullptr;
    }
    bool execute(void*) {
        return can;
    }
    void* queue(void*) {
        return reinterpret_cast<void*>(1);
    }
    bool post(void*,void* p,unsigned char) {
        ++posts;
        if(accept) {
            U v{};
            memcpy(&v,p,8);
            if(v==b+0x2a11548)wr(slot+0x18,tech);
            else wr(progress+0x10,foc);
        }
        free(p);
        return accept;
    }
    void hook(U r,void* f) {
        unsigned char code[]= {
            0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xe0
        };
        memcpy(code+2,&f,8);
        memcpy(reinterpret_cast<void*>(b+r),code,sizeof(code));
    }
    void setup() {
        b=reinterpret_cast<U>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));
        for(int i=0;i<2;++i) {
            const auto& w=iron::research_focus::witnesses[i];
            std::string s(w.hex);
            for(size_t j=0;j<s.size();j+=2)wr(b+w.rva+j/2,static_cast<unsigned char>(std::stoi(s.substr(j,2),nullptr,16)));
        }
        country=mem(0x1400);
        gs=mem(0x600);
        idler=mem(0x700);
        status=mem(0x200);
        progress=mem(0x100);
        slot=mem(0x48);
        tech=mem(0x200);
        templ=mem(0x600);
        foc=mem(0x600);
        tree=mem(16);
        table=mem(24);
        slotarray=mem(8);
        techarray=mem(8);
        wr(b+0x33dd6b0,gs);
        wr(b+0x33ddb08,idler);
        wr(gs+0x520,1);
        wr(gs+0x468,100);
        wr(gs+0x310,table);
        wr(gs+0x31c,3);
        wr(table+8,country);
        vtable(country,0x2864730);
        wr(country+8,1);
        wr(country+0xf60,status);
        wr(country+0x1380,progress);
        wr(country+0x1370,tree);
        vtable(idler,0x29e58d8);
        wr(idler+0x6c1,static_cast<unsigned char>(1));
        vtable(status,0x29f1860);
        vtable(progress,0x27b7ad8);
        wr(progress+8,country);
        wr(status+0xa0,slotarray);
        wr(status+0xa8,1);
        wr(status+0xac,1);
        wr(slotarray,slot);
        vtable(slot,0x29f1810);
        wr(slot+0x10,status);
        wr(slot+0x40,0);
        wr(status+0x88,techarray);
        wr(status+0x94,1);
        wr(techarray,tech);
        vtable(tech,0x29f17a0);
        wr(tech+0x160,templ);
        vtable(templ,0x29b9f10);
        text(templ+0x10,"basic_machine_tools");
        wr(templ+0x38,1);
        vtable(foc,0x27b7990);
        text(foc+0x18,"GER_test_focus");
        wr(foc+0x160,tree);
        hook(0x1168ae0,reinterpret_cast<void*>(parse));
        hook(0xc07690,reinterpret_cast<void*>(countryof));
        hook(0x33b3e0,reinterpret_cast<void*>(db));
        hook(0x247240,reinterpret_cast<void*>(db));
        hook(0xb1e990,reinterpret_cast<void*>(techlookup));
        hook(0x2eaaf0,reinterpret_cast<void*>(focuslookup));
        hook(0x25a01dc,reinterpret_cast<void*>(alloc));
        hook(0xe22190,reinterpret_cast<void*>(destroy));
        hook(0xe220f0,reinterpret_cast<void*>(destroy));
        hook(0x11f3360,reinterpret_cast<void*>(execute));
        hook(0x11f2940,reinterpret_cast<void*>(execute));
        hook(0xb8e400,reinterpret_cast<void*>(queue));
        hook(0x22c4250,reinterpret_cast<void*>(post));
    }
}
int main(int argc,char** argv) {
    setup();
    std::string mode=argc>1?argv[1]:"inspect";
    if(mode=="wrong_slot")wr(slot+0x40,9);
    if(mode=="busy")wr(slot+0x18,tech);
    if(mode=="unpaused")wr(idler+0x6c1,static_cast<unsigned char>(0));
    if(mode=="foreign_slot")wr(slot+0x10,country);
    if(mode=="wrong_technology_owner")wr(tech+0x160,foc);
    if(mode=="foreign_focus")wr(foc+0x160,country);
    if(mode=="engine_reject")can=false;
    if(mode=="queue_reject")accept=false;
    std::string cmd=mode=="inspect"?"inspect GER":mode=="build_focus"||mode=="post_focus"||mode=="foreign_focus"?"build_focus 100 GER - GER_test_focus":"build_research 100 GER 0 - basic_machine_tools";
    if(mode=="post"||mode=="queue_reject")cmd="post_research 100 GER 0 - basic_machine_tools";
    if(mode=="post_focus")cmd="post_focus 100 GER - GER_test_focus";
    if(mode=="stale_date")cmd="build_research 101 GER 0 - basic_machine_tools";
    if(mode=="foreign_country")cmd="build_research 100 ITA 0 - basic_machine_tools";
    if(mode=="unknown_target")cmd="build_research 100 GER 0 - unknown_tech";
    if(mode=="stale_focus")cmd="build_focus 100 GER expected_old GER_test_focus";
    auto r=iron::command_research_focus(b,cmd);
    std::cout<<"{\"result\":"<<r<<",\"allocations\":"<<allocations<<",\"deletes\":"<<deletes<<",\"posts\":"<<posts<<",\"readback\":"<<iron::command_research_focus(b,"inspect GER")<<"}"<<std::endl;
    return 0;
}
