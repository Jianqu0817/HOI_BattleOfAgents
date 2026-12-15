// Cancel docked detached repair with the stock queue-removal command, never a fleet merge.
constexpr char dock_return_operation[]="native_navy_dock_return_v2";
constexpr char dock_return_scope[]="played_own_dock_detached_single_ship_repair";
bool dock_return_pins(Address image){
 using iron::sidecar::pin;
 return dock_queue_pins(image)
     &&pin(image,0xf16bc0,"48895c24084889742410574883ec20488b59")
     &&pin(image,0xdcdaf0,"40534883ec3083b9b804000001488bd97567");
}
struct ReturnTask {
 const Force* force{};
 std::uint64_t fleet{};
 ShipRepairTask repair;
};
struct ReturnPort {
 unsigned id{};
 Address object{};
 std::vector<std::uint64_t> queue;
};
std::string dock_return_request(Address image,std::string_view wire){
 const auto a=words(wire);
 if(a.size()==1&&a[0]=="status")
  return "{\"ok\":true,\"operation\":\"native_navy_dock_return_v2\",\"ready\":true,\"abi_ready\":true,\"normal_command_queue\":true,\"experimental\":false,\"live_validated\":true,\"navy_dock_return\":true}";
 const bool list=a.size()==2&&a[0]=="list";
 const bool build=a.size()==10&&a[0]=="build",post=a.size()==10&&a[0]=="normalPost";
 if(!list&&!build&&!post)return error("expected list TAG or build/normalPost TAG date fleet child parent ship port strength parent_policy");
 Country own;Address clock{};
 unsigned date{},wanted_date{},port_id{},mode{};
 std::uint64_t fleet_id{},child_id{},parent_id{},ship_id{},hp{};
 if(!country(image,a[1],own)||own.index!=own.played||!read(image+0x33ddb10,clock)
    ||!read(own.state+0x468,date)||!date||!engagement_clock(image,own,clock,date))
  return error("requires paused played dock and own repair task");
 if(!list){
  const auto strength=a[8];const auto parsed=std::from_chars(strength.data(),strength.data()+strength.size(),hp);
  if(!number(a[2],wanted_date)||wanted_date!=date||!handle(a[3],fleet_id)||!handle(a[4],child_id)
     ||!handle(a[5],parent_id)||!handle(a[6],ship_id)||!number(a[7],port_id)||!port_id
     ||parsed.ec!=std::errc{}||parsed.ptr!=strength.data()+strength.size()||hp>0x7fffffffffffffff||!number(a[9],mode))
   return error("invalid or stale detached dock repair selection");
 }
 std::vector<Fleet> inventory;
 std::vector<Address> provinces;
 if(!fleets(image,own,inventory)||!array(own.state+0x2b0,provinces))return error("own naval inventory unavailable");
 std::vector<ReturnTask> tasks;
 std::vector<unsigned> checked_ports;
 std::vector<ReturnPort> ports;
 for(const auto& fleet:inventory)for(const auto& force:fleet.forces){
  if(!list&&(fleet.handle!=fleet_id||(force.handle!=child_id&&force.handle!=parent_id)))continue;
  ReturnTask item;
  item.force=&force;item.fleet=fleet.handle;
  if(!ship_repair_task(image,own,force,item.repair,false))return error("own repair membership unavailable");
  tasks.push_back(std::move(item));
  if(!force.location||force.location>=provinces.size())continue;
  bool seen=false;
  for(const auto p:checked_ports)if(p==force.location){seen=true;break;}
  if(seen)continue;
  checked_ports.push_back(force.location);
  ReturnPort dock;
  dock.id=force.location;
  if(owned_dock_queue(image,own,provinces[force.location],force.location,dock.object,dock.queue))
   ports.push_back(std::move(dock));
 }
 std::ostringstream out;
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<dock_return_operation<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"paused\":true,\"played\":true,\"scope\":\""<<dock_return_scope<<"\",\"tasks\":[";
  bool first=true;
  for(const auto& row:tasks){
   if(!first)out<<',';
   first=false;
   ship_repair_row_json(out,row.fleet,*row.force,row.repair);
   out<<",\"repair_mode\":"<<row.force->repair_mode<<",\"mission\":"<<row.force->mission<<",\"path\":[";
   for(std::size_t i=0;i<row.force->path.size();++i){if(i)out<<',';out<<row.force->path[i];}
   out<<"]}";
  }
  out<<"],\"port_queues\":{";
  first=true;
  for(const auto& row:ports){
   if(!first)out<<',';
   first=false;
   out<<'"'<<row.id<<"\":";
   dock_queue_json(out,row.queue);
  }
  if(!engagement_clock(image,own,clock,date))return error("navy controller or date changed");
  out<<"}}";return out.str();
 }
 const ReturnTask* child=nullptr;const ReturnTask* parent=nullptr;const ReturnPort* port=nullptr;
 for(const auto& row:tasks){
  if(row.force->handle==child_id){if(child)return error("ambiguous docked repair child");child=&row;}
  if(row.force->handle==parent_id){if(parent)return error("ambiguous original repair parent");parent=&row;}
 }
 for(const auto& row:ports)if(row.id==port_id)port=&row;
 if(!child||!parent||!port||child==parent||child->repair.repair_parent!=parent_id||parent->repair.repair_parent
    ||child->repair.policy.repair_state!=1||child->repair.target!=port_id||child->force->location!=port_id
    ||child->force->repair_mode||child->force->mission||!child->force->path.empty()||child->repair.ships.size()!=1
    ||parent->force->location!=port_id||parent->repair.policy.repair_state||parent->repair.target
    ||parent->force->mission||!parent->force->path.empty()||parent->force->repair_mode!=mode)
  return error("requires an active detached repair at its own dock and the idle original parent at the same port");
 const auto& ship=child->repair.ships[0];
 unsigned present{};
 for(const auto id:port->queue)if(id==ship_id)++present;
 if(ship.id!=ship_id||ship.hp!=static_cast<std::int64_t>(hp)||(ship.hp>=ship.max_hp&&!ship.damage_raw)||present!=1)
  return error("selected own ship is not still damaged and queued in this detached dock repair");
 bool can=false,accepted=false;
 if(const auto failed=dock_queue_command(image,own,clock,date,*child->force,port->object,port_id,ship,0,post,can,accepted))
  return error(failed);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<dock_return_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"fleet_handle\":"<<engagement_handle(fleet_id)
    <<",\"task_force_handle\":"<<engagement_handle(child_id)<<",\"repair_parent\":"<<engagement_handle(parent_id)
    <<",\"ship_handle\":"<<engagement_handle(ship_id)<<",\"port\":"<<port_id<<",\"hp_raw\":"<<hp
    <<",\"parent_policy_before\":"<<mode<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"return_effect\":null}";
 return out.str();
}
