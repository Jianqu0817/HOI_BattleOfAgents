// Single normal ship repair button: the selected ship detaches, other ships keep their parent task.
constexpr char ship_repair_operation[]="native_navy_ship_repair_v2";
constexpr char ship_repair_scope[]="played_own_registered_ships_for_repair";
bool ship_repair_pins(Address image){
 using iron::sidecar::pin;
 return engagement_pins(image)
     &&pin(image,0x2008430,"48895c241048896c24184889742420574883")
     &&pin(image,0x13ddf70,"48895c241848894c24085556574883ec3049")
     &&pin(image,0x13e8420,"48895c241048896c24185657415441564157")
     &&pin(image,0x13eeb50,"48895c240848896c24104889742418574883")
     &&pin(image,0xddde60,"4883ec5844894c244833c048894424404c8b")
     &&pin(image,0xc8ee40,"4c8b8108030000b8640000004c3bc0490f4f")
     &&pin(image,0xc91840,"48895c2408574883ec20488b812807000048")
     &&pin(image,0xdcffa0,"48895c2410574883ec300fb6da488bf9e83b");
}
struct RepairShip{
 Address pointer{};
 std::uint64_t id{};
 std::int64_t hp{},max_hp{};
 unsigned damage_raw{};
};
struct ShipRepairTask{
 Engagement policy;
 std::uint64_t repair_parent{};
 unsigned target{},nearby_port{};
 std::vector<RepairShip> ships;
};
bool stored_ship(Address image,Address pointer,Address task,RepairShip& ship){
 Address owner{};
 if(!typed(image,pointer,0x29d4888)||!read(pointer+8,ship.id)||!(ship.id>>32)
    ||static_cast<unsigned>(ship.id)!=51
    ||reinterpret_cast<ResolveNavy>(image+0x2284870)(&ship.id)!=reinterpret_cast<void*>(pointer)
    ||!read(pointer+0x728,owner)||owner!=task||!read(pointer+0x6f8,ship.hp)||ship.hp<0
    ||!read(pointer+0x924,ship.damage_raw))return false;
 using Max=std::int64_t*(__fastcall*)(void*,std::int64_t*);
 if(reinterpret_cast<Max>(image+0xc8ee40)(reinterpret_cast<void*>(pointer),&ship.max_hp)!=&ship.max_hp
    ||ship.max_hp<=0)return false;
 ship.pointer=pointer;
 return true;
}
bool ship_repair_task(Address image,const Country& own,const Force& f,ShipRepairTask& row,bool find_nearby=true){
 int owner{};Address target{};
 if(!engagement_value(image,f,row.policy)||!read(f.pointer+0x1d8,owner)||owner!=own.index
    ||!read(f.pointer+0x4b0,row.repair_parent)||!read(f.pointer+0x4c0,target))return false;
 if(!row.policy.detached)row.repair_parent=0;
 if(target&&(!typed(image,target,0x29ee358)||!read(target+0xa4,row.target)||!row.target))return false;
 std::vector<Address> pointers;
 if(!array(f.pointer+0x348,pointers))return false;
 for(const auto pointer:pointers){
  RepairShip ship;
  if(!stored_ship(image,pointer,f.pointer,ship))return false;
  row.ships.push_back(ship);
 }
 if(find_nearby&&!row.policy.detached&&!row.policy.repair_state&&row.ships.size()>1){
  bool useful=false;
  for(const auto& ship:row.ships)if(ship.hp<ship.max_hp||ship.damage_raw)useful=true;
  if(useful){
   using Port=void*(__fastcall*)(void*,unsigned char);
   const auto port=reinterpret_cast<Address>(reinterpret_cast<Port>(image+0xdcffa0)(reinterpret_cast<void*>(f.pointer),0));
   if(port&&(!typed(image,port,0x29ee358)||!read(port+0xa4,row.nearby_port)||!row.nearby_port))return false;
  }
 }
 return true;
}
void ship_repair_row_json(std::ostringstream& out,std::uint64_t fleet,const Force& force,const ShipRepairTask& row){
 out<<"{\"handle\":"<<engagement_handle(force.handle)<<",\"fleet_handle\":"<<engagement_handle(fleet)
      <<",\"location\":"<<force.location<<",\"repair_state\":"<<row.policy.repair_state<<",\"repair_parent\":"
      <<(row.repair_parent?engagement_handle(row.repair_parent):"null")<<",\"repair_target\":"<<row.target
      <<",\"nearby_port\":"<<row.nearby_port<<",\"ships\":[";
   bool first_ship=true;
   for(const auto& ship:row.ships){
    if(!first_ship)out<<',';
    first_ship=false;
    out<<"{\"handle\":"<<engagement_handle(ship.id)<<",\"hp_raw\":"<<ship.hp<<",\"max_hp_raw\":"<<ship.max_hp
       <<",\"damage_raw\":"<<ship.damage_raw<<'}';
   }
   out<<']';
}
std::string ship_repair_request(Address image,std::string_view wire){
 const auto a=words(wire);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_navy_ship_repair_v2\",\"experimental\":false,\"live_validated\":true,\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,\"navy_ship_repair_detach\":true}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==9&&a[0]=="build",post=a.size()==9&&a[0]=="normalPost";
 if(!list&&!build&&!post)return error("expected list TAG or build/normalPost TAG date fleet task ship hp dock normal");
 Country own;
 Address clock{};
 unsigned date{},wanted_date{},port{};
 std::uint64_t fleet_id{},force_id{},ship_id{},hp{};
 if(!country(image,a[1],own)||own.index!=own.played||!read(image+0x33ddb10,clock)
    ||!read(own.state+0x468,date)||!date||!engagement_clock(image,own,clock,date))
  return error("requires current paused own fleet");
 if(!list){
  if(!number(a[2],wanted_date)||wanted_date!=date||!handle(a[3],fleet_id)||!handle(a[4],force_id)
     ||!handle(a[5],ship_id)||!number(a[7],port)||!port||a[8]!="normal")return error("invalid ship repair selection");
  const auto v=a[6];const auto parsed=std::from_chars(v.data(),v.data()+v.size(),hp);
  if(parsed.ec!=std::errc{}||parsed.ptr!=v.data()+v.size()||hp>0x7fffffffffffffff)return error("invalid frozen ship strength");
 }
 std::vector<Fleet> inventory;
 if(!fleets(image,own,inventory))return error("own fleets are not available");
 std::ostringstream out;
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<ship_repair_operation<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"paused\":true,\"played\":true,\"scope\":\""<<ship_repair_scope<<"\",\"tasks\":[";
  bool first=true;
  for(const auto& fleet:inventory)for(const auto& f:fleet.forces){
   ShipRepairTask row;
   if(!ship_repair_task(image,own,f,row))return error("own ship membership or repair data not validated");
   if(!first)out<<',';
   first=false;
   ship_repair_row_json(out,fleet.handle,f,row);
   out<<'}';
  }
  if(!engagement_clock(image,own,clock,date))return error("ship repair controller/date changed");
  out<<"]}";return out.str();
 }
 const Force* selected=nullptr;
 for(const auto& fleet:inventory)if(fleet.handle==fleet_id)for(const auto& f:fleet.forces)if(f.handle==force_id){
  if(selected)return error("ambiguous task force");
  selected=&f;
 }
 ShipRepairTask before;
 if(!selected||!ship_repair_task(image,own,*selected,before)||before.policy.detached||before.policy.repair_state
    ||before.ships.size()<2||before.nearby_port!=port)
  return error("requires exact own task with another ship and a normal nearby repair port");
 const RepairShip* ship=nullptr;
 for(const auto& row:before.ships)if(row.id==ship_id){
  if(ship)return error("ambiguous ship");
  ship=&row;
 }
 if(!ship||ship->hp!=static_cast<std::int64_t>(hp)||(ship->hp>=ship->max_hp&&!ship->damage_raw))
  return error("own ship missing, strength changed, or repair not needed");
 using Queue=void*(__fastcall*)(void*);
 using Allocate=void*(__fastcall*)(std::size_t);
 using Ctor=void*(__fastcall*)(void*,void*,void*);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(0x48);
 if(!cmd)return error("ship repair command allocation failed");
 const auto built=reinterpret_cast<Ctor>(image+0x13ddf70)(cmd,reinterpret_cast<void*>(ship->pointer),reinterpret_cast<void*>(selected->pointer));
 const auto address=reinterpret_cast<Address>(built);
 const auto drop=reinterpret_cast<Drop>(image+0xf012e0);
 std::uint64_t actual_ship{},actual_parent{};Address data{};unsigned n{};
 if(built!=cmd||!typed(image,address,0x2a2a148)||!read(address+0x28,data)||!read(address+0x34,n)
    ||n!=1||!read(data,actual_ship)||actual_ship!=ship_id||!read(address+0x40,actual_parent)||actual_parent!=force_id
    ||!engagement_clock(image,own,clock,date)){
  drop(cmd,1);return error("normal ship repair command identity or context changed");
 }
 const auto can=reinterpret_cast<Can>(image+0x13eeb50)(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);else drop(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<ship_repair_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"fleet_handle\":"<<engagement_handle(fleet_id)
    <<",\"task_force_handle\":"<<engagement_handle(force_id)<<",\"ship_handle\":"<<engagement_handle(ship_id)
    <<",\"hp_raw\":"<<hp<<",\"nearby_port\":"<<port<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"repair_effect\":null}";
 return out.str();
}
