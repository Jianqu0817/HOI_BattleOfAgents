#include "logistics_construction_v3_sidecar.cpp"
#include "construction_add_engine_pe.hpp"
#include "logistics_construction_railway_v2_pe.hpp"
#include "logistics_construction_port_cancel_pe.hpp"

#include <cassert>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <unordered_map>
#include <vector>

namespace {
using U = std::uintptr_t;
struct NativeString { char text[16]; std::uint64_t size, capacity; };

U game_state{}, idler{}, country_table{}, ita{}, ger{}, ita_manager{}, ger_manager{};
U database{}, database_entries{}, state_array{}, province_array{}, state2{}, state3{}, province2{};
U sentinel{}, civilian_factory{}, arms_factory{};
U queue_data{}, queue_token{};
std::unordered_map<std::uint64_t, U> resolved_lines;
std::vector<U> posted_commands;
bool can_execute_result = true;
bool post_accept = true;
bool mutate_during_can{};
int allocations{}, can_execute_calls{};
int get_queue_calls{}, post_calls{}, destroyed_commands{};


template<class T> void put(U address, T value) {
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
}

template<class T> T get(U address) {
    T value{};
    std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(value));
    return value;
}

U allocate(std::size_t size) {
    auto* value = std::calloc(1, size);
    assert(value);
    return reinterpret_cast<U>(value);
}

void* fake_parse_tag(void* destination, const NativeString* input) {
    assert(input && input->size == 3);
    int index{};
    if (std::memcmp(input->text, "ITA", 3) == 0) index = 8;
    else if (std::memcmp(input->text, "GER", 3) == 0) index = 7;
    else return nullptr;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}

void* fake_resolve_line(const std::uint64_t* handle) {
    assert(handle);
    const auto found = resolved_lines.find(*handle);
    return found == resolved_lines.end() ? nullptr : reinterpret_cast<void*>(found->second);
}

void* fake_context_province(void*) { return reinterpret_cast<void*>(province2); }
void* fake_context_state(void* context) {
    return reinterpret_cast<void*>(get<int>(reinterpret_cast<U>(context) + 0x6c) == 2 ? state2 : state3);
}
U new_building(int state, U building_template) {
    const U context = allocate(0x80);
    put(context + 0x6c, state);
    if(state==2)put(context+0x68,static_cast<unsigned char>(1));
    const U building = allocate(0x1f0);
    put(building, image + 0x2a065c8);
    put(building + 8, get<int>(building_template + 8));
    put(building + 0x1d8, context);
    put(building + 0x1e0, building_template);
    return building;
}

void* fake_allocate(std::size_t size) {
    assert(size == 0x50 || size == 0x38);
    ++allocations;
    return reinterpret_cast<void*>(allocate(size));
}

void fake_native_text(U address, std::string_view value) {
    assert(value.size() <= 15);
    std::memset(reinterpret_cast<void*>(address), 0, 32);
    std::memcpy(reinterpret_cast<void*>(address), value.data(), value.size());
    put(address + 16, static_cast<std::uint64_t>(value.size()));
    put(address + 24, std::uint64_t{15});
}

bool fake_can_execute(void* command, void*) {
    ++can_execute_calls;
    const U address = reinterpret_cast<U>(command);
    assert(get<U>(address) == image + 0x2a10b88);
    assert(get<int>(address + 0x28) == 8);
    assert(get<U>(address + 0x30) == image + 0x29ee730);
    assert(get<int>(address + 0x38) == 2);
    assert(get<int>(address + 0x40) == 0);
    assert(get<int>(address + 0x3c) == 20013);
    assert(get<int>(address + 0x48) == 1);
    assert(get<unsigned char>(address + 0x4c) == 1);
    if (mutate_during_can) {
        const U line = get<U>(queue_data + 3 * sizeof(U));
        put(line + 0x48, get<int>(line + 0x48) + 1);
        mutate_during_can = false;
    }
    return can_execute_result;
}

