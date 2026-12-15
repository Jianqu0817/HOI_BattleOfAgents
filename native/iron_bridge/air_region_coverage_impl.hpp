constexpr char coverage_schema[] = "iron.native-air-region-coverage.v1";

bool coverage_context(std::uintptr_t image, const Country& owner, unsigned date) {
    std::uintptr_t clock{};
    int played{};
    unsigned actual{};
    unsigned char paused{};
    return date && read(image+0x33ddb10,clock) && typed(image,clock,0x29e58d8)
        && read(clock+0x6c1,paused) && paused==1 && read(owner.state+0x468,actual)
        && actual==date && read(owner.state+0x520,played) && played==owner.index;
}

std::string air_region_coverage_request(std::uintptr_t image, const char* payload) {
    const auto args = words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_air_region_coverage_v1\",\"ready\":true,\"read_only\":true}";
    Country owner;
    unsigned date{}, id{};
    if (args.size()!=4 || args[0]!="catalogue" || !country(image,args[1],owner)
        || !number(args[2],date) || !number(args[3],id) || !id || id>0x7fffffff
        || !coverage_context(image,owner,date))
        return error("coverage requires a current paused country, date and wing id");
    std::vector<Unit> wings;
    if (!units(image,owner,true,wings)) return error("own wing directory unavailable");
    const Unit* wing = nullptr;
    for (const auto& candidate : wings) {
        if ((candidate.handle >> 32)!=id) continue;
        if (wing) return error("ambiguous owned wing id");
        wing=&candidate;
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"schema\":\"" << coverage_schema << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"read_only\":true,\"wing_id\":" << id;
    if (!wing) {
        out << ",\"availability\":\"not_owned_or_missing\",\"regions\":[]}";
        return out.str();
    }
    std::uint64_t base_handle{};
    if (!read(wing->fleet+0x18,base_handle)) return error("own air base identity unavailable");
    out << ",\"wing_handle\":\"0x" << std::hex << wing->handle << "\",\"base_handle\":\"0x"
        << base_handle << std::dec << "\",\"current_region\":" << wing->region
        << ",\"mission_mask\":" << wing->value;
    using GetBase = std::uintptr_t(__fastcall*)(std::uintptr_t);
    using StockBlocker = int(__fastcall*)(std::uintptr_t);
    const auto base = reinterpret_cast<GetBase>(image+0x57e750)(wing->fleet);
    const auto blocker = reinterpret_cast<StockBlocker>(image+0xfe00c0)(wing->pointer);
    if (blocker<0 || blocker>4 || blocker==1) return error("unrecognized original wing assignment state");
    out << ",\"stock_wing_blocker\":" << blocker;
    unsigned kind{};
    std::uintptr_t ground_site{};
    if (blocker!=0) out << ",\"availability\":\"stock_blocked\",\"regions\":[]";
    else if (!typed(image,base,0x29d50a0) || !read(base+0x7c,kind) || kind!=0
             || !read(base+0x68,ground_site) || !ground_site)
        out << ",\"availability\":\"unsupported_base\",\"regions\":[]";
    else {
        // UI asks for the first in-range province with limit 1. The same calculator
        // with limit zero counts every listed province; a null result array isn't written.
        using CountProvinces = int(__fastcall*)(void*,std::uintptr_t,std::uintptr_t,int);
        const auto count = reinterpret_cast<CountProvinces>(image+0x1099180);
        std::vector<std::uintptr_t> regions;
        if (!array(owner.state+0x2e0,regions)) return error("strategic region catalogue unavailable");
        bool first = true;
        out << ",\"availability\":\"available\",\"regions\":[";
        for (std::size_t i=1;i<regions.size();++i) {
            const auto region=regions[i];
            if (!region) continue;
            unsigned region_id{};
            int total{}, capacity{};
            if (!typed(image,region,0x29ea078) || !read(region+0x58,region_id) || region_id!=i
                || !read(region+0x24,total) || !read(region+0x20,capacity)
                || total<0 || capacity<total) return error("invalid strategic region geometry");
            if (!total) continue;
            const int covered=count(nullptr,region,wing->pointer,0);
            if (covered<0 || covered>total) return error("original coverage count differs from region geometry");
            if (!covered) continue;
            if (!first) out << ',';
            first=false;
            out << "{\"region_id\":" << region_id << ",\"covered_provinces\":" << covered
                << ",\"total_provinces\":" << total << '}';
        }
        out << ']';
    }
    if (!coverage_context(image,owner,date)) return error("coverage controller or date changed");
    out << '}';
    return out.str();
}

bool air_region_coverage_pins(std::uintptr_t image) {
    using iron::sidecar::pin;
    return pin(image,0xffbcd0,"48895c24104889742418574883ec20488bf1488bfa488bcae8d343")
        && pin(image,0xfe00c0,"40534883ec30488bd9488b49384885c9")
        && pin(image,0x1099180,"48895c240848896c2410488974241848897c242041564883ec")
        && pin(image,0x1098e30,"48895c2420555657415641574883ec5041837860004c8bf149")
        && pin(image,0x10050e0,"48895c24104889742418574883ec20488bf1488bfa488bcae8")
        && pin(image,0x19cd570,"488bd7488bcbe855e762ff83f8027532488b4f38")
        && pin(image,0x1652c33,"488b134885d2741c488bcee88d909aff4863c8ff448d97418d");
}
