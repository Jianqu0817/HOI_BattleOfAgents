constexpr char air_reinforcement_operation[] = "native_air_reinforcement_v1";
constexpr unsigned wing_priority_count = 3, wing_preference_count = 4;
constexpr std::uintptr_t priority_table = 0x2a97428, preference_table = 0x2a97368;

struct ReinforcementWing {
    std::uintptr_t pointer{};
    std::uint64_t handle{}, base{};
    unsigned priority{}, preference{};
};

bool reinforcement_context(std::uintptr_t image, const Country& owner, std::uintptr_t& clock, unsigned date) {
    unsigned current{}, priorities{};
    int played{};
    unsigned char paused{};
    return date && read(image+0x33ddb10, clock) && typed(image, clock, 0x29e58d8)
        && read(clock+0x6c1, paused) && paused==1 && read(owner.state+0x468, current) && current==date
        && read(owner.state+0x520, played) && played==owner.index
        && read(image+0x33e1aac, priorities) && priorities==wing_priority_count;
}

bool reinforcement_handle(std::string_view text, std::uint64_t& handle) {
    if (!text.starts_with("0x")) return false;
    text.remove_prefix(2);
    const auto parsed = std::from_chars(text.data(), text.data()+text.size(), handle, 16);
    return parsed.ec==std::errc{} && parsed.ptr==text.data()+text.size() && handle;
}

void describe_reinforcement(std::ostream& out, const ReinforcementWing& wing) {
    out << "{\"wing_handle\":\"0x" << std::hex << wing.handle << "\",\"base_handle\":\"0x"
        << wing.base << std::dec << "\",\"priority\":" << wing.priority
        << ",\"preference\":" << wing.preference << '}';
}

