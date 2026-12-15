// Independent native operation for the task-force repair order, not the repair policy.
constexpr char repair_operation[]="native_navy_repair_order_v2";
constexpr char repair_scope[]="played_own_task_force_repair_order";
bool repair_order_pins(Address image){
 using iron::sidecar::pin;
 return engagement_pins(image)
     &&pin(image,0x13de480,"48894c2408534883ec30488bd9c6410800c7")
     &&pin(image,0x13e8660,"40534883ec20488bd94883c1288339007506")
     &&pin(image,0x13eeda0,"4883c128e9478386ffcccccccccccccc4053")
     &&pin(image,0x18a7890,"48895c240848896c24104889742420574883")
     &&pin(image,0xddde10,"40534883ec30488bd9e88221ffff4885c074")
     &&pin(image,0xdcffa0,"48895c2410574883ec300fb6da488bf9e83b")
     &&pin(image,0x13dd6a0,"48895c242048894c24085556574883ec3041")
     &&pin(image,0x13e7d60,"48896c24184889742420574883ec20488b79")
     &&pin(image,0xddcfd0,"40534883ec304533c948c744242000000000")
     &&pin(image,0xdd6640,"48895c241048896c24184889742420574883");
}
struct RepairOrder {
 Engagement policy;
 unsigned state{},target{},nearby_port{};
 bool repair_needed{};
};
bool order_fields(Address image,const Country& own,const Force& force,RepairOrder& out){
 Address target{};
 int owner{};
 if(!engagement_value(image,force,out.policy)||!read(force.pointer+0x1d8,owner)||owner!=own.index
    ||!read(force.pointer+0x4b8,out.state)||!read(force.pointer+0x4c0,target))return false;
 if(target&&(!typed(image,target,0x29ee358)||!read(target+0xa4,out.target)||!out.target))return false;
 using Needs=bool(__fastcall*)(void*);
 out.repair_needed=reinterpret_cast<Needs>(image+0xdd6640)(reinterpret_cast<void*>(force.pointer));
 // The ordinary nearest repair-port query receives false for the player's whole-force route.
 if(!out.policy.detached&&!out.state&&!out.target&&out.repair_needed&&force.path.empty()){
  using Nearby=void*(__fastcall*)(void*,unsigned char);
  const auto nearby=reinterpret_cast<Address>(reinterpret_cast<Nearby>(image+0xdcffa0)(reinterpret_cast<void*>(force.pointer),0));
  if(nearby&&(!typed(image,nearby,0x29ee358)||!read(nearby+0xa4,out.nearby_port)||!out.nearby_port))return false;
 }
 return true;
}
void repair_path(std::ostringstream& out,const std::vector<unsigned>& path){
 out<<'[';
 for(std::size_t i=0;i<path.size();++i){if(i)out<<',';out<<path[i];}
 out<<']';
}
std::string repair_order_list(Address image,const Country& own,Address clock,unsigned date,
                              const std::vector<Fleet>& inventory,std::string_view tag,
                              const char* operation,const char* scope){
 std::ostringstream out;
  out<<"{\"ok\":true,\"operation\":\""<<operation<<"\",\"country\":\""<<tag<<"\",\"date_raw\":"<<date
     <<",\"paused\":true,\"played\":true,\"scope\":\""<<scope<<"\",\"tasks\":[";
  bool first=true;
  for(const auto& fleet:inventory)for(const auto& force:fleet.forces){
   RepairOrder v;
   if(!order_fields(image,own,force,v))return error("own task force repair state not validated");
   if(!first)out<<',';
   first=false;
   out<<"{\"handle\":"<<engagement_handle(force.handle)<<",\"fleet_handle\":"<<engagement_handle(fleet.handle)
      <<",\"mission\":"<<force.mission<<",\"location\":"<<force.location<<",\"repair_mode\":"<<force.repair_mode
      <<",\"state_raw\":"<<v.state<<",\"repair_target\":"<<v.target<<",\"nearby_port\":"<<v.nearby_port
      <<",\"detached\":"<<(v.policy.detached?"true":"false")<<",\"manual_override\":"<<(v.policy.mode_override?"true":"false")
      <<",\"repair_needed\":"<<(v.repair_needed?"true":"false")<<",\"path\":";
   repair_path(out,force.path);out<<'}';
  }
  if(!engagement_clock(image,own,clock,date))return error("repair controller or date changed");
  out<<"]}";return out.str();
}
std::string repair_order_request(Address image,std::string_view wire){
 const auto a=words(wire);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_navy_repair_order_v2\",\"experimental\":false,\"live_validated\":true,\"navy_repair_order_set\":true,\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,\"repair_start\":true,\"repair_cancel\":true}";
 const bool list=a.size()==2&&a[0]=="list", build=a.size()==9&&a[0]=="build", post=a.size()==9&&a[0]=="normalPost";
 if(!list&&!build&&!post)return error("expected list TAG or build/normalPost TAG date start|cancel fleet task expected_repair_mode expected_destination");
 Country own;
 Address clock{};
 unsigned date{},wanted_date{},mode{},destination{};
 std::uint64_t fleet_id{},force_id{};
 if(!country(image,a[1],own)||own.index!=own.played||!read(image+0x33ddb10,clock)
    ||!read(own.state+0x468,date)||!date||!engagement_clock(image,own,clock,date))
  return error("requires current paused own fleet");
 const bool start=!list&&a[3]=="start";
 if(!list&&(!number(a[2],wanted_date)||wanted_date!=date||(!start&&a[3]!="cancel")
    ||!handle(a[4],fleet_id)||!handle(a[5],force_id)||!number(a[6],mode)
    ||!number(a[7],destination)||!destination||a[8]!="normal"))return error("invalid or stale repair order");
 std::vector<Fleet> inventory;
 if(!fleets(image,own,inventory))return error("own fleets are not available");
 if(list)return repair_order_list(image,own,clock,date,inventory,a[1],repair_operation,repair_scope);
 std::ostringstream out;
 const Force* selected=nullptr;
 for(const auto& fleet:inventory)if(fleet.handle==fleet_id)for(const auto& force:fleet.forces)if(force.handle==force_id){
  if(selected)return error("ambiguous task force");
  selected=&force;
 }
 RepairOrder before;
 if(!selected||!order_fields(image,own,*selected,before)||before.policy.detached||selected->repair_mode!=mode)
  return error("not the exact own independent task force and repair policy");
 if(start&&(!before.repair_needed||before.state||before.target
     ||!selected->path.empty()||before.nearby_port!=destination))
  return error("no eligible nearest port, no repair need, already repairing, or separate movement must be cancelled first");
 if(!start&&(before.state!=1||!before.policy.mode_override||before.target!=destination))
  return error("current whole-force manual repair order differs");
 using Queue=void*(__fastcall*)(void*);
 using Allocate=void*(__fastcall*)(std::size_t);
 using Start=void*(__fastcall*)(void*,void*,unsigned);
 using Cancel=void*(__fastcall*)(void*,void*,unsigned char);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(start?0x38:0x48);
 if(!cmd)return error("repair order allocation failed");
 const auto force=reinterpret_cast<void*>(selected->pointer);
 const auto built=start?reinterpret_cast<Start>(image+0x13de480)(cmd,force,0):
                        reinterpret_cast<Cancel>(image+0x13dd6a0)(cmd,force,0);
 const auto address=reinterpret_cast<Address>(built);
 const auto drop=reinterpret_cast<Drop>(image+(start?0xe220f0:0xf012e0));
 std::uint64_t reference{};
 Address data{};
 unsigned n{},parameter{};
 unsigned char automatic{};
 const bool exact=start?
    (read(address+0x28,reference)&&reference==force_id&&read(address+0x30,parameter)&&parameter==0):
    (read(address+0x28,data)&&read(address+0x34,n)&&n==1&&read(data,reference)&&reference==force_id
      &&read(address+0x40,automatic)&&!automatic);
 if(built!=cmd||!typed(image,address,start?0x2a2a2c8:0x2a2a208)||!exact||!engagement_clock(image,own,clock,date)){
  drop(cmd,1);
  return error("normal repair order identity changed");
 }
 const auto can=reinterpret_cast<Can>(image+(start?0x13eeda0:0x11effe0))(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);else drop(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<repair_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"command\":\""<<a[3]
    <<"\",\"handle\":"<<engagement_handle(force_id)<<",\"fleet_handle\":"<<engagement_handle(fleet_id)
    <<",\"port\":"<<destination<<",\"repair_mode_before\":"<<mode
    <<",\"expected_repair_mode_after\":"<<(start||!before.repair_needed?mode:0)
    <<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"repair_effect\":null}";
 return out.str();
}