void* fake_destroy(void* command, unsigned int) {
    ++destroyed_commands;
    std::free(command);
    return nullptr;
}

void* fake_get_queue(void* object) {
    ++get_queue_calls;
    assert(reinterpret_cast<U>(object) == idler);
    return reinterpret_cast<void*>(&queue_token);
}

bool fake_post(void* queue, void* command, unsigned char flag) {
    ++post_calls;
    assert(queue == &queue_token && flag == 0);
    const U address = reinterpret_cast<U>(command);
    assert(get<U>(address) == image + 0x2a10b88);
    if (!post_accept) {
        fake_destroy(command, 1);  // Normal Post consumes the command on rejection too.
        return false;
    }

    const int count = get<int>(ita_manager + 0x7c);
    for (int i = 0; i < count; ++i) {
        const U current = get<U>(queue_data + static_cast<U>(i) * sizeof(U));
        if (get<U>(current) != image + 0x29f8268) continue;
        const U building = get<U>(current + 0x78);
        const U context = get<U>(building + 0x1d8);
        if (get<int>(context + 0x6c) == get<int>(address + 0x38) && get<int>(building + 8) == get<int>(address + 0x3c)) {
            put(current + 0x48, get<int>(current + 0x48) + get<int>(address + 0x48));
            posted_commands.push_back(address);
            return true;
        }
    }
    assert(count >= 0 && count < 16);
    const auto handle = std::uint64_t{0x9100000003b};
    const U line = allocate(0xb8);
    put(line, image + 0x29f8268);
    put(line + 8, handle);
    put(line + 0x20, ita_manager);
    put(line + 0x44, count);
    put(line + 0x48, get<int>(address + 0x48));
    put(line + 0x78, new_building(get<int>(address + 0x38), civilian_factory));
    put(queue_data + static_cast<U>(count) * sizeof(U), line);
    resolved_lines[handle] = line;
    put(ita_manager + 0x7c, count + 1);
    posted_commands.push_back(address);  // Accepted Post owns the command.
    return true;
}

