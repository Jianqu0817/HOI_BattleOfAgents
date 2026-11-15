#include "command_research_focus.hpp"
#include <windows.h>
#include <array>
#include <charconv>
#include <cstring>
#include <sstream>
#include <vector>
namespace iron {
    namespace {
        template<class T> bool rd(std::uintptr_t a,T& v) {
            SIZE_T n{};
            return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(a),&v,sizeof(v),&n)&&n==sizeof(v);
        }
        std::string err(const char* s) {
            return std::string("{\"ok\":false,\"posted\":false,\"error\":\"")+s+"\"}";
        }
        bool ident(std::string_view s) {
            if(s.empty()||s.size()>200)return false;
            for(char c:s)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='.'||c=='-'))return false;
            return true;
        }
        std::vector<std::string_view> words(std::string_view s) {
            std::vector<std::string_view> r;
            while(!s.empty()) {
                auto p=s.find_first_not_of(" \t\r\n");
                if(p==s.npos)break;
                s.remove_prefix(p);
                p=s.find_first_of(" \t\r\n");
                r.push_back(s.substr(0,p));
                if(p==s.npos)break;
                s.remove_prefix(p);
            }
            return r;
        }
        bool num(std::string_view s,int& n) {
            auto p=std::from_chars(s.data(),s.data()+s.size(),n);
            return p.ec==std::errc{}&&p.ptr==s.data()+s.size()&&n>=0;
        }
        struct NativeString {
            char buffer[16]{};
            std::uint64_t size{},cap{15};
        };
        NativeString ns(std::string_view s) {
            NativeString r;
            r.size=s.size();
            if(s.size()<16)memcpy(r.buffer,s.data(),s.size());
            else {
                auto p=s.data();
                memcpy(r.buffer,&p,8);
                r.cap=s.size();
            }
            return r;
        }
        bool str(std::uintptr_t a,std::string& s) {
            std::uint64_t n{},cap{};
            std::uintptr_t p=a;
            if(!rd(a+16,n)||!rd(a+24,cap)||n>200||cap<n)return false;
            if(cap>15&&!rd(a,p))return false;
            s.resize(static_cast<size_t>(n));
            SIZE_T got{};
            if(n&&(!ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),s.data(),static_cast<SIZE_T>(n),&got)||got!=n))return false;
            return s.empty()||ident(s);
        }
        bool vt(std::uintptr_t b,std::uintptr_t p,std::uintptr_t expected) {
            std::uintptr_t v{};
            return p&&rd(p,v)&&v==b+expected;
        }
        struct Context {
            std::array<unsigned char,16> tag{};
            int index{},date{};
            std::uintptr_t country{},idler{},status{},progress{},tree{};
        };
        // Resolve the caller tag through the engine, then require the played-country table match.
        bool context(std::uintptr_t b,std::string_view tag,Context& c) {
            if(tag.size()!=3)return false;
            for(auto x:tag)if(x<'A'||x>'Z')return false;
            auto s=ns(tag);
            reinterpret_cast<void*(*)(void*,const NativeString*)>(b+0x1168ae0)(c.tag.data(),&s);
            memcpy(&c.index,c.tag.data(),4);
            std::uintptr_t gs{},table{};
            int played{},count{},id{};
            unsigned char paused{};
            if(c.index<=0 ||
                !rd(b+0x33dd6b0,gs) ||
                !gs ||
                !rd(gs+0x520,played) ||
                played!=c.index ||
                !rd(gs+0x468,c.date) ||
                !rd(gs+0x310,table) ||
                !rd(gs+0x31c,count) ||
                c.index>=count ||
                !rd(table+c.index*8,c.country) ||
                !vt(b,c.country,0x2864730) ||
                !rd(c.country+8,id) ||
                id!=c.index ||
                reinterpret_cast<std::uintptr_t>(reinterpret_cast<void*(*)(const void*)>(b+0xc07690)(c.tag.data()))!=c.country ||
                !rd(b+0x33ddb08,c.idler) ||
                !vt(b,c.idler,0x29e58d8) ||
                !rd(c.idler+0x6c1,paused) ||
                paused!=1 ||
                !rd(c.country+0xf60,c.status) ||
                !vt(b,c.status,0x29f1860) ||
                !rd(c.country+0x1380,c.progress) ||
                !vt(b,c.progress,0x27b7ad8) ||
                !rd(c.progress+8,gs) ||
                gs!=c.country ||
                !rd(c.country+0x1370,c.tree))return false;
            return true;
        }
        struct Slot {
            std::uintptr_t pointer{},tech{},templ{};
            int id{};
            std::string name;
        };
        // The command executor indexes status+0xa0; slot+0x40 independently records that identity.
        bool slots(std::uintptr_t b,const Context& c,std::vector<Slot>& out) {
            std::uintptr_t data{},owner{};
            int count{},cap{};
            if(!rd(c.status+0xa0,data)||!rd(c.status+0xa8,cap)||!rd(c.status+0xac,count)||count<0||count>64||cap<count||(count&&!data))return false;
            for(int i=0;i<count;++i) {
                Slot s;
                if(!rd(data+i*8,s.pointer)||!vt(b,s.pointer,0x29f1810)||!rd(s.pointer+0x10,owner)||owner!=c.status||!rd(s.pointer+0x40,s.id)||s.id!=i||!rd(s.pointer+0x18,s.tech))return false;
                if(s.tech&&(!vt(b,s.tech,0x29f17a0)||!rd(s.tech+0x160,s.templ)||!vt(b,s.templ,0x29b9f10)||!str(s.templ+0x10,s.name)))return false;
                out.push_back(s);
            }
            return true;
        }
        bool current_focus(std::uintptr_t b,const Context& c,std::string& name) {
            std::uintptr_t p{};
            if(!rd(c.progress+0x10,p))return false;
            if(!p) {
                name="-";
                return true;
            }
            std::uintptr_t v{};
            return rd(p,v)&&(v==b+0x27b7990||v==b+0x27b7b28)&&str(p+0x18,name);
        }
        // Resolve the global template by ID, then prove its matching per-country technology object.
        std::uintptr_t technology(std::uintptr_t b,const Context& c,std::string_view id) {
            auto s=ns(id);
            auto db=reinterpret_cast<void*(*)()>(b+0x33b3e0)();
            if(!db)return 0;
            auto p=reinterpret_cast<std::uintptr_t>(reinterpret_cast<void*(*)(void*,const NativeString*)>(b+0xb1e990)(db,&s));
            std::string actual;
            int index{},count{};
            std::uintptr_t a{},owned{},templ{};
            if(!vt(b,p,0x29b9f10) ||
                !str(p+0x10,actual) ||
                actual!=id ||
                !rd(p+0x38,index) ||
                index<1 ||
                !rd(c.status+0x94,count) ||
                index>count ||
                !rd(c.status+0x88,a) ||
                !rd(a+(index-1)*8,owned) ||
                !vt(b,owned,0x29f17a0) ||
                !rd(owned+0x160,templ) ||
                templ!=p)return 0;
            return p;
        }
        std::uintptr_t focus(std::uintptr_t b,const Context& c,std::string_view id) {
            std::string key(id);
            auto db=reinterpret_cast<void*(*)()>(b+0x247240)();
            if(!db)return 0;
            auto p=reinterpret_cast<std::uintptr_t>(reinterpret_cast<void*(*)(void*,const char*)>(b+0x2eaaf0)(db,key.c_str()));
            std::uintptr_t v{},tree{};
            std::string actual;
            if(!p||!rd(p,v)||(v!=b+0x27b7990&&v!=b+0x27b7b28)||!str(p+0x18,actual)||actual!=id||!rd(p+0x160,tree)||(tree&&tree!=c.tree))return 0;
            return p;
        }
        void snapshot(std::ostringstream& o,const Context& c,const std::vector<Slot>& ss,const std::string& f) {
            o<<"\"date_raw\":"<<c.date<<",\"paused\":true,\"current_focus\":\""<<f<<"\",\"slots\":[";
            for(size_t i=0;i<ss.size();++i) {
                if(i)o<<',';
                o<<"{\"slot_id\":"<<ss[i].id<<",\"technology\":\""<<(ss[i].name.empty()?"-":ss[i].name)<<"\"}";
            }
            o<<']';
        }
    }
    std::string command_research_focus(std::uintptr_t b,std::string_view payload) {
        auto w=words(payload);
        if(w.empty())return err("expected inspect/build_research/post_research/build_focus/post_focus");
        bool replace=false;
#if defined(IRON_RESEARCH_REPLACE) && IRON_RESEARCH_REPLACE
        replace=w[0]=="build_research_replace"||w[0]=="post_research_replace";
#endif
        bool inspect=w[0]=="inspect",research=replace||w[0]=="build_research"||w[0]=="post_research",focuscmd=w[0]=="build_focus"||w[0]=="post_focus",post=w[0].starts_with("post_");
        if((!inspect&&!research&&!focuscmd)||w.size()!=(inspect?2u:research?6u:5u))return err("invalid research/focus payload");
        int date{},slot{};
        std::string_view tag=inspect?w[1]:w[2];
        if(!inspect&&(!num(w[1],date)||date<=0))return err("invalid expected date");
        Context c;
        if(!context(b,tag,c))return err("played country paused context unavailable");
        std::vector<Slot> ss;
        std::string old;
        if(!slots(b,c,ss)||!current_focus(b,c,old))return err("research/focus snapshot identity mismatch");
        if(inspect) {
            std::ostringstream o;
            o<<"{\"ok\":true,\"country\":\""<<tag<<"\",";
            snapshot(o,c,ss,old);
            o<<'}';
            return o.str();
        }
        if(c.date!=date)return err("expected date changed");
        std::string_view expected=research?w[4]:w[3],target=research?w[5]:w[4];
        if(!ident(target)||!ident(expected))return err("invalid target or expected ID");
        std::uintptr_t object{};
        if(research) {
            if(!num(w[3],slot)||slot>=static_cast<int>(ss.size()))return err("unknown native slot id");
            if(replace) {
                if(!ss[slot].tech||ss[slot].name!=expected||target==expected)return err("research replacement requires the exact unchanged occupied slot and a different target");
            } else if(expected!="-"||ss[slot].tech)return err("research requires unchanged empty slot");
            object=technology(b,c,target);
        }
        else {
            if(old!=expected)return err("current focus changed");
            object=focus(b,c,target);
        }
        if(!object)return err("target native identity or country ownership mismatch");
        using Alloc=void*(*)(size_t);
        void* cmd=reinterpret_cast<Alloc>(b+0x25a01dc)(research?0x40:0x38);
        if(!cmd)return err("native allocation failed");
        // Exact Win64 constructor ABI. Default flags 0,1,0 do not request unlock/instant research.
        if(research)reinterpret_cast<void*(*)(void*,const void*,void*,int,unsigned char,unsigned char,unsigned char)>(b+0x11d1980)(cmd,c.tag.data(),reinterpret_cast<void*>(object),slot,0,1,0);
        else reinterpret_cast<void*(*)(void*,const void*,void*)>(b+0x11d0dc0)(cmd,c.tag.data(),reinterpret_cast<void*>(object));
        auto a=reinterpret_cast<std::uintptr_t>(cmd);
        std::uintptr_t v{},target_read{};
        int tag_read{},slot_read{};
        unsigned char flags[3]{};
        bool valid=rd(a,v)&&v==b+(research?0x2a11548:0x2a128c8)&&rd(a+0x28,tag_read)&&tag_read==c.index&&rd(a+0x30,target_read)&&target_read==object;
        if(research)valid=valid&&rd(a+0x38,slot_read)&&slot_read==slot&&rd(a+0x3c,flags)&&flags[0]==0&&flags[1]==1&&flags[2]==0;
        auto destroy=[&]() {
            reinterpret_cast<void*(*)(void*,unsigned)>(b+(research?0xe22190:0xe220f0))(cmd,1);
        };
        if(!valid) {
            destroy();
            return err("native constructor field verification failed");
        }
        bool can=reinterpret_cast<bool(*)(void*)>(b+(research?0x11f3360:0x11f2940))(cmd);
        if(!can) {
            destroy();
            return err("engine CanExecute rejected target");
        }
        bool accepted=false;
        if(post) {
            auto queue=reinterpret_cast<void*(*)(void*)>(b+0xb8e400)(reinterpret_cast<void*>(c.idler));
            if(!queue) {
                destroy();
                return err("command queue unavailable");
            }
            // Post takes ownership even on rejection. Never read or destroy cmd after this call.
            accepted=reinterpret_cast<bool(*)(void*,void*,unsigned char)>(b+0x22c4250)(queue,cmd,0);
        }
        else destroy();
        std::ostringstream o;
        o<<"{\"ok\":"<<(!post||accepted?"true":"false")<<",\"kind\":\""<<(replace?"research.replace":research?"research.select":"focus.select")<<"\",\"constructed_verified\":true,\"can_execute\":true,\"posted\":"<<(post?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":false,\"target\":\""<<target<<"\",\"before\":{";
        snapshot(o,c,ss,old);
        o<<"}}";
        return o.str();
    }
}
