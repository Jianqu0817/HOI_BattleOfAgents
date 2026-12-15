// Included inside the native supply settings namespace for shared country/clock binding.
constexpr char operation_name[]="native_country_equipment_priorities_v1";
constexpr char equipment_priority_scope[]="played_own_national_reinforcement_and_upgrade_equipment";
bool equipment_priority_pins(A image) {
 using iron::sidecar::pin;
 return pin(image,0x717400,"488b81780f0000c3")&&pin(image,0x717820,"488b81800f0000c3")
    &&pin(image,0x11d0ba0,"488d05b9ae5d01c64108004533c9c7410cffffffff4c")
    &&pin(image,0x11d0be0,"488d0579b15d01c64108004533c9c7410cffffffff4c")
    &&pin(image,0x11e5f30,"48895c2410574883ec20488d7928488bd9488bcfe847")
    &&pin(image,0x11e5fd0,"48895c2410574883ec20488d7928488bd9488bcfe8a7")
    &&pin(image,0x11f2710,"837928007e0983792c027703b001c332c0c3");
}
struct EquipmentPriority {
 unsigned reinforcement{},upgrades{};
};
bool equipment_priority_state(A image,const Snapshot& s,EquipmentPriority& p) {
 A active{},current_clock{},reinforcement{},upgrades{};
 unsigned date{};
 int actor{};
 unsigned char paused{};
 return read(image+0x33dd6b0,active)&&active==s.state&&read(image+0x33ddb10,current_clock)&&current_clock==s.idler
    &&read(s.state+0x468,date)&&date==s.date&&read(s.state+0x520,actor)&&actor==s.country
    &&read(s.idler+0x6c1,paused)&&paused==1
    &&read(s.owner+0xf78,reinforcement)&&reinforcement&&read(reinforcement+8,p.reinforcement)&&p.reinforcement<=2
    &&read(s.owner+0xf80,upgrades)&&upgrades&&read(upgrades+8,p.upgrades)&&p.upgrades<=2;
}
std::string operation_equipment(A image,std::string_view request) {
 const auto a=words(request);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_country_equipment_priorities_v1\",\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,\"equipment_priority_set\":true,\"equipment_reinforcement_priority_set\":true,\"equipment_upgrades_priority_set\":true,\"scope\":\"played_own_national_reinforcement_and_upgrade_equipment\"}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==6&&a[0]=="build",post=a.size()==6&&a[0]=="normalPost";
 unsigned date{},expected{},target{};
 A world{};
 if((!list&&!build&&!post)||(list&&(!read(image+0x33dd6b0,world)||!read(world+0x468,date)))
    ||(!list&&(!number(a[2],date)||(a[3]!="reinforcement"&&a[3]!="upgrades")
       ||!number(a[4],expected)||!number(a[5],target)||expected>2||target>2||target==expected))
    ||!date)return error("expected list TAG or build/normalPost TAG date reinforcement|upgrades expected_priority target_priority");
 if(!supply_motorization_evidence::pins(image)||!equipment_priority_pins(image))return error("equipment priority PE witnesses mismatch");
 Snapshot s;
 EquipmentPriority state;
 if(!own_actor(image,a[1],date,s)||!equipment_priority_state(image,s,state))return error("requires current paused own national equipment priorities");
 std::ostringstream out;
 if(list) {
  out<<"{\"ok\":true,\"operation\":\""<<operation_name<<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date
     <<",\"played\":true,\"paused\":true,\"scope\":\""<<equipment_priority_scope
     <<"\",\"reinforcement_priority\":"<<state.reinforcement<<",\"upgrades_priority\":"<<state.upgrades<<'}';
  return out.str();
 }
 const bool reinforcement=a[3]=="reinforcement";
 if(expected!=(reinforcement?state.reinforcement:state.upgrades))return error("national equipment priority changed");
 using Alloc=void*(__fastcall*)(std::size_t);
 using Queue=void*(__fastcall*)(void*);
 using Ctor=void*(__fastcall*)(void*,const void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=fn<Queue>(image,0xb8e400)(reinterpret_cast<void*>(s.idler));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=fn<Alloc>(image,0x25a01dc)(0x30);
 if(!cmd)return error("equipment priority allocation failed");
 const auto built=fn<Ctor>(image,reinforcement?0x11d0ba0:0x11d0be0)(cmd,s.ref.data(),target);
 const auto address=reinterpret_cast<A>(built);
 int actor{};
 unsigned value{};
 EquipmentPriority latest;
 if(built!=cmd||!typed(image,address,reinforcement?0x27aba60:0x27abd60)||!read(address+0x28,actor)
    ||actor!=s.country||!read(address+0x2c,value)||value!=target||!equipment_priority_state(image,s,latest)
    ||latest.reinforcement!=state.reinforcement||latest.upgrades!=state.upgrades){
  fn<Drop>(image,0x244930)(cmd,1);
  return error("equipment priority command or baseline changed");
 }
 const bool can=fn<Can>(image,0x11f2710)(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=fn<Post>(image,0x22c4250)(queue,cmd,0);
 else fn<Drop>(image,0x244930)(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<operation_name
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"setting\":\""<<a[3]
    <<"\",\"before_priority\":"<<expected<<",\"target_priority\":"<<target
    <<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"actual_setting_changed\":null}";
 return out.str();
}
