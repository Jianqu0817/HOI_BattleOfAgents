constexpr char air_training_operation[] = "native_air_training_v1";
constexpr unsigned training_bit = 0x800;

struct TrainingWing {
    Unit unit;
    std::uint64_t base{}, destination{};
    std::int64_t experience{};
    unsigned aircraft{};
    bool until_trained{}, ground{};
};

bool training_context(std::uintptr_t image, const Country& owner, std::uintptr_t& clock, unsigned date) {
    unsigned current{};
    int played{};
    unsigned char paused{};
    return date && read(image + 0x33ddb10, clock) && typed(image, clock, 0x29e58d8)
        && read(clock+0x6c1, paused) && paused==1 && read(owner.state+0x468, current) && current==date
        && read(owner.state+0x520, played) && played==owner.index;
}

void describe_training(std::ostream& out, const TrainingWing& wing) {
    out << "{\"wing_handle\":\"0x" << std::hex << wing.unit.handle << "\",\"base_handle\":\"0x"
        << wing.base << std::dec << "\",\"current_mask\":" << wing.unit.value
        << ",\"capability_mask\":" << wing.unit.capability << ",\"region\":" << wing.unit.region
        << ",\"aircraft_count\":" << wing.aircraft << ",\"experience_raw\":" << wing.experience
        << ",\"until_trained\":" << wing.until_trained << ",\"stationary_ground\":" << (wing.ground && !wing.destination) << '}';
}

