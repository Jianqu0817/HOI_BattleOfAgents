// Included inside the native supply settings namespace for the shared owner/clock guard.
constexpr char operation_name[]="native_supply_transport_priority_v1";
constexpr char transport_scope[]="played_own_national_supply_truck_reinforcement";
bool transport_pins(A image){
 using iron::sidecar::pin;
 return pin(image,0x1e00d51,"488987a80500004885c0741544896008488d8880")
     &&pin(image,0x1e00dab,"c7400801000000488d8880000000488b01488d57")
     &&pin(image,0x1e00dfa,"7419c7400802000000488d8880000000488b0148")
     &&pin(image,0x1e06288,"448bc6488bcfe8edbe3cff904533c0488bd0488b")
     &&pin(image,0x11d2180,"488d0501028401c64108004533c9c7410cffffff")
     &&pin(image,0x11e8224,"e8a7ec52ff8b4e2c894810488b1dd2581f02488b")
     &&pin(image,0x188d90,"b001c3")
     &&pin(image,0x244930,"40534883ec20488d0563ab5502488bd9488901f6");
}
struct TransportState { unsigned priority{}; std::int64_t truck_buffer{}; };
bool transport_state(const Snapshot& s,TransportState& result){
 int played{};
 unsigned date{};
 unsigned char paused{};
 return read(s.context+0x10,result.priority)&&result.priority<=2&&read(s.context+0x180,result.truck_buffer)
    &&read(s.state+0x468,date)&&date==s.date&&read(s.state+0x520,played)&&played==s.country
    &&read(s.idler+0x6c1,paused)&&paused==1;
}
std::string operation_transport(A image,std::string_view request){
 const auto a=words(request);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_supply_transport_priority_v1\",\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,\"supply_transport_priority_set\":true,\"scope\":\"played_own_national_supply_truck_reinforcement\"}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==5&&a[0]=="build",post=a.size()==5&&a[0]=="normalPost";
 A world{};
 unsigned date{},expected{},target{};
 if((!list&&!build&&!post)||(list&&(!read(image+0x33dd6b0,world)||!read(world+0x468,date)))
     ||(!list&&(!number(a[2],date)||!number(a[3],expected)||!number(a[4],target)||expected>2
                ||target>2||expected==target))||!date)return error("expected list TAG or build/normalPost TAG date expected_priority target_priority");
 if(!supply_motorization_evidence::pins(image)||!transport_pins(image))return error("transport priority PE witnesses mismatch");
 Snapshot s;
 TransportState state;
 if(!own_context(image,a[1],date,s)||!transport_state(s,state))return error("requires current paused own supply transport settings");
 std::ostringstream out;
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<operation_name<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"played\":true,\"paused\":true,\"scope\":\""<<transport_scope
     <<"\",\"priority\":"<<state.priority<<",\"truck_buffer_raw\":"<<state.truck_buffer<<'}';
  return out.str();
 }
 if(state.priority!=expected)return error("supply transport priority changed");
 using Alloc=void*(__fastcall*)(std::size_t);
 using Queue=void*(__fastcall*)(void*);
 using Ctor=void*(__fastcall*)(void*,const void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=fn<Queue>(image,0xb8e400)(reinterpret_cast<void*>(s.idler));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=fn<Alloc>(image,0x25a01dc)(0x30);
 if(!cmd)return error("priority allocation failed");
 const auto built=fn<Ctor>(image,0x11d2180)(cmd,s.ref.data(),target);
 const auto address=reinterpret_cast<A>(built);
 int actor{};
 unsigned value{};
 TransportState guard;
 if(built!=cmd||!typed(image,address,0x2a12388)||!read(address+0x28,actor)||actor!=s.country
     ||!read(address+0x2c,value)||value!=target||!transport_state(s,guard)
     ||guard.priority!=state.priority||guard.truck_buffer!=state.truck_buffer){
  fn<Drop>(image,0x244930)(cmd,1);
  return error("priority command or baseline changed");
 }
 const bool can=fn<Can>(image,0x188d90)(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=fn<Post>(image,0x22c4250)(queue,cmd,0);
 else fn<Drop>(image,0x244930)(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<operation_name
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"before_priority\":"<<expected
    <<",\"target_priority\":"<<target<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"actual_setting_changed\":null}";
 return out.str();
}
