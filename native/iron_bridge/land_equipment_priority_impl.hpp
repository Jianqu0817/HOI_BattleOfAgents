// Compiled with the country/clock and normal queue binding in supply_motorization_v2_sidecar.cpp.
constexpr char operation_name[]="native_land_equipment_priorities_v1";
constexpr char land_priority_scope[]="played_own_land_theater_and_recruitment_equipment";
bool land_priority_pins(A image) {
 using iron::sidecar::pin;
 return pin(image,0x1e0cf20,"48895c241048896c2418565741564883ec204c8b")
     &&pin(image,0x200d230,"48895c24104889742418574883ec20488bf2")
     &&pin(image,0x1c2f3c0,"48895c241048894c2408574883ec30418bf8")
     &&pin(image,0x1c32360,"40534883ec20488bd94883c128e88ef1ffff")
     &&pin(image,0x1c30f80,"48895c24084889742410574883ec2033ff48")
     &&pin(image,0xd4b3b0,"4c6389840000004c8bc18951504d85c97e2e")
     &&pin(image,0x1b11e30,"48895c241048894c2408574883ec30418bf8")
     &&pin(image,0x1b14600,"40534883ec20488bd94883c128e8ce98dcff")
     &&pin(image,0x1b13930,"40534883ec20488bd94883c1288339007506")
     &&pin(image,0x16d9df0,"8b050e7cd001ffc885d27908c74120000000");
}

