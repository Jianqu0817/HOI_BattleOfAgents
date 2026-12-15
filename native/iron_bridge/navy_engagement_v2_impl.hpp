// Built independently; reuse v6b's own fleet and task-force registration checks.
constexpr char engagement_operation[]="native_navy_engagement_v2";
constexpr char engagement_scope[]="played_own_task_force_engagement_policy";
using Address=std::uintptr_t;

bool engagement_pins(Address image){
 using iron::sidecar::pin;
 return pin(image,0x13f7bf0,"48895c242048894c24085556574883ec3041")
     &&pin(image,0x13fdb60,"48895c241048896c2418564883ec20488b59")
     &&pin(image,0x1ea97f0,"48895c241048896c2420565741564883ec30")
     &&pin(image,0xc570f0,"40534883ec30488bd9e8621b6f018b0b84c0")
     &&pin(image,0x1039a00,"33c0837914020f94c0c3cccccccccccc4889")
     &&pin(image,0x11effe0,"837934000f95c0c3cccccccccccccccc4053");
}
bool engagement_clock(Address image,const Country& own,Address clock,unsigned date){
 Address now{},idler{};int played{};unsigned actual{};unsigned char paused{};
 return read(image+0x33dd6b0,now)&&now==own.state&&read(image+0x33ddb10,idler)&&idler==clock
     &&typed(image,clock,0x29e58d8)&&read(clock+0x6c1,paused)&&paused==1
     &&read(now+0x468,actual)&&actual==date&&read(now+0x520,played)&&played==own.index;
}
struct Engagement {
 unsigned rule{},minimum{},repair_state{};
 unsigned char mode_override{};
 bool detached{};
};
using ResolveNavy=void*(__fastcall*)(const std::uint64_t*);
bool engagement_value(Address image,const Force& force,Engagement& out){
 std::uint64_t parent{};
 if(!(force.handle>>32)||(static_cast<unsigned>(force.handle)!=61&&static_cast<unsigned>(force.handle)!=51)
    ||reinterpret_cast<ResolveNavy>(image+0x2284870)(&force.handle)!=reinterpret_cast<void*>(force.pointer+0x10)
    ||!read(force.pointer+0x394,out.rule)||out.rule>4||!read(force.pointer+0x391,out.mode_override)||out.mode_override>1
    ||!read(force.pointer+0x4b0,parent)||!read(force.pointer+0x4b8,out.repair_state))return false;
 using Minimum=unsigned(__fastcall*)(const void*);
 using Reference=bool(__fastcall*)(const void*);
 out.minimum=reinterpret_cast<Minimum>(image+0x1039a00)(reinterpret_cast<void*>(force.pointer+0x360));
 out.detached=parent&&reinterpret_cast<Reference>(image+0xc570f0)(reinterpret_cast<void*>(force.pointer+0x4b0));
 return out.minimum<=1;
}
std::string engagement_handle(std::uint64_t h){std::ostringstream out;out<<"\"0x"<<std::hex<<h<<'"';return out.str();}
std::string engagement_request(Address image,std::string_view wire){
 const auto a=words(wire);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_navy_engagement_v2\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"navy_engagement_set\":true}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==8&&a[0]=="build",post=a.size()==8&&a[0]=="normalPost";
 if(!list&&!build&&!post)return error("expected list TAG or build/normalPost TAG date fleet task expected_mission expected_rule target_rule");
 Country own;
 Address clock{};
 unsigned date{},wanted_date{},mission{},expected{},target{};
 std::uint64_t fleet_id{},force_id{};
 if(!country(image,a[1],own)||own.index!=own.played
    ||!read(image+0x33ddb10,clock)||!read(own.state+0x468,date)||!date||!engagement_clock(image,own,clock,date))
  return error("requires the paused played own fleet");
 if(!list&&(!number(a[2],wanted_date)||wanted_date!=date||!handle(a[3],fleet_id)||!handle(a[4],force_id)
    ||!number(a[5],mission)||!number(a[6],expected)||!number(a[7],target)||expected>4||target>4||expected==target))
  return error("stale navy engagement quote or rank outside 0..4");
 std::vector<Fleet> inventory;
 if(!fleets(image,own,inventory))return error("own registered naval inventory unavailable");
 std::ostringstream out;
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<engagement_operation<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"paused\":true,\"played\":true,\"scope\":\""<<engagement_scope<<"\",\"tasks\":[";
  bool first=true;
  for(const auto& fleet:inventory)for(const auto& force:fleet.forces){
   Engagement v;
   if(!engagement_value(image,force,v))return error("own task force engagement data not validated");
   if(!first)out<<',';
   first=false;
   out<<"{\"handle\":"<<engagement_handle(force.handle)<<",\"fleet_handle\":"<<engagement_handle(fleet.handle)
      <<",\"mission\":"<<force.mission<<",\"rule\":"<<v.rule<<",\"minimum\":"<<v.minimum
      <<",\"detached\":"<<(v.detached?"true":"false")<<",\"repair_active\":"<<(v.repair_state==1?"true":"false")
      <<",\"mode_override_raw\":"<<static_cast<unsigned>(v.mode_override)<<'}';
  }
  if(!engagement_clock(image,own,clock,date))return error("navy controller changed");
  out<<"]}";return out.str();
 }
 const Force* selected=nullptr;
 for(const auto& fleet:inventory)if(fleet.handle==fleet_id)for(const auto& force:fleet.forces)if(force.handle==force_id){
  if(selected)return error("ambiguous task force inventory registration");
  selected=&force;
 }
 Engagement before;
 if(!selected||!engagement_value(image,*selected,before)||selected->mission!=mission||before.rule!=expected
    ||before.detached||before.repair_state==1||target<before.minimum)
  return error("target not own, detached, on immediate repair, stale, or unavailable under its current mission");
 using Queue=void*(__fastcall*)(void*);
 using Allocate=void*(__fastcall*)(std::size_t);
 using Ctor=void*(__fastcall*)(void*,void*,unsigned);
 using Drop=void*(__fastcall*)(void*,unsigned);
 using Can=bool(__fastcall*)(void*,void*);
 using Post=bool(__fastcall*)(void*,void*,unsigned char);
 const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(clock));
 if(!queue)return error("normal queue unavailable");
 const auto cmd=reinterpret_cast<Allocate>(image+0x25a01dc)(0x48);
 if(!cmd)return error("engagement command allocation failed");
 const auto built=reinterpret_cast<Ctor>(image+0x13f7bf0)(cmd,reinterpret_cast<void*>(selected->pointer),target);
 const auto address=reinterpret_cast<Address>(built);
 Address data{};
 unsigned count{},wanted{};
 std::uint64_t reference{};
 const auto discard=reinterpret_cast<Drop>(image+0xf012e0);
 if(built!=cmd||!typed(image,address,0x2a2db60)||!read(address+0x28,data)||!read(address+0x34,count)||count!=1
    ||!read(data,reference)||reference!=force_id||!read(address+0x40,wanted)||wanted!=target||!engagement_clock(image,own,clock,date)){
  discard(cmd,1);
  return error("engagement command or controller changed");
 }
 const bool can=reinterpret_cast<Can>(image+0x11effe0)(cmd,nullptr);
 bool accepted=false;
 if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,cmd,0);else discard(cmd,1);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"operation\":\""<<engagement_operation
    <<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"fleet_handle\":"<<engagement_handle(fleet_id)
    <<",\"handle\":"<<engagement_handle(force_id)<<",\"mission\":"<<mission<<",\"before_rule\":"<<expected<<",\"target_rule\":"<<target
    <<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
    <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"actual_setting_changed\":null}";
 return out.str();
}
