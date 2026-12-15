constexpr char telemetry_schema[] = "iron.native-air-telemetry.v1";
constexpr unsigned telemetry_exercise_bit = 0x800;
constexpr std::size_t telemetry_max_targets = 16;

bool telemetry_context(std::uintptr_t image, const Country& owner, unsigned date) {
    std::uintptr_t clock{};
    int played{};
    unsigned actual_date{};
    unsigned char paused{};
    return date && read(image+0x33ddb10,clock) && typed(image,clock,0x29e58d8)
        && read(clock+0x6c1,paused) && paused==1 && read(owner.state+0x468,actual_date)
        && actual_date==date && read(owner.state+0x520,played) && played==owner.index;
}

bool telemetry_row(std::uintptr_t image, const Unit& wing, std::ostream& out) {
    const auto mission = wing.pointer + 0x90;
    std::uintptr_t parent{}, assigned_airspace{}, allocation{};
    std::uint64_t destination{}, pool_base{};
    unsigned executing{}, planes{};
    unsigned char active{}, period{};
    if (!read(mission+0x28,parent) || parent!=wing.pointer || !read(mission+0x30,assigned_airspace)
        || !read(mission+0x50,allocation) || !read(mission+0x14,executing)
        || !read(mission+0x18,period) || period>2 || !read(mission+0x20,active) || active>1
        || !read(wing.pointer+0x7c,planes) || !read(wing.pointer+0x48,destination)
        || !read(wing.fleet+0x18,pool_base)) return false;

    const char* availability = nullptr;
    std::int64_t efficiency{};
    int effective_planes{};
    if (wing.value & telemetry_exercise_bit) availability = "exercise";
    else if (destination) availability = "transferring";
    else if (!wing.value) availability = "no_mission";
    else if (!assigned_airspace || !wing.region) availability = "no_region";
    else if (!active) availability = "inactive";
    else if (!planes) availability = "no_aircraft";
    else {
        using GetBase = std::uintptr_t(__fastcall*)(std::uintptr_t);
        const auto base = reinterpret_cast<GetBase>(image+0x57e750)(wing.fleet);
        std::uintptr_t base_region{};
        std::uint64_t actual_base{};
        unsigned kind{};
        if (!typed(image,base,0x29d50a0) || !read(base+8,actual_base) || actual_base!=pool_base
            || !read(base+0x68,base_region) || !read(base+0x7c,kind) || kind!=0 || !base_region)
            availability = "unsupported_base";
        else {
            using Predicate = bool(__fastcall*)(std::uintptr_t);
            const auto is_unavailable = reinterpret_cast<Predicate>(image+0xb62280);
            const auto has_minimum_wing = reinterpret_cast<Predicate>(image+0x1004f00);
            if (!allocation || !wing.capability || is_unavailable(wing.pointer) || !has_minimum_wing(mission))
                availability = "stock_ineligible";
            else {
                using CalculateEfficiency = std::int64_t*(__fastcall*)(std::uintptr_t,std::int64_t*,unsigned char,unsigned char,void*);
                using CalculateCount = int(__fastcall*)(std::uintptr_t,std::uintptr_t,std::int64_t);
                // Same two calculations as the regional runner, without its two cache writes.
                const auto value = reinterpret_cast<CalculateEfficiency>(image+0xffcad0)(mission,&efficiency,0,0,nullptr);
                if (value!=&efficiency || efficiency<0 || efficiency>100000000) return false;
                effective_planes = reinterpret_cast<CalculateCount>(image+0xffc960)(mission,base,efficiency);
                if (effective_planes<0) return false;
                availability = "available";
            }
        }
    }
    const bool calculated = std::string_view(availability)=="available";
    out << ",\"wing_handle\":\"0x" << std::hex << wing.handle << "\",\"base_handle\":\"0x" << pool_base << std::dec
        << "\",\"availability\":\"" << availability << "\",\"assigned_mission_mask\":" << wing.value
        << ",\"region_id\":" << wing.region << ",\"aircraft_count\":" << planes
        << ",\"mission_active_flag\":" << (active ? "true" : "false") << ",\"period_raw\":" << static_cast<unsigned>(period)
        << ",\"engine_executing_mission_bit\":";
    if (calculated && executing && !(executing & (executing-1)) && (wing.value & executing)) out << executing;
    else out << "null";
    out << ",\"efficiency_raw\":";
    if (calculated) out << efficiency;
    else out << "null";
    out << ",\"effective_aircraft\":";
    if (calculated) out << effective_planes;
    else out << "null";
    return true;
}

std::string air_telemetry_request(std::uintptr_t image, const char* payload) {
    const auto args = words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_air_telemetry_v1\",\"ready\":true,\"read_only\":true}";
    if (args.size()<3 || args.size()>3+telemetry_max_targets || args[0]!="wings")
        return error("expected wings TAG date and up to 16 exact wing IDs");
    Country owner;
    unsigned date{};
    if (!country(image,args[1],owner) || !number(args[2],date) || !telemetry_context(image,owner,date))
        return error("telemetry requires current paused own country and date");
    std::vector<unsigned> targets;
    for (std::size_t i=3;i<args.size();++i) {
        unsigned id{};
        if (!number(args[i],id) || !id || id>0x7fffffff) return error("invalid telemetry wing id");
        for (auto duplicate:targets) if (duplicate==id) return error("duplicate telemetry wing id");
        targets.push_back(id);
    }
    std::vector<Unit> wings;
    if (!units(image,owner,true,wings)) return error("own air inventory unavailable");
    std::ostringstream out;
    out << "{\"ok\":true,\"schema\":\"" << telemetry_schema << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"read_only\":true,\"wings\":[";
    for (std::size_t i=0;i<targets.size();++i) {
        const auto id=targets[i];
        const Unit* selected=nullptr;
        for (const auto& wing:wings) {
            if ((wing.handle>>32)!=id) continue;
            if (selected) return error("ambiguous owned wing id");
            selected=&wing;
        }
        if (i) out << ',';
        out << "{\"wing_id\":" << id;
        if (!selected) out << ",\"availability\":\"not_owned_or_missing\"";
        else if (!telemetry_row(image,*selected,out)) return error("air telemetry source changed or is invalid");
        out << '}';
    }
    if (!telemetry_context(image,owner,date)) return error("air telemetry controller or date changed");
    out << "]}";
    return out.str();
}

bool air_telemetry_pins(std::uintptr_t image) {
    using iron::sidecar::pin;
    return pin(image,0xffcad0,"488bc4448848204488401848895010555356574154415541")
        && pin(image,0xffc960,"48895c2418564883ec208b427c498bd8488bf283f801")
        && pin(image,0xffe198,"4533c948c744242000000000440fb6c5488d542440488bcfe81be9ffff488bd3488bcf4c8b004c8987d8000000e896e7ffff85c08987e0000000")
        && pin(image,0x57e750,"4883c118833900750983790400750333c0c3e90961d0")
        && pin(image,0xb62280,"40534883ec3080797900756f8b4160394164")
        && pin(image,0x1004f00,"48895c2408574883ec204863511c488b05d3213e02488b49");
}
