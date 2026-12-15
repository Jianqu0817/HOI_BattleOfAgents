// The stock per-ship queue switch when a whole task force is repairing at its own port.
#ifdef IRON_NAVY_DOCK_LAST
constexpr char dock_queue_operation[]="native_navy_dock_queue_v5";
#else
constexpr char dock_queue_operation[]="native_navy_dock_queue_v2";
#endif
#ifdef IRON_NAVY_DOCK_LAST
constexpr char dock_queue_scope[]="played_own_dock_manual_whole_task_force_order";
#else
constexpr char dock_queue_scope[]="played_own_dock_and_active_whole_task_force";
#endif
bool dock_queue_pins(Address image){
 using iron::sidecar::pin;
 return ship_repair_pins(image)
   &&pin(image,0x13db3a0,"48895c241848894c2408574883ec300fb6fa")
   &&pin(image,0x13e55d0,"48895c2418574883ec30488bf94883c13083")
   &&pin(image,0x13ed8c0,"48895c2418574883ec3083792c00488bd90f")
   &&pin(image,0xf25d10,"48895c24104889742418574883ec20837934")
   &&pin(image,0xf12fc0,"405355564883ec3048634134488d5a084533")
   &&pin(image,0xf1eab0,"48895424104883ec284883c128488d542438");
}
struct DockTask {
 const Force* task{};
 std::uint64_t fleet_handle{};
 Address port_object{};
 unsigned port{};
 unsigned repair_state{};
 std::vector<RepairShip> ships;
 std::vector<std::uint64_t> dock_queue;
};
bool owned_dock_queue(Address image,const Country& own,Address province,unsigned port,
                      Address& port_object,std::vector<std::uint64_t>& queue){
 using Owner=void*(__fastcall*)(const void*);
 const auto resolve_owner=reinterpret_cast<Owner>(image+0xc07690);
 if(!typed(image,province,0x29ee358)||resolve_owner(reinterpret_cast<void*>(province+0x188))!=reinterpret_cast<void*>(own.pointer)
    ||!port_from_province(image,province,port,port_object)||!array(port_object+0x28,queue))return false;
 // No foreign ship IDs leave this operation, even on an allied-use port.
 for(const auto id:queue){
  const auto object=reinterpret_cast<Address>(reinterpret_cast<ResolveNavy>(image+0x2284870)(&id));
  Address task{};
  int nation{};
  if(!typed(image,object,0x29d4888)||!read(object+0x728,task)||!typed(image,task,0x29df900)
     ||!read(task+0x1d8,nation)||nation!=own.index)return false;
 }
 return true;
}
bool dock_tasks(Address image,const Country& own,const std::vector<Fleet>& fleets_,std::vector<DockTask>& out){
 std::vector<Address> provinces;
 if(!array(own.state+0x2b0,provinces))return false;
 using Owner=void*(__fastcall*)(const void*);
 const auto resolve_owner=reinterpret_cast<Owner>(image+0xc07690);
 for(const auto& fleet:fleets_)for(const auto& force:fleet.forces){
  if(!force.location||force.location>=provinces.size())continue;
  const Address province=provinces[force.location];
  if(!typed(image,province,0x29ee358))return false;
  if(resolve_owner(reinterpret_cast<void*>(province+0x188))!=reinterpret_cast<void*>(own.pointer))continue;
  unsigned repair_state{};Address target{};
  if(!read(force.pointer+0x4b8,repair_state)||!read(force.pointer+0x4c0,target))return false;
  bool active=repair_state==1&&target==province;
#ifdef IRON_NAVY_DOCK_LAST
  // The stock hourly update clears the manual override after ending repair.
  // Keep the verified idle force observable at its actual port.
  unsigned char manual{};
  if(!read(force.pointer+0x391,manual)||manual>1)return false;
  const bool terminal=repair_state==0&&!target&&!force.repair_mode;
  if(!(active&&manual)&&!terminal)continue;
  if(terminal){
   Address port_entity{};
   if(!port_from_province(image,province,force.location,port_entity))continue;
  }
#else
  if(!active)continue;
#endif
  ShipRepairTask raw;
  if(!ship_repair_task(image,own,force,raw))return false;
  if(raw.repair_parent)continue;
  DockTask item;
  item.task=&force;item.fleet_handle=fleet.handle;item.ships=std::move(raw.ships);item.port=force.location;
  item.repair_state=repair_state;
  if(!owned_dock_queue(image,own,province,item.port,item.port_object,item.dock_queue))return false;
  out.push_back(std::move(item));
 }
 return true;
}
bool dock_contains(const DockTask& dock,std::uint64_t id) {
 for(const auto entry:dock.dock_queue)if(entry==id)return true;
 return false;
}
int other_queued(const DockTask& dock,std::uint64_t id){
 int result{};
 for(const auto& ship:dock.ships)if(ship.id!=id&&dock_contains(dock,ship.id))++result;
 return result;
}
void dock_queue_json(std::ostringstream& out,const std::vector<std::uint64_t>& queue){
 out<<'[';
 for(std::size_t i=0;i<queue.size();++i){if(i)out<<',';out<<engagement_handle(queue[i]);}
 out<<']';
}
// The same stock removal command serves a whole-force queue and a detached ship.
const char* dock_queue_command(Address image,const Country& own,Address clock,unsigned date,
                        const Force& task,Address port_object,unsigned port,const RepairShip& ship,
                        unsigned desired,bool post,bool& can,bool& accepted){
 using Queue=void*(__fastcall*)(void*);
 using Allocate=void*(__fastcall*)(std::size_t);
 using Ctor=void*(__fastcall*)(void*,unsigned char,const void*,void*,void*);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
 if(!queue)return "normal queue unavailable";
 const auto cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(0x40);
 if(!cmd)return "naval dock command allocation failed";
 const auto built=reinterpret_cast<Ctor>(image+0x13db3a0)(cmd,static_cast<unsigned char>(desired),
     reinterpret_cast<void*>(task.pointer+0x1d8),reinterpret_cast<void*>(port_object),reinterpret_cast<void*>(ship.pointer));
 const auto address=reinterpret_cast<Address>(built);
 const auto drop=reinterpret_cast<Drop>(image+0xe22190);
 int actor{};unsigned target_port{};std::uint64_t target_ship{};unsigned char flag{};
 if(built!=cmd||!typed(image,address,0x2a2b7c8)||!read(address+0x28,actor)||actor!=own.index
    ||!read(address+0x2c,target_port)||target_port!=port||!read(address+0x30,target_ship)||target_ship!=ship.id
    ||!read(address+0x38,flag)||flag!=desired||!engagement_clock(image,own,clock,date)){
   drop(cmd,1);return "normal dock command identity or context changed";
 }
 can=reinterpret_cast<Can>(image+0x13ed8c0)(cmd,nullptr);
 if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);else drop(cmd,1);
 return nullptr;
}
std::string dock_queue_request(Address image,std::string_view wire){
 const auto a=words(wire);
#ifdef IRON_NAVY_DOCK_LAST
 constexpr char features[]="\"experimental\":false,\"live_validated\":true,\"navy_dock_queue_last\":true";
 const bool get_port=a.size()==3&&a[0]=="port";
 const bool last=a.size()==10&&(a[0]=="build_last"||a[0]=="post_last");
#else
 constexpr char features[]="\"experimental\":false,\"live_validated\":true,\"navy_dock_queue_set\":true";
 constexpr bool get_port=false,last=false;
#endif
 if(a.size()==1&&a[0]=="status")return std::string("{\"ok\":true,\"operation\":\"")+dock_queue_operation
     +"\",\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,"+features+"}";
 const bool list=a.size()==2&&a[0]=="list";
 const bool build=a.size()==10&&(last?a[0]=="build_last":a[0]=="build");
 const bool post=a.size()==10&&(last?a[0]=="post_last":a[0]=="normalPost");
 if(!list&&!get_port&&!build&&!post)
  return error("expected list TAG or a normal exact dock ship operation");
 Country own;Address clock{};
 unsigned date{},expected_date{},port{},mode{},was{},desired{};
 std::uint64_t fleet_id{},task_id{},ship_id{};
 if(!country(image,a[1],own)||own.index!=own.played||!read(image+0x33ddb10,clock)
   ||!read(own.state+0x468,date)||!date||!engagement_clock(image,own,clock,date))
  return error("requires a paused played and owned dock");
 std::ostringstream out;
 if(get_port){
  std::vector<Address> provinces;
  std::vector<std::uint64_t> repair_queue;
  Address port_object{};
  if(!number(a[2],port)||!port||!array(own.state+0x2b0,provinces)||port>=provinces.size()
     ||!owned_dock_queue(image,own,provinces[port],port,port_object,repair_queue)
     ||!engagement_clock(image,own,clock,date))return error("exact own port queue unavailable");
  out<<"{\"ok\":true,\"operation\":\""<<dock_queue_operation<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"port\":"<<port<<",\"dock_queue\":";
  dock_queue_json(out,repair_queue);out<<'}';return out.str();
 }
 if(!list&&(!number(a[2],expected_date)||date!=expected_date||!handle(a[3],fleet_id)||!handle(a[4],task_id)
    ||!handle(a[5],ship_id)||!number(a[6],port)||!port||!number(a[7],mode)||!number(a[8],was)
    ||!number(a[9],desired)||was>1||desired>1||was==desired||(last&&(!was||desired))))
  return error("invalid or stale exact dock ship request");
 std::vector<Fleet> inventory;std::vector<DockTask> docks;
 if(!fleets(image,own,inventory)||!dock_tasks(image,own,inventory,docks))return error("own active repair and dock inventory unavailable");
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<dock_queue_operation<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"paused\":true,\"played\":true,\"scope\":\""<<dock_queue_scope<<"\",\"tasks\":[";
  bool first=true;
  for(const auto& row:docks){
   if(!first)out<<',';
   first=false;
   out<<"{\"handle\":"<<engagement_handle(row.task->handle)<<",\"fleet_handle\":"<<engagement_handle(row.fleet_handle)
      <<",\"repair_mode\":"<<row.task->repair_mode<<",\"port\":"<<row.port
#ifdef IRON_NAVY_DOCK_LAST
      <<",\"repair_state\":"<<row.repair_state
#endif
      <<",\"dock_queue\":";
   dock_queue_json(out,row.dock_queue);out<<",\"ships\":[";
   bool first_ship=true;
   for(const auto& ship:row.ships){
    if(!first_ship)out<<',';
    first_ship=false;
    out<<"{\"handle\":"<<engagement_handle(ship.id)<<",\"queued\":"<<(dock_contains(row,ship.id)?"true":"false")
      <<",\"needs_repair\":"<<((ship.hp<ship.max_hp||ship.damage_raw)?"true":"false")<<'}';
   }
   out<<"]}";
  }
  if(!engagement_clock(image,own,clock,date))return error("dock controller or date changed");
  out<<"]}"; return out.str();
 }
 const DockTask* selected=nullptr;const RepairShip* ship=nullptr;
 for(const auto& row:docks)if(row.fleet_handle==fleet_id&&row.task->handle==task_id&&row.port==port){
  if(selected)return error("ambiguous repair dock task");selected=&row;
  for(const auto& member:row.ships)if(member.id==ship_id){if(ship)return error("ambiguous own ship");ship=&member;}
 }
 if(!selected||!ship||selected->repair_state!=1||selected->task->repair_mode!=mode||dock_contains(*selected,ship_id)!=(was!=0)
    ||(desired&&ship->hp>=ship->max_hp&&!ship->damage_raw)
    ||(!desired&&((other_queued(*selected,ship_id)==0)!=last)))
  return error(last ? "selected ship is not the last member of this whole repair order" :
                      "wrong own ship, changed dock status or removal would end this whole repair order");
 bool can=false,accepted=false;
 if(const auto failed=dock_queue_command(image,own,clock,date,*selected->task,selected->port_object,port,*ship,desired,post,can,accepted))
  return error(failed);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<dock_queue_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"ship_handle\":"<<engagement_handle(ship_id)
    <<",\"task_force_handle\":"<<engagement_handle(task_id)<<",\"fleet_handle\":"<<engagement_handle(fleet_id)
    <<",\"port\":"<<port<<",\"previous_queue\":"<<(was?"true":"false")<<",\"enabled\":"<<(desired?"true":"false")
#ifdef IRON_NAVY_DOCK_LAST
    <<",\"terminal_last_ship\":"<<(last?"true":"false")
#endif
    <<",\"policy_before\":"<<mode<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"repair_queue_effect\":null}";
 return out.str();
}