template<class Function> void hook(U rva, Function function) {
    const U target = reinterpret_cast<U>(function);
    unsigned char bytes[]{0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
    std::memcpy(bytes + 2, &target, sizeof(target));
    std::memcpy(reinterpret_cast<void*>(image + rva), bytes, sizeof(bytes));
}

U new_line(U owner, std::uint64_t handle, U vtable, int priority, int amount = 0) {
    const U line = allocate(0xb8);
    put(line, vtable);
    put(line + 8, handle);
    put(line + 0x20, owner);
    put(line + 0x44, priority);
    if (vtable == image + 0x29f8268) put(line + 0x48, amount);
    resolved_lines[handle] = line;
    return line;
}

void setup() {
    image = reinterpret_cast<U>(VirtualAlloc(nullptr, 0x3700000, MEM_RESERVE | MEM_COMMIT,
                                             PAGE_EXECUTE_READWRITE));
    assert(image);
    hook(0x1168ae0, fake_parse_tag);
    install_construction_add_pe_fixture(image);
    hook(0x1203c40, fake_context_province);
    hook(0x1203d70, fake_context_state);
    hook(0x2284870, fake_resolve_line);
    hook(0x25a01dc, fake_allocate);
    hook(0x11ecdb0, fake_can_execute);
    hook(0xe22120, fake_destroy);
    hook(0xb8e400, fake_get_queue);
    hook(0x22c4250, fake_post);

    game_state = allocate(0x700);
    idler = allocate(0x700);
    country_table = allocate(12 * sizeof(U));
    ita = allocate(0x1100);
    ger = allocate(0x1100);
    ita_manager = allocate(0x300);
    ger_manager = allocate(0x300);
    state2 = allocate(0x300);
    state3 = allocate(0x300);
    put(state3 + 0x58, 3);
    database = allocate(0x100);
    database_entries = allocate(3 * sizeof(U));
    state_array = allocate(8 * 3);
    province_array = allocate(8 * 3);
    sentinel = allocate(0x300);
    civilian_factory = allocate(0x300);
    arms_factory = allocate(0x300);
    province2 = allocate(0x240);
    queue_data = allocate(16 * sizeof(U));

    put(image + 0x33dd6b0, game_state);
    put(image + 0x33ddb10, idler);
    put(game_state + 0x310, country_table);
    put(game_state + 0x31c, 12);
    put(country_table + 7 * sizeof(U), ger);
    put(country_table + 8 * sizeof(U), ita);
    put(game_state + 0x468, 60793789);
    put(game_state + 0x520, 8);
    put(idler, image + 0x29e58d8);
    put(idler + 0x6c1, static_cast<unsigned char>(1));

    put(ita, image + 0x2864730);
    put(ita + 8, 8);
    put(ita + 0xf68, ita_manager);
    put(ita + 0x460, state_array);
    put(ita + 0x468, 3);
    put(ita + 0x46c, 1);
    put(ita_manager + 0x2a8, ita);
    put(ita_manager + 0x70, queue_data);
    put(ita_manager + 0x78, 16);
    put(ita_manager + 0x7c, 3);
    put(queue_data, new_line(ita_manager, 0xdc60000003b, image + 0x29f8268, 0, 3));
    put(queue_data + sizeof(U), new_line(ita_manager, 0xde30000003b, image + 0x29f8c60, 1));
    put(queue_data + 2 * sizeof(U), new_line(ita_manager, 0xf1e0000003b, image + 0x2aa4860, 2));

    put(ger, image + 0x2864730);
    put(ger + 8, 7);
    put(ger + 0xf68, ger_manager);
    put(ger_manager + 0x2a8, ger);
    put(ger_manager + 0x78, 0);
    put(ger_manager + 0x7c, 0);

    put(state2, image + 0x29b4d58);
    put(state2 + 0x58, 2);
    put(state2 + 0xc8, 8);
    put(state2 + 0xcc, 8);
    put(state2 + 0x18, province_array);
    put(state2 + 0x20, 3);
    put(state2 + 0x24, 1);
    put(state_array, state2);
    put(province_array, province2);
    put(province2, image + 0x29ee358);
    put(province2 + 0xa4, 2);
    put(province2 + 0xc0, state2);

    put(image + 0x33dd268, database);
    put(database, image + 0x28618b8);
    put(database + 0x40, database_entries);
    put(database + 0x4c, 3);
    put(sentinel, image + 0x2861a70);
    put(sentinel + 8, 357);
    put(civilian_factory, image + 0x2861988);
    put(civilian_factory + 8, 20013);
    put(civilian_factory + 0x20, static_cast<unsigned char>(1));
    put(civilian_factory + 0x2bc, 0);
    fake_native_text(civilian_factory + 0x210, "民用工厂");
    fake_native_text(civilian_factory + 0x230, "民用工厂");
    put(arms_factory, image + 0x2861988);
    put(arms_factory + 8, 20002);
    put(arms_factory + 0x20, static_cast<unsigned char>(1));
    put(arms_factory + 0x2bc, 1); // Province-type fixture, not a claim about vanilla arms factories.
    fake_native_text(arms_factory + 0x210, "军用工厂");
    fake_native_text(arms_factory + 0x230, "军用工厂");
    put(database_entries, sentinel);
    put(database_entries + sizeof(U), civilian_factory);
    put(database_entries + 2 * sizeof(U), arms_factory);
    put(get<U>(queue_data) + 0x78, new_building(3, civilian_factory));
}

void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAILED: " << message << '\n';
        std::abort();
    }
}

std::string run(const char* request) {
    const char* result = railway_callback(image, request);
    require(result != nullptr, "sidecar callback returned data");
    return result;
}
}  // namespace