struct LandPriority {
 A object{};
 std::uint64_t handle{},parent{};
 unsigned priority{};
};
using ResolveLandPriority=void*(__fastcall*)(const std::uint64_t*);
bool land_entity(A image,A ptr,A vtable,unsigned type,std::uint64_t& handle) {
 return typed(image,ptr,vtable)&&read(ptr+8,handle)&&(handle>>32)
     &&static_cast<unsigned>(handle)==type
     &&fn<ResolveLandPriority>(image,0x2284870)(&handle)==reinterpret_cast<void*>(ptr);
}
bool land_clock(A image,const Snapshot& s) {
 A world{},idler{};unsigned date{};int actor{};unsigned char paused{};
 return read(image+0x33dd6b0,world)&&world==s.state
     &&read(image+0x33ddb10,idler)&&idler==s.idler
     &&read(world+0x468,date)&&date==s.date&&read(world+0x520,actor)&&actor==s.country
     &&read(idler+0x6c1,paused)&&paused==1;
}
bool land_priority_rows(A image,const Snapshot& s,bool recruitment,std::vector<LandPriority>& rows) {
 A objects{};int count{};std::set<std::uint64_t> ids;
 if(recruitment){
  A deployment{};
  if(!read(s.owner+0xf70,deployment)||!deployment||!array(deployment+0x48,objects,count,10000))return false;
  for(int i=0;i<count;++i){
   LandPriority x;
   if(!read(objects+i*8,x.object)||!land_entity(image,x.object,0x29daa08,64,x.handle)
      ||!ids.insert(x.handle).second||!read(x.object+0x50,x.priority)||x.priority>2)return false;
   rows.push_back(x);
  }
 }else{
  unsigned priorities{};
  if(!read(image+0x33e1a04,priorities)||priorities!=3||!array(s.owner+0x168,objects,count,10000))return false;
  for(int i=0;i<count;++i){
   A theater{},groups{};int owner{},n{};std::uint64_t theater_id{};
   if(!read(objects+i*8,theater)||!land_entity(image,theater,0x29f22b8,67,theater_id)
      ||!read(theater+0x48,owner)||owner!=s.country||!array(theater+0xc8,groups,n,10000))return false;
   for(int j=0;j<n;++j){
    LandPriority x;x.parent=theater_id;
    if(!read(groups+j*8,x.object)||!land_entity(image,x.object,0x2a5f240,68,x.handle)
       ||!ids.insert(x.handle).second||!read(x.object+0x20,x.priority)||x.priority>=priorities)return false;
    rows.push_back(x);
   }
  }
 }
 return land_clock(image,s);
}
std::string land_handle(std::uint64_t v){std::ostringstream out;out<<"\"0x"<<std::hex<<v<<'"';return out.str();}
void land_rows_json(std::ostringstream& out,const std::vector<LandPriority>& rows) {
 out<<'[';
 for(std::size_t i=0;i<rows.size();++i){
  if(i)out<<',';
  const auto& x=rows[i];
  out<<"{\"handle\":"<<land_handle(x.handle)<<",\"parent_handle\":"<<(x.parent?land_handle(x.parent):"null")
     <<",\"priority\":"<<x.priority<<'}';
 }
 out<<']';
}
std::string operation_land_equipment(A image,std::string_view request) {
 const auto a=words(request);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_land_equipment_priorities_v1\",\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,\"land_equipment_priority_set\":true}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==7&&a[0]=="build",post=a.size()==7&&a[0]=="normalPost";
 unsigned date{},expected{},target{};std::uint64_t id{};A world{};
 if(!list&&!build&&!post)return error("expected list TAG or build/normalPost TAG date recruitment|theater handle expected_priority target_priority");
 const bool recruitment=!list&&a[3]=="recruitment";
 if((list&&(!read(image+0x33dd6b0,world)||!read(world+0x468,date)))
    ||(!list&&(!number(a[2],date)||(!recruitment&&a[3]!="theater")||!a[4].starts_with("0x")
       ||!number(a[5],expected)||!number(a[6],target)||expected>2||target>2||target==expected))
    ||!date)return error("invalid land equipment priority selector or rank");
 if(!list){
  const auto h=a[4].substr(2);const auto parsed=std::from_chars(h.data(),h.data()+h.size(),id,16);
  if(parsed.ec!=std::errc{}||parsed.ptr!=h.data()+h.size()||!(id>>32)||static_cast<unsigned>(id)!=(recruitment?64u:68u))
   return error("incorrect full handle for priority type");
 }
 Snapshot s;
 if(!own_actor(image,a[1],date,s))return error("requires current paused country/date");
 std::vector<LandPriority> conveyors,theaters;
 if((list||recruitment)&&!land_priority_rows(image,s,true,conveyors))return error("own recruitment inventory unavailable");
 if((list||!recruitment)&&!land_priority_rows(image,s,false,theaters))return error("own land theater inventory unavailable");
 std::ostringstream out;
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<operation_name<<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date
     <<",\"played\":true,\"paused\":true,\"scope\":\""<<land_priority_scope<<"\",\"recruitment\":";
  land_rows_json(out,conveyors);out<<",\"theater\":";land_rows_json(out,theaters);out<<'}';return out.str();
 }
 const auto& candidates=recruitment?conveyors:theaters;
 const LandPriority* selected=nullptr;
 for(const auto& x:candidates)if(x.handle==id)selected=&x;
 if(!selected||selected->priority!=expected)return error("exact own land priority target or expected rank differs");
 using Alloc=void*(__fastcall*)(std::size_t);
 using Queue=void*(__fastcall*)(void*);
 using Ctor=void*(__fastcall*)(void*,void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=fn<Queue>(image,0xb8e400)(reinterpret_cast<void*>(s.idler));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=fn<Alloc>(image,0x25a01dc)(0x38);
 if(!cmd)return error("land priority command allocation failed");
 const auto built=fn<Ctor>(image,recruitment?0x1c2f3c0:0x1b11e30)(cmd,reinterpret_cast<void*>(selected->object),target);
 const auto address=reinterpret_cast<A>(built);
 std::uint64_t command_target{};unsigned value{},prior{};
 if(built!=cmd||!typed(image,address,recruitment?0x2ac0190:0x2aaaef0)
    ||!read(address+0x28,command_target)||command_target!=id||!read(address+0x30,value)||value!=target
    ||!read(selected->object+(recruitment?0x50:0x20),prior)||prior!=expected||!land_clock(image,s)){
  fn<Drop>(image,0xe220f0)(cmd,1);
  return error("land priority command identity or baseline changed");
 }
 const auto can=fn<Can>(image,recruitment?0x1c32360:0x1b14600)(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=fn<Post>(image,0x22c4250)(queue,cmd,0);else fn<Drop>(image,0xe220f0)(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<operation_name
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"setting\":\""<<a[3]<<"\",\"handle\":"<<land_handle(id)
    <<",\"before_priority\":"<<expected<<",\"target_priority\":"<<target
    <<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
    <<",\"actual_setting_changed\":null}";
 return out.str();
}
