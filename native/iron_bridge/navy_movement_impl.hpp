// One manually selected own task force, using the ordinary right-click/navigation queue.
constexpr char movement_operation[]="native_navy_movement_v3";
constexpr char movement_scope[]="played_own_task_force_movement";
bool navy_movement_pins(Address image){
 using iron::sidecar::pin;
 return engagement_pins(image)
     &&pin(image,0x13f62a0,"48895c242048894c24085556574883ec3041")
     &&pin(image,0x13dbd60,"48895c241048896c2418488974242048894c")
     &&pin(image,0x13ee1f0,"40535641564883ec30803d11142a0200488b")
     &&pin(image,0x189be00,"48895c240848896c2418565741564883ec40")
     &&pin(image,0x13fbc40,"48896c2418564883ec2033ed488bf1396934")
     &&pin(image,0x13fedb0,"48895c241048896c24184889742420574156")
     &&pin(image,0xc4f950,"48895c240848896c24104889742418574883")
     &&pin(image,0x13e6260,"48895c242055564154415641574883ec3080");
}
bool route_wire(std::string_view value,std::vector<unsigned>& out){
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
void route_json(std::ostringstream& out,const std::vector<unsigned>& path){
 out<<'[';
 for(std::size_t i=0;i<path.size();++i){if(i)out<<',';out<<path[i];}
 out<<']';
}

struct OwnMovement { Engagement native; unsigned order_target{}; };
bool movement_fields(Address image,const Country& own,const Force& f,OwnMovement& m){
 int actor{};
 return engagement_value(image,f,m.native)&&read(f.pointer+0x1d8,actor)&&actor==own.index
     &&read(f.pointer+0x378,m.order_target);
}
std::string movement_request(Address image,std::string_view wire){
 const auto a=words(wire);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_navy_movement_v3\",\"experimental\":false,\"live_validated\":true,\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,\"navy_task_force_movement\":true}";
 const bool list=a.size()==2&&a[0]=="list", build=a.size()==12&&a[0]=="build", post=a.size()==12&&a[0]=="normalPost";
 if(!list&&!build&&!post)return error("expected list TAG or build/normalPost TAG date move|stop fleet task expected_location expected_mission expected_order_target path target append");
 Country own; Address clock{};
 unsigned date{},wanted_date{},location{},mission{},prior_target{},target{},append{};
 std::uint64_t fleet_id{},force_id{};
 std::vector<unsigned> prior_path;
 if(!country(image,a[1],own)||own.index!=own.played||!read(image+0x33ddb10,clock)
    ||!read(own.state+0x468,date)||!date||!engagement_clock(image,own,clock,date))
  return error("requires current paused own fleet");
 const bool move=!list&&a[3]=="move";
 if(!list&&(!number(a[2],wanted_date)||wanted_date!=date||(!move&&a[3]!="stop")
    ||!handle(a[4],fleet_id)||!handle(a[5],force_id)||!number(a[6],location)||!number(a[7],mission)
    ||!number(a[8],prior_target)||!route_wire(a[9],prior_path)||!number(a[10],target)
    ||!number(a[11],append)||append>1||(move?(!target||(append?(prior_path.empty()||prior_path.back()==target):(target==location||(!prior_path.empty()&&prior_path.back()==target)))):(target||append||prior_path.empty()))))
  return error("invalid, stale, or no-op movement request");
 if(!list&&move&&append)for(auto province:prior_path)if(province==target)return error("destination already on the current route; use replace to shorten it");
 std::vector<Fleet> inventory;
 if(!fleets(image,own,inventory))return error("own fleets are not available");
 std::ostringstream out;
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<movement_operation<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"paused\":true,\"played\":true,\"scope\":\""<<movement_scope<<"\",\"tasks\":[";
  bool first=true;
  for(const auto& fleet:inventory)for(const auto& f:fleet.forces){
   OwnMovement m;
   if(!movement_fields(image,own,f,m))return error("own task force movement state not validated");
   if(!first)out<<',';
   first=false;
   out<<"{\"handle\":"<<engagement_handle(f.handle)<<",\"fleet_handle\":"<<engagement_handle(fleet.handle)
      <<",\"mission\":"<<f.mission<<",\"location\":"<<f.location<<",\"repair_state\":"<<m.native.repair_state
      <<",\"order_target_raw\":"<<m.order_target<<",\"detached\":"<<(m.native.detached?"true":"false")<<",\"path\":";
   route_json(out,f.path);out<<'}';
  }
  if(!engagement_clock(image,own,clock,date))return error("movement controller or date changed");
  out<<"]}";return out.str();
 }
 const Force* selected=nullptr;
 for(const auto& fleet:inventory)if(fleet.handle==fleet_id)for(const auto& f:fleet.forces)if(f.handle==force_id){
  if(selected)return error("ambiguous task force");
  selected=&f;
 }
 OwnMovement before;
 if(!selected||!movement_fields(image,own,*selected,before)||before.native.detached||before.native.repair_state
    ||selected->location!=location||selected->mission!=mission||selected->path!=prior_path||before.order_target!=prior_target)
  return error("own task force changed or is in a distinct repair/detachment state");
 if(move){
  std::vector<Address> provinces;
  unsigned id{};
  if(!array(own.state+0x2b0,provinces)||target>=provinces.size()||!typed(image,provinces[target],0x29ee358)
     ||!read(provinces[target]+0xa4,id)||id!=target)return error("destination is not a registered map province");
 }else{
  using MayCancel=bool(__fastcall*)(void*);
  if(!reinterpret_cast<MayCancel>(image+0xc4f950)(reinterpret_cast<void*>(selected->pointer)))
   return error("stock movement cancellation gate refused");
 }
 using Queue=void*(__fastcall*)(void*);
 using Allocate=void*(__fastcall*)(std::size_t);
 using Move=void*(__fastcall*)(void*,const Address*,int,int,unsigned char);
 using Stop=void*(__fastcall*)(void*,void*,unsigned char);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(0x48);
 if(!cmd)return error("movement command allocation failed");
 const auto built=move?
    reinterpret_cast<Move>(image+0x13dbd60)(cmd,&selected->pointer,1,static_cast<int>(target),static_cast<unsigned char>(append)):
    reinterpret_cast<Stop>(image+0x13f62a0)(cmd,reinterpret_cast<void*>(selected->pointer),0);
 const auto address=reinterpret_cast<Address>(built);
 const auto drop=reinterpret_cast<Drop>(image+0xf012e0);
 std::uint64_t actual_id{};
 Address data{};
 unsigned n{},destination{};
 unsigned char flag{};
 if(built!=cmd||!typed(image,address,move?0x2a2ab08:0x2a2d020)
    ||!read(address+0x28,data)||!read(address+0x34,n)||n!=1||!read(data,actual_id)||actual_id!=force_id
    ||!read(address+0x40,flag)||flag!=append||(move&&(!read(address+0x44,destination)||destination!=target))
    ||!engagement_clock(image,own,clock,date)){
  drop(cmd,1);return error("normal movement command identity or context changed");
 }
 const auto can=reinterpret_cast<Can>(image+(move?0x13ee1f0:0x13fedb0))(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);else drop(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<movement_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"command\":\""<<a[3]
    <<"\",\"handle\":"<<engagement_handle(force_id)<<",\"fleet_handle\":"<<engagement_handle(fleet_id)
    <<",\"target\":"<<target<<",\"append\":"<<append<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"movement_effect\":null}";
 return out.str();
}