void* array_init(void* a){ return a; }
void* array_copy(void* a,int,const void* data,int count){
    U dest=allocate(static_cast<size_t>(count)*4);std::memcpy(reinterpret_cast<void*>(dest),data,static_cast<size_t>(count)*4);
    put(reinterpret_cast<U>(a),dest);put(reinterpret_cast<U>(a)+8,count);put(reinterpret_cast<U>(a)+12,count);return a;
}
int gate_calls{};
bool railway_gate(const int* country,void* array){
    ++gate_calls;
    require(*country==8,"normal gate country");require(get<int>(reinterpret_cast<U>(array)+12)==2,"normal gate full path");return gate_calls % 2 == 1 || can_execute_result;
}
void* destroy_rail(void* command,unsigned){++destroyed_commands;std::free(reinterpret_cast<void*>(get<U>(reinterpret_cast<U>(command)+0x30)));std::free(command);return nullptr;}
bool post_rail(void*,void* command,unsigned char){
    ++post_calls;U c=reinterpret_cast<U>(command);const int n=get<int>(ita_manager+0x7c);
    if(get<U>(c)==image+0x2a13998 || get<U>(c)==image+0x2a10c48){
        auto handle=get<std::uint64_t>(c+0x28);require(get<int>(c+0x30)==(get<U>(c)==image+0x2a13998?-1:1),"normal cancel delta or building amount");
        int index=-1;for(int i=0;i<n;++i)if(get<std::uint64_t>(get<U>(queue_data+static_cast<U>(i)*8)+8)==handle)index=i;
        require(index>=0,"cancel resolved handle");for(int i=index+1;i<n;++i){auto line=get<U>(queue_data+static_cast<U>(i)*8);put(queue_data+static_cast<U>(i-1)*8,line);put(line+0x44,i-1);}put(ita_manager+0x7c,n-1);resolved_lines.erase(handle);fake_destroy(command,1);return true;
    }
    for(int i=n-1;i>=0;--i){U old=get<U>(queue_data+static_cast<U>(i)*8);put(queue_data+static_cast<U>(i+1)*8,old);put(old+0x44,i+1);}
    U line=new_line(ita_manager,0x12340000003bULL,image+0x2aa4860,0);
    put(line+0x78,2);put(line+0x7c,get<int>(c+0x48));U ids=allocate(8);put(ids,2);put(ids+4,3);put(line+0x88,ids);put(line+0x90,2);put(line+0x94,2);
    put(queue_data,line);put(ita_manager+0x7c,n+1);destroy_rail(command,1);return true;
}
bool cancel_gate(const std::uint64_t* h){return resolved_lines.contains(*h);}
bool port_cancel_gate(void*,void*){return true;}
int main(){
    setup();
    require(std::string(formal_callback(image,"status")).find("\"ready\":true")!=std::string::npos,"formal composite metadata");
    // Remove placeholder railway row: the remaining building+refit queue is complete.
    put(ita_manager+0x7c,2);
    U pr3=allocate(0x240);U pt=allocate(4*8);
    put(game_state+0x2b0,pt);put(game_state+0x2bc,4);put(pt+2*8,province2);put(pt+3*8,pr3);
    put(province2+0x188,8);put(pr3,image+0x29ee358);put(pr3+0xa4,3);put(pr3+0x188,8);put(pr3+0xc0,state2);
    U manager=allocate(0x80),table=allocate(4*8),a=allocate(0x80),b=allocate(0x80),ea=allocate(8),eb=allocate(8);
    put(game_state+0x3e0,manager);put(manager,image+0x29ef450);put(manager+8,table);put(table+2*8,a);put(table+3*8,b);
    for(U v:{a,b}){put(v,image+0x29ef400);put(v+0x40,1);put(v+0x44,1);}
    put(a+0x38,ea);put(b+0x38,eb);put(ea,3);put(ea+4,2);put(eb,2);put(eb+4,2);
    install_logistics_railway_pe_fixture(image);
    hook(0x11ecb00,cancel_gate);hook(0xe220f0,fake_destroy);hook(0x11f6f0,array_init);hook(0x1f7640,array_copy);hook(0x157bd10,railway_gate);hook(0x11d3200,destroy_rail);hook(0x22c4250,post_rail);
    auto q=run("railway_quote ITA 2 3");require(q.find("\"level\":2")!=std::string::npos,"real typed existing edge");
    auto r=run("railway_build ITA 60793789 2 0 2 3 2 3");require(r.find("\"ok\":true")!=std::string::npos&&post_calls==0&&destroyed_commands==1,"real copied ctor and Can leaf build leaves queue unchanged");
    r=run("railway_post ITA 60793789 2 0 2 3 2 3");require(r.find("\"queue_accepted\":true")!=std::string::npos&&post_calls==1,"normal Post");
    require(get<int>(get<U>(queue_data)+0x44)==0&&get<int>(get<U>(queue_data+8)+0x44)==1&&get<int>(get<U>(queue_data+16)+0x44)==2,"normal mode0 prepends and shifts old priorities preserving relative order");
    r=run("railway_targets ITA");require(r.find("\"path\":[2,3]")!=std::string::npos&&r.find("\"to_level\":3")!=std::string::npos,"independent complete railway queue target readback");
    r=run("railway_post ITA 60793789 3 0 2 3 2 3");require(r.find("quote or owned identity changed")!=std::string::npos&&post_calls==1,"stale target aggregate rejected");
    put(pr3+0x188,7);r=run("railway_build ITA 60793789 3 3 2 3 2 3");require(r.find("quote or owned identity changed")!=std::string::npos,"foreign endpoint rejected");put(pr3+0x188,8);
    can_execute_result=false;r=run("railway_post ITA 60793789 3 3 2 3 2 3");require(r.find("edge already has")!=std::string::npos&&post_calls==1,"queued edge blocked before Can");
    can_execute_result=true;
    r=run("railway_post ITA 60793789 3 3 2 3 2 3");require(r.find("edge already has")!=std::string::npos&&post_calls==1,"queued edge duplicate rejected before normal ctor");
    r=run("railway_cancel_build ITA 60793789 3 12340000003b 2 3 2 3");require(r.find("\"ok\":true")!=std::string::npos&&post_calls==1,"real normal cancellation ctor and Can leaf, no post");
    r=run("railway_cancel_post ITA 60793789 3 12340000003b 2 4 2 3");require(r.find("\"ok\":false")!=std::string::npos&&post_calls==1,"stale cancel level rejected");
    r=run("railway_cancel_post ITA 60793789 3 12340000003b 2 3 2 3");require(r.find("\"queue_accepted\":true")!=std::string::npos&&post_calls==2,"normal cancellation post");
    r=run("railway_targets ITA");require(r.find("\"railways\":[]")!=std::string::npos,"independent cancellation readback");
    require(std::string(formal_callback(image,"list ITA 60793789")).find("\"mixed\":")!=std::string::npos,"formal complete mixed and railway facade list");
    put(arms_factory+0x2bc,0);put(get<U>(queue_data)+0x78,new_building(3,arms_factory));put(civilian_factory+0x2bc,1);U port_line=new_line(ita_manager,0x13570000003bULL,image+0x29f8268,2,1);put(port_line+0x78,new_building(2,civilian_factory));put(queue_data+16,port_line);put(ita_manager+0x7c,3);
    install_logistics_port_cancel_pe_fixture(image);hook(0x11f17c0,port_cancel_gate);
    auto port=std::string(formal_callback(image,"port_cancel_build ITA 60793789 3 13570000003b 2 20013"));require(port.find("\"ok\":true")!=std::string::npos&&post_calls==2,"formal port cancel real constructor build no post");
    port=std::string(formal_callback(image,"port_cancel_post ITA 60793789 3 13570000003b 2 20013"));require(port.find("\"queue_accepted\":true")!=std::string::npos&&post_calls==3&&get<int>(ita_manager+0x7c)==2,"formal normal port cancel and independent complete queue restoration");
    std::cout<<"logistics formal v3 engine host passed\n";
}


