// One manually selected own task force, using the ordinary right-click/navigation queue.
constexpr char movement_operation[]="native_navy_movement_v3";
constexpr char movement_scope[]="played_own_task_force_movement";
bool preserve_movement_route_and_mission{};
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
     &&pin(image,0x13e6260,"48895c242055564154415641574883ec3080")
     &&(!preserve_movement_route_and_mission ||
         (pin(image,0xeef530,"4883ec38803dd6007a020048897c2430488b")
          &&pin(image,0x13e6379,"e8b291b0ff498b7728440fb6f049634f344c")
          &&pin(image,0x13e64a7,"83bb740300000875154584f67510488bcbe803449eff488bc8e84b439dff")
          &&pin(image,0x13dcce0,"48895c241848896c242048894c2408565741564883ec")
          &&pin(image,0x13ee9d0,"48895c2418564883ec3083794000488bda488bf1")
          &&pin(image,0x13e6f70,"48894c2408555356574154415541564157488dac")
          &&pin(image,0xde0768,"4c8b86f0010000c6442420024533c9458b80a4000000488bd7488d4c2440e855c55f00")
          &&pin(image,0x13e717b,"807f45000f8536010000498bcce8e3bf86ff83780c00")
          &&pin(image,0x13e729b,"e8d0be86ff4863500c488b008b5490fc488d4f08ffd3")
          &&pin(image,0x13eff80,"48895c2418488954241048894c240855565741544155")
          &&pin(image,0x103cced,"488d050c030c02488945b74c8b4b08498b89f0010000c6442420024c8d45a7488bd6e86c323b00")
          &&pin(image,0x103ce07,"448965b3488b4db7488b01ff5010")
          &&pin(image,0xdcd840,"e97b34e8ff")
          &&pin(image,0xc4f4c0,"4883ec4844894c2420450fb6c84c8d442430c644243000e894e2ffff")
          &&pin(image,0xc4d9d2,"80bc2488000000007442")
          &&pin(image,0xc4da62,"418b960c020000498dae0c020000418b860802000003d1")));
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
bool movement_province(Address image, const std::vector<Address>& provinces, unsigned id) {
 unsigned actual{};
 return id && id<provinces.size() && typed(image,provinces[id],0x29ee358)
     && read(provinces[id]+0xa4,actual) && actual==id;
}

bool preview_route_extension(Address image, const std::vector<Address>& provinces, const Force& force,
                             unsigned target, std::vector<unsigned>& preview) {
 const unsigned from=force.path.back();
 if (!movement_province(image,provinces,from)) return false;

 using MayNavigate=bool(__fastcall*)(Address,Address,unsigned char,Address);
 if (!reinterpret_cast<MayNavigate>(image+0xdcd840)(force.pointer,provinces[target],0,0)) return false;

 // The stock path estimate uses this ordinary CPdxArray and frees it through its allocator.
 struct NativeProvinces { Address data{}; int capacity{},count{}; Address allocator{}; };
 NativeProvinces route;
 route.allocator=image+0x30fd000;
 using Path=void(__fastcall*)(Address,Address,NativeProvinces*,Address,unsigned char);
 reinterpret_cast<Path>(image+0x13eff80)(provinces[from],provinces[target],&route,force.pointer,2);
 std::vector<Address> nodes;
 const bool copied=route.count>1 && route.count<=8192
     && array(reinterpret_cast<Address>(&route),nodes);
 if (route.data) {
  using Free=void(__fastcall*)(Address,Address);
  const Address vtable=*reinterpret_cast<const Address*>(route.allocator);
  route.count=0;
  reinterpret_cast<Free>(*reinterpret_cast<const Address*>(vtable+0x10))(route.allocator,route.data);
 }
 if (!copied || nodes.front()!=provinces[from] || nodes.back()!=provinces[target]
     || force.path.size()+nodes.size()-1>8192) return false;
 preview=force.path;
 // Execute omits the first province; it is already the last province of the old route.
 for (std::size_t i=1;i<nodes.size();++i) {
  unsigned id{};
  if (!typed(image,nodes[i],0x29ee358) || !read(nodes[i]+0xa4,id)
      || !id || id>=provinces.size() || provinces[id]!=nodes[i]) return false;
  preview.push_back(id);
 }
 return true;
}