std::string air_training_request(std::uintptr_t image, const char* payload) {
    const auto args=words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_air_training_v1\",\"ready\":true,"
               "\"normal_command_queue\":true,\"pilot_exercises\":true,\"until_trained\":true,\"training_bit\":2048}";
    const bool list=args.size()==2&&args[0]=="list";
    const bool build=args.size()==8&&args[0]=="build";
    const bool post=args.size()==8&&args[0]=="normalPost";
    if (!list&&!build&&!post) return error("expected list TAG or build/normalPost TAG date wing base current_mask until_trained mode");

    Country owner;
    std::uintptr_t clock{},manager{};
    unsigned date{};
    std::int64_t cap{};
    if (!country(image,args[1],owner) || !read(owner.state+0x468,date) || !training_context(image,owner,clock,date)
        || !read(image+0x33e34d8,cap) || cap<=0 || !read(owner.state+0x690,manager)
        || !typed(image,manager,0x29d5218)) return error("requires the current paused country's air training state");
    std::vector<std::uintptr_t> bases;
    std::vector<Unit> wings;
    if (!array(manager+0x90,bases)||!units(image,owner,true,wings)) return error("air training inventory unavailable");
    std::vector<std::uint64_t> ground_bases;
    for (const auto base:bases) {
        if (!base) continue;
        std::uint64_t key{};
        unsigned kind{};
        if (!typed(image,base,0x29d50a0) || !read(base+8,key) || !read(base+0x7c,kind))
            return error("invalid ground air base directory");
        if (kind==0) ground_bases.push_back(key);
    }
    std::vector<TrainingWing> state;
    for (const Unit& wing:wings) {
        TrainingWing row;
        row.unit=wing;
        unsigned char auto_stop{};
        if (!read(wing.fleet+0x18,row.base) || !read(wing.pointer+0x48,row.destination)
            || !read(wing.pointer+0x7c,row.aircraft) || !read(wing.pointer+0x218,row.experience)
            || !read(wing.pointer+0x10c,auto_stop) || auto_stop>1 || row.experience<0) return error("invalid wing training state");
        for (auto base:ground_bases) if (base==row.base) row.ground=true;
        if (!row.ground) continue;
        row.until_trained=(wing.value&training_bit)&&auto_stop!=0;
        state.push_back(row);
    }
    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << air_training_operation
        << "\",\"country\":\"" << args[1] << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"experience_cap_raw\":" << cap << ",\"wings\":[";
        for(std::size_t i=0;i<state.size();++i) {
            if(i) out << ',';
            describe_training(out,state[i]);
        }
        if (!training_context(image,owner,clock,date)) return error("training controller or clock changed");
        out << "]}";
        return out.str();
    }
    auto handle_arg=[](std::string_view value,std::uint64_t& number_out) {
        if (!value.starts_with("0x")) return false;
        value.remove_prefix(2);
        const auto parsed=std::from_chars(value.data(),value.data()+value.size(),number_out,16);
        return parsed.ec==std::errc{} && parsed.ptr==value.data()+value.size() && number_out;
    };
    std::uint64_t wing_id{},base_id{};
    unsigned expected_date{},expected_mask{},expected_until{};
    const auto mode=args[7];
    const bool stop=mode=="stop", automatic=mode=="until_trained";
    if ((!stop&&!automatic&&mode!="continuous")||!number(args[2],expected_date)||expected_date!=date
        ||!handle_arg(args[3],wing_id)||!handle_arg(args[4],base_id)||!number(args[5],expected_mask)
        ||!number(args[6],expected_until)||expected_until>1) return error("invalid training selection");
    const TrainingWing* selected=nullptr;
    for(const auto& item:state) if(item.unit.handle==wing_id) {
        if(selected) return error("ambiguous training wing");
        selected=&item;
    }
    const bool was_training=(expected_mask&training_bit)!=0;
    if (!selected || selected->base!=base_id || selected->destination || !selected->aircraft
        || selected->unit.value!=expected_mask || selected->until_trained!=(expected_until!=0)
        || (stop ? !was_training : (!(selected->unit.capability&training_bit)
                                     || (was_training&&selected->until_trained==automatic)
                                     || (automatic&&selected->experience>=cap))))
        return error("choose an eligible stationary ground air wing in its exact current training state");

    using Queue=void* (__fastcall*)(void*);
    using Allocate=void* (__fastcall*)(std::size_t);
    using Construct=void* (__fastcall*)(void*,void*,int,unsigned char);
    using MarkAutomatic=void (__fastcall*)(void*);
    using Can=bool (__fastcall*)(void*,void*);
    using Post=bool (__fastcall*)(void*,void*,unsigned char);
    const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
    if (!queue) return error("normal air training queue unavailable");
    auto* const cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(0x48);
    if (!cmd) return error("air training allocation failed");
    const auto built=reinterpret_cast<Construct>(image+0x19ccb20)(
        cmd,reinterpret_cast<void*>(selected->unit.pointer),training_bit,!stop);
    if(automatic && built==cmd) reinterpret_cast<MarkAutomatic>(image+0x19d6450)(cmd);
    auto drop=reinterpret_cast<Destroy>(image+0xf012e0);
    const auto address=reinterpret_cast<std::uintptr_t>(built);
    std::uintptr_t data{};
    std::uint64_t built_wing{};
    unsigned count{},built_bit{};
    unsigned char enabled{},clear_all{},until{};
    if (built!=cmd||!typed(image,address,0x2a96be8)||!read(address+0x28,data)||!data
        ||!read(address+0x34,count)||count!=1||!read(data,built_wing)||built_wing!=wing_id
        ||!read(address+0x40,built_bit)||built_bit!=training_bit||!read(address+0x44,enabled)||enabled!=!stop
        ||!read(address+0x45,clear_all)||clear_all||!read(address+0x46,until)||until!=static_cast<unsigned char>(automatic)
        ||!training_context(image,owner,clock,date)) {
        drop(cmd,1);
        return error("stock air training fields or current controller changed");
    }
    const bool can=reinterpret_cast<Can>(image+0x19d4b30)(cmd,nullptr);
    const bool submitted=post&&can;
    const bool accepted=submitted&&reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);
    if(!submitted) drop(cmd,1);
    out << ",\"mode\":\"" << mode << "\",\"before\":";
    describe_training(out,*selected);
    out << ",\"training_bit\":" << training_bit << ",\"target_mask\":" << (stop ? expected_mask&~training_bit : training_bit)
        << ",\"constructed_verified\":true,\"can_execute\":" << can << ",\"posted\":" << submitted
        << ",\"queue_accepted\":" << accepted << ",\"training_effect\":null}";
    return out.str();
}

bool air_training_pins(std::uintptr_t image) {
    using iron::sidecar::pin;
    return pin(image,0x1655140,"4084ed7408488bcbe803133800488b0333d2")
        && pin(image,0x19d6450,"40534883ec30803db491cb0100488bd97461")
        && pin(image,0x19d64c3,"c64146014883c4305bc3")
        && pin(image,0x19d1fb0,"48895c24084889742410574883ec20488b5928")
        && typed(image,image+0x2a96be8+10*sizeof(std::uintptr_t),0x19d1fb0)
        && pin(image,0x19d22f0,"48895c241048896c24184889742420574883ec3080794500")
        && pin(image,0x1009b32,"81fe00080000753741807e01007424410fb61684d27419")
        && pin(image,0x1009b62,"88537c488d7b10c70700080000");
}
