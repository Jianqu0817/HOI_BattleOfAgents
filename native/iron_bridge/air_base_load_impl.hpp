struct AirportLoad {
    bool controlled{}, operational{};
    int capacity{}, assigned{};
    unsigned own_inbound{};
};

bool airport_wire_context(std::uintptr_t image, const Country& owner, unsigned date) {
    std::uintptr_t clock{};
    unsigned current{};
    int played{};
    unsigned char paused{};
    return date && read(owner.state+0x468,current) && date==current
        && read(owner.state+0x520,played) && played==owner.index
        && read(image+0x33ddb10,clock) && typed(image,clock,0x29e58d8)
        && read(clock+0x6c1,paused) && paused==1;
}

bool airport_load(std::uintptr_t image, const Country& owner, const Base& base,
                  const std::vector<Wing>& own_wings, AirportLoad& load) {
    using Holder = unsigned*(__fastcall*)(std::uintptr_t,unsigned*);
    using Resolve = std::uintptr_t(__fastcall*)(const unsigned*);
    using Permission = bool(__fastcall*)(std::uintptr_t,const unsigned*);
    using Count = int(__fastcall*)(std::uintptr_t);
    unsigned holder{};
    const auto tag = reinterpret_cast<Holder>(image+0xcb1270)(base.pointer,&holder);
    if (tag!=&holder) return false;
    load.controlled = reinterpret_cast<Resolve>(image+0xc07690)(&holder)==owner.pointer;
    if (!load.controlled) return true;

    const auto stock_access = reinterpret_cast<Permission>(image+0xcb4640);
    const auto stock_ready = reinterpret_cast<Permission>(image+0xcb7fe0);
    load.operational = stock_access(base.pointer,tag) && stock_ready(base.pointer,tag);
    if (!read(base.pointer+0x78,load.capacity) || load.capacity<0) return false;
    load.assigned = reinterpret_cast<Count>(image+0xcaac30)(base.pointer);
    if (load.assigned<0) return false;
    for (const Wing& wing:own_wings) {
        if (wing.destination==base.handle && wing.base!=base.handle) load.own_inbound+=wing.count;
    }
    return true;
}

void airport_json(std::ostream& out, const Base& base, const AirportLoad& load) {
    out << "{\"state_id\":" << base.region << ",\"base_handle\":\"0x" << std::hex << base.handle << std::dec
        << "\",\"operational\":" << (load.operational ? "true" : "false")
        << ",\"capacity_aircraft\":" << load.capacity << ",\"assigned_aircraft\":" << load.assigned
        << ",\"own_inbound_aircraft\":" << load.own_inbound << '}';
}

std::string airport_catalogue(std::uintptr_t image, const Country& owner, std::string_view tag, unsigned date,
                              const std::vector<Wing>& own_wings) {
    if (!airport_wire_context(image,owner,date)) return error("airport load requires current paused country and date");
    std::vector<Base> entries;
    if (!bases(image,owner,entries)) return error("ground airport catalogue unavailable");
    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"native_air_operations_v6\",\"country\":\"" << tag
        << "\",\"date_raw\":" << date << ",\"basis\":\"stock_airbase_capacity_panel\",\"bases\":[";
    bool first = true;
    for (const Base& base:entries) {
        AirportLoad load;
        if (!airport_load(image,owner,base,own_wings,load)) return error("invalid original airport load");
        if (!load.controlled) continue;
        if (!first) out << ',';
        first=false;
        airport_json(out,base,load);
    }
    if (!airport_wire_context(image,owner,date)) return error("airport controller or date changed");
    out << "]}";
    return out.str();
}

bool air_capacity_pins(std::uintptr_t image) {
    using iron::sidecar::pin;
    return pin(image,0xcaac30,"488974241848897c242041564883ec20488b714833ff4863")
        && pin(image,0xfe0a00,"488b512833c0486349344c8d04ca493bd0741c0f1f400066")
        && pin(image,0xcb1270,"40534883ec304883796800488bda7416e84bf7ffff8b8088")
        && pin(image,0xcb4640,"48895c24084889742410574883ec2033ff488bda488bf139")
        && pin(image,0xcb7fe0,"40534883ec20833a00488bd9750433c0eb08488bcae89607")
        && pin(image,0xcb360f,"418b5778837d88010f858103000048")
        && pin(image,0xcb0edb,"8b5978e84d9dffff448bc38bd0488bcfe810000000488b5c")
        && pin(image,0xfe1421,"488b50404881c290000000e80f32cdff84c00f8444010000488b4f3848");
}