std::string movement_request(Address image,std::string_view wire){
 const auto a=words(wire);
 if (a.size()==1 && a[0]=="status") {
  const std::string features = preserve_movement_route_and_mission ? ",\"append_waypoint\":true" : "";
  return "{\"ok\":true,\"operation\":\"native_navy_movement_v3\",\"experimental\":false,\"live_validated\":true,\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,\"navy_task_force_movement\":true" + features + "}";
 }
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
 const bool tail_append=move && append && preserve_movement_route_and_mission;
 std::vector<unsigned> preview;
 if(move){
  std::vector<Address> provinces;
  if(!array(own.state+0x2b0,provinces)||!movement_province(image,provinces,target))
   return error("destination is not a registered map province");
  if (preserve_movement_route_and_mission) {
   using HasNavalBase = bool(__fastcall*)(void*);
   const auto has_naval_base = reinterpret_cast<HasNavalBase>(image+0xeef530);
   // Stock Execute clears the parked mission (8) when the target is not a port.
   if (selected->mission==8 && !has_naval_base(reinterpret_cast<void*>(provinces[target])))
    return error("stock movement would clear the parked mission; explicitly change the mission first");
   if (tail_append && (before.order_target || !preview_route_extension(image,provinces,*selected,target,preview)))
    return error("stock navigation could not extend the exact current route without changing the mission");
  }
 }else{
  using MayCancel=bool(__fastcall*)(void*);
  if(!reinterpret_cast<MayCancel>(image+0xc4f950)(reinterpret_cast<void*>(selected->pointer)))
   return error("stock movement cancellation gate refused");
 }
 using Queue=void*(__fastcall*)(void*);
 using Allocate=void*(__fastcall*)(std::size_t);
 using Move=void*(__fastcall*)(void*,const Address*,int,int,unsigned char);
 using TailMove=void*(__fastcall*)(void*,Address,int,unsigned char,unsigned char);
 using Stop=void*(__fastcall*)(void*,void*,unsigned char);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(0x48);
 if(!cmd)return error("movement command allocation failed");
 void* built{};
 if (tail_append) {
  // The outer CNavalMissionMoveCommand always constructs a replacement in this version.
  // The original CNavalMoveCommand supports selecting its append behavior directly.
  built=reinterpret_cast<TailMove>(image+0x13dcce0)(cmd,selected->pointer,static_cast<int>(target),0,2);
 } else if (move) {
  built=reinterpret_cast<Move>(image+0x13dbd60)(cmd,&selected->pointer,1,static_cast<int>(target),static_cast<unsigned char>(append));
 } else {
  built=reinterpret_cast<Stop>(image+0x13f62a0)(cmd,reinterpret_cast<void*>(selected->pointer),0);
 }
 const auto address=reinterpret_cast<Address>(built);
 const auto drop=reinterpret_cast<Drop>(image+0xf012e0);
 std::uint64_t actual_id{};
 Address data{};
 unsigned n{},destination{};
 unsigned char flag{};
 const Address vtable=tail_append ? 0x2a2ac88 : (move ? 0x2a2ab08 : 0x2a2d020);
 const bool fields_match=tail_append ?
     (read(address+0x40,destination) && destination==target && read(address+0x44,flag) && flag==2
      && read(address+0x45,flag) && flag==0) :
     (read(address+0x40,flag) && flag==append && (!move || (read(address+0x44,destination) && destination==target)));
 if(built!=cmd||!typed(image,address,vtable)
    ||!read(address+0x28,data)||!read(address+0x34,n)||n!=1||!read(data,actual_id)||actual_id!=force_id
    ||!fields_match||!engagement_clock(image,own,clock,date)){
  drop(cmd,1);return error("normal movement command identity or context changed");
 }
 const Address can_address=tail_append ? 0x13ee9d0 : (move ? 0x13ee1f0 : 0x13fedb0);
 const auto can=reinterpret_cast<Can>(image+can_address)(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);else drop(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<movement_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"command\":\""<<a[3]
    <<"\",\"handle\":"<<engagement_handle(force_id)<<",\"fleet_handle\":"<<engagement_handle(fleet_id)
    <<",\"target\":"<<target<<",\"append\":"<<append<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"movement_effect\":null";
 if (tail_append) {
  out<<",\"route_preview\":";
  route_json(out,preview);
 }
 out<<'}';
 return out.str();
}