std::string air_reinforcement_request(std::uintptr_t image, const char* payload) {
    const auto args = words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_air_reinforcement_v1\",\"ready\":true,"
               "\"normal_command_queue\":true,\"wing_priority\":true,\"wing_preference\":true}";
    const bool list = args.size()==2 && args[0]=="list";
    const bool build = args.size()==9 && args[0]=="build";
    const bool post = args.size()==9 && args[0]=="normalPost";
    if (!list && !build && !post)
        return error("expected list TAG or build/normalPost TAG date wing base current_priority current_preference setting target");

    Country owner;
    std::uintptr_t clock{};
    unsigned date{};
    std::vector<Unit> owned;
    if (!country(image,args[1],owner) || !read(owner.state+0x468,date)
        || !reinforcement_context(image,owner,clock,date) || !units(image,owner,true,owned))
        return error("requires the current paused country's air wing settings");

    std::vector<ReinforcementWing> wings;
    for (const Unit& unit:owned) {
        ReinforcementWing wing{unit.pointer,unit.handle};
        unsigned char preference{};
        if (!read(unit.fleet+0x18,wing.base) || (wing.base && static_cast<unsigned>(wing.base)!=65)
            || !read(unit.pointer+0x28,wing.priority) || wing.priority>=wing_priority_count
            || !read(unit.pointer+0x9cc,preference) || preference>=wing_preference_count)
            return error("invalid air wing reinforcement state");
        if (!wing.base) continue;
        wing.preference=preference;
        wings.push_back(wing);
    }

    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << air_reinforcement_operation
        << "\",\"country\":\"" << args[1] << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"wings\":[";
        for (std::size_t i=0; i<wings.size(); ++i) {
            if (i) out << ',';
            describe_reinforcement(out,wings[i]);
        }
        if (!reinforcement_context(image,owner,clock,date)) return error("reinforcement controller or clock changed");
        out << "]}";
        return out.str();
    }

    const auto setting = args[7];
    const bool priority = setting=="priority";
    unsigned expected_date{}, expected_priority{}, expected_preference{}, target{};
    std::uint64_t wing_id{}, base_id{};
    if ((!priority && setting!="preference") || !number(args[2],expected_date) || expected_date!=date
        || !reinforcement_handle(args[3],wing_id) || !reinforcement_handle(args[4],base_id)
        || !number(args[5],expected_priority) || !number(args[6],expected_preference)
        || !number(args[8],target) || target>=(priority ? wing_priority_count : wing_preference_count)
        || target==(priority ? expected_priority : expected_preference))
        return error("invalid, stale or unchanged wing reinforcement setting");

    const ReinforcementWing* selected{};
    for (const auto& wing:wings) if (wing.handle==wing_id) {
        if (selected) return error("ambiguous air wing");
        selected=&wing;
    }
    if (!selected || selected->base!=base_id || selected->priority!=expected_priority
        || selected->preference!=expected_preference) return error("not an owned wing at its exact current settings");

    using Queue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using ConstructPriority = void* (__fastcall*)(void*,void*,int);
    struct WingArray { std::uintptr_t* data; int capacity, size; std::uintptr_t allocator; };
    using InitWings = void* (__fastcall*)(WingArray*);
    using InsertWings = void (__fastcall*)(WingArray*,int,const std::uintptr_t*,int);
    using ConstructPreference = void* (__fastcall*)(void*,WingArray*,unsigned char);
    using Can = bool (__fastcall*)(void*,void*);
    using Post = bool (__fastcall*)(void*,void*,unsigned char);
    const auto queue = reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
    if (!queue) return error("normal air reinforcement queue unavailable");
    auto* const command = reinterpret_cast<Allocate>(image+0x25a01dc)(priority ? 0x38 : 0x48);
    if (!command) return error("air reinforcement allocation failed");
    void* built{};
    if (priority) {
        built = reinterpret_cast<ConstructPriority>(image+0x19cc6f0)(
            command,reinterpret_cast<void*>(selected->pointer),static_cast<int>(target));
    } else {
        // The original constructor consumes and frees the input selection array.
        WingArray selection{};
        reinterpret_cast<InitWings>(image+0x11f6f0)(&selection);
        reinterpret_cast<InsertWings>(image+0x18e580)(&selection,0,&selected->pointer,1);
        built = reinterpret_cast<ConstructPreference>(image+0x19cc460)(
            command,&selection,static_cast<unsigned char>(target));
    }
    const auto drop = reinterpret_cast<Destroy>(image+(priority ? 0xe220f0 : 0xf012e0));
    const auto address = reinterpret_cast<std::uintptr_t>(built);
    std::uint64_t built_wing{};
    unsigned built_priority{}, count{};
    unsigned char built_preference{};
    std::uintptr_t selections{};
    const bool fields_match = built==command && typed(image,address,priority ? priority_table : preference_table)
        && (priority ? read(address+0x28,built_wing) && read(address+0x30,built_priority) && built_priority==target
                     : read(address+0x28,selections) && selections && read(address+0x34,count) && count==1
                         && read(selections,built_wing) && read(address+0x40,built_preference) && built_preference==target)
        && built_wing==wing_id;
    if (!fields_match || !reinforcement_context(image,owner,clock,date)) {
        drop(command,1);
        return error("stock reinforcement fields or current controller changed");
    }

    const bool can = reinterpret_cast<Can>(image+(priority ? 0x19d4630 : 0x19d4560))(command,nullptr);
    const bool submitted = post && can;
    const bool accepted = submitted && reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);
    if (!submitted) drop(command,1);
    out << ",\"setting\":\"" << setting << "\",\"target\":" << target << ",\"before\":";
    describe_reinforcement(out,*selected);
    out << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"posted\":" << submitted
        << ",\"queue_accepted\":" << accepted << ",\"reinforcement_effect\":null}";
    return out.str();
}

bool air_reinforcement_pins(std::uintptr_t image) {
    using iron::sidecar::pin;
    constexpr auto can_slot = 9*sizeof(std::uintptr_t), execute_slot = 10*sizeof(std::uintptr_t);
    return pin(image,0x16547d1,"440fb6c5488d542428488bcee87e7c37")
        && pin(image,0x16552c6,"458bc7488bd6488bc8e81c7437009045")
        && pin(image,0x2040491,"410fb69ecc090000ffc3488b8e781c00")
        && pin(image,0x19cc6f0,"48895c241048894c2408574883ec2041")
        && pin(image,0x19cc460,"488954241048894c2408535556574154")
        && pin(image,0x19cc6ab,"488b55004885d2741644896d0c488b4d")
        && pin(image,0x11f6f0,"40534883ec208b159c43570333c04889")
        && pin(image,0x18e580,"48895c241856574154415541574883ec")
        && pin(image,0xfeb830,"8951288b0573623f02ffc885d27908c7")
        && typed(image,image+priority_table,0xe220f0)
        && typed(image,image+priority_table+can_slot,0x19d4630)
        && typed(image,image+priority_table+execute_slot,0x19d1930)
        && typed(image,image+preference_table,0xf012e0)
        && typed(image,image+preference_table+can_slot,0x19d4560)
        && typed(image,image+preference_table+execute_slot,0x19d18b0);
}
