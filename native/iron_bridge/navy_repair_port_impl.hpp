// Explicit-port parameter of the existing stock CRepairTaskForce command.
constexpr char repair_port_operation[]="native_navy_repair_port_v2";
constexpr char repair_port_scope[]="played_own_task_force_explicit_repair_port";
bool repair_port_pins(Address image){
 using iron::sidecar::pin;
 return repair_order_pins(image)
     &&pin(image,0x1f4b5a0,"48894c2408555356574154415541564157")
     &&pin(image,0x13dbd60,"48895c241048896c2418488974242048894c")
     &&pin(image,0x13ee1f0,"40535641564883ec30803d11142a0200488b");
}
bool repair_port_path(std::string_view value,std::vector<unsigned>& out){
 if(value=="-")return true;
 while(!value.empty()){
  const auto end=value.find(',');
  unsigned province{};
  if(!number(value.substr(0,end),province)||!province||out.size()>=8192)return false;
  out.push_back(province);
  if(end==value.npos)return true;
  value.remove_prefix(end+1);
 }
 return false;
}
std::string repair_port_request(Address image,std::string_view wire){
 const auto a=words(wire);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_navy_repair_port_v2\",\"experimental\":false,\"live_validated\":true,\"navy_repair_explicit_port\":true,\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==10&&a[0]=="build",post=a.size()==10&&a[0]=="normalPost";
 if(!list&&!build&&!post)return error("expected list TAG or build/normalPost TAG date fleet task expected_policy target_port expected_location expected_mission expected_path");
 Country own;Address clock{};
 unsigned date{},wanted_date{},mode{},destination{},location{},mission{};
 std::uint64_t fleet_id{},force_id{};
 std::vector<unsigned> path;
 if(!country(image,a[1],own)||own.index!=own.played||!read(image+0x33ddb10,clock)
    ||!read(own.state+0x468,date)||!date||!engagement_clock(image,own,clock,date))
  return error("requires current paused own fleet");
 std::vector<Fleet> inventory;
 if(!fleets(image,own,inventory))return error("own fleets are not available");
 if(list)return repair_order_list(image,own,clock,date,inventory,a[1],repair_port_operation,repair_port_scope);
 if(!number(a[2],wanted_date)||wanted_date!=date||!handle(a[3],fleet_id)||!handle(a[4],force_id)
    ||!number(a[5],mode)||!number(a[6],destination)||!destination||!number(a[7],location)
    ||!location||!number(a[8],mission)||mission||!repair_port_path(a[9],path)||destination==location)
  return error("invalid, stale, unchanged port, or force mission not idle");
 std::vector<Address> provinces;
 if(!array(own.state+0x2b0,provinces)||destination>=provinces.size())
  return error("own fleet or port not available");
 Address target{};
 using Owner=void*(__fastcall*)(const void*);
 const auto resolve_owner=reinterpret_cast<Owner>(image+0xc07690);
 if(!port_from_province(image,provinces[destination],destination,target)
    ||resolve_owner(reinterpret_cast<void*>(provinces[destination]+0x188))!=reinterpret_cast<void*>(own.pointer))
  return error("chosen province is not a controlled naval repair port");
 const Force* selected=nullptr;
 for(const auto& fleet:inventory)if(fleet.handle==fleet_id)for(const auto& force:fleet.forces)if(force.handle==force_id){
  if(selected)return error("ambiguous task force");
  selected=&force;
 }
 RepairOrder before;
 if(!selected||!order_fields(image,own,*selected,before)||before.policy.detached||before.state||before.target
    ||!before.repair_needed||selected->repair_mode!=mode||selected->location!=location
    ||selected->mission!=mission||selected->path!=path)
  return error("not an eligible own damaged task force at its exact recorded route");
 using Queue=void*(__fastcall*)(void*);
 using Allocate=void*(__fastcall*)(std::size_t);
 using Start=void*(__fastcall*)(void*,void*,unsigned);
 using Move=void*(__fastcall*)(void*,const Address*,int,int,unsigned char);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto allocate=reinterpret_cast<Allocate>(image+0x25a01dc);
 const auto move=allocate(0x48);
 if(!move)return error("normal route gate unavailable");
 const auto nav=reinterpret_cast<Address>(reinterpret_cast<Move>(image+0x13dbd60)(move,&selected->pointer,1,static_cast<int>(destination),0));
 Address data{};
 unsigned count{},normal_target{};
 unsigned char append{};
 std::uint64_t ref{};
 const bool route_ok=reinterpret_cast<void*>(nav)==move&&typed(image,nav,0x2a2ab08)
    &&read(nav+0x28,data)&&read(nav+0x34,count)&&count==1&&read(data,ref)&&ref==force_id
    &&read(nav+0x40,append)&&!append&&read(nav+0x44,normal_target)&&normal_target==destination
    &&reinterpret_cast<Can>(image+0x13ee1f0)(move,nullptr);
 reinterpret_cast<Drop>(image+0xf012e0)(move,1);
 if(!route_ok)return error("stock movement cannot reach the selected repair port");
 const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=allocate(0x38);
 if(!cmd)return error("repair order allocation failed");
 const auto address=reinterpret_cast<Address>(reinterpret_cast<Start>(image+0x13de480)(cmd,reinterpret_cast<void*>(selected->pointer),destination));
 const auto drop=reinterpret_cast<Drop>(image+0xe220f0);
 unsigned parameter{};
 if(reinterpret_cast<void*>(address)!=cmd||!typed(image,address,0x2a2a2c8)||!read(address+0x28,ref)||ref!=force_id
    ||!read(address+0x30,parameter)||parameter!=destination||!engagement_clock(image,own,clock,date)){
  drop(cmd,1);return error("normal repair order identity changed");
 }
 const auto can=reinterpret_cast<Can>(image+0x13eeda0)(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);else drop(cmd,1);
 std::ostringstream out;
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<repair_port_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"handle\":"<<engagement_handle(force_id)
    <<",\"fleet_handle\":"<<engagement_handle(fleet_id)<<",\"port\":"<<destination
    <<",\"repair_mode_before\":"<<mode<<",\"location_before\":"<<location<<",\"mission\":"<<mission<<",\"path_before\":";
 repair_path(out,path);
 out<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"repair_effect\":null}";
 return out.str();
}
