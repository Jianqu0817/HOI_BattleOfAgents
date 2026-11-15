#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <charconv>
#include <sstream>
#include <unordered_set>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "army_hierarchy_native_reader.hpp"
namespace {
using A = std::uintptr_t;
std::uintptr_t image{};
template<class T> bool read(A p,T& value) { SIZE_T n{};return p && ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&value,sizeof(value),&n)&&n==sizeof(value); }
std::vector<std::string_view> words(std::string_view in) {
    std::vector<std::string_view> out;
    while (!in.empty()) {
        const auto start=in.find_first_not_of(" \t\r\n"); if(start==in.npos)break;in.remove_prefix(start);
        const auto end=in.find_first_of(" \t\r\n");out.push_back(in.substr(0,end));if(end==in.npos)break;in.remove_prefix(end);
    } return out;
}
template<class T> bool integer(std::string_view s,T& out,int base=10) {
    if(base==16) {if(!s.starts_with("0x"))return false;s.remove_prefix(2);}
    const auto r=std::from_chars(s.data(),s.data()+s.size(),out,base);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();
}
bool handle(std::string_view s,std::uint64_t& out) { return integer(s,out,16)&&out&&(out>>32); }
bool tag(std::string_view s) {return s.size()==3&&s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ")==s.npos;}
std::string failure(std::string_view e) {return "{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\""+std::string(e)+"\"}";}
bool equal(const iron::NativeArmyHierarchy& a,const iron::NativeArmyHierarchy& b,std::string_view country) {
    if(iron::native_army_hierarchy_json(a,country)!=iron::native_army_hierarchy_json(b,country)||
        a.membership.country!=b.membership.country||a.membership.played!=b.membership.played||
        a.membership.units.size()!=b.membership.units.size())return false;
    for(std::size_t i=0;i<a.membership.units.size();++i){const auto& x=a.membership.units[i];const auto& y=b.membership.units[i];
        if(x.handle!=y.handle||x.army_handle!=y.army_handle||x.theatre_handle!=y.theatre_handle)return false;}
    return true;
}
std::string create_run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status") return "{\"ok\":true,\"operation\":\"native_army_tree_v14\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"normal_command_queue\":true,\"create_army_group\":true,\"live_validated\":true}";
    if(args.size()==2&&args[0]=="list"&&tag(args[1])) {
        iron::NativeArmyHierarchy value;std::string error;
        if(!iron::read_native_army_hierarchy(image,args[1],value,error))return failure(error);
        if(!value.membership.paused)return failure("requires pause");
        return iron::native_army_hierarchy_json(value,args[1]);
    }
    const bool post=!args.empty()&&args[0]=="post_create_army_group";
    if(args.size()<7||(!post&&args[0]!="build_create_army_group")||!tag(args[2]))return failure("expected guarded create_army_group");
    int date{},unit_count{},group_count{},selected_count{};std::uint64_t theatre{};
    if(!integer(args[1],date)||date<=0||!integer(args[3],unit_count)||unit_count<0||
        !integer(args[4],group_count)||group_count<0||!handle(args[5],theatre)||static_cast<unsigned>(theatre)!=67||
        !integer(args[6],selected_count)||selected_count<1||selected_count>group_count)return failure("invalid tree guards");
    iron::NativeArmyHierarchy before;std::string error;
    if(!iron::read_native_army_hierarchy(image,args[2],before,error))return failure(error);
    if(!before.membership.paused||before.membership.date_raw!=date||before.membership.units.size()!=static_cast<std::size_t>(unit_count)||before.groups.size()!=static_cast<std::size_t>(group_count))return failure("captured date or inventory changed");
    const auto theatre_row=std::find_if(before.theatres.begin(),before.theatres.end(),[&](const auto& t){return t.handle==theatre;});
    if(theatre_row==before.theatres.end())return failure("theatre is not in complete own registry");
    std::vector<std::uint64_t> selected;
    std::vector<A> pointers;std::size_t cursor=7;
    for(int i=0;i<selected_count;++i) {
        std::uint64_t h{};int members{};
        if(cursor+2>args.size()||!handle(args[cursor++],h)||!integer(args[cursor++],members)||members<0||
            cursor+static_cast<std::size_t>(members)>args.size()||std::find(selected.begin(),selected.end(),h)!=selected.end())return failure("invalid selected army guards");
        const auto row=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==h;});
        if(row==before.groups.end()||row->army_group||row->parent_handle||!row->child_handles.empty()||row->theatre_handle!=theatre)return failure("selected armies must be normal top-level groups in one theatre");
        std::vector<std::uint64_t> expected;
        for(int j=0;j<members;++j){std::uint64_t member{};if(!handle(args[cursor++],member))return failure("invalid expected member");expected.push_back(member);}
        std::sort(expected.begin(),expected.end());
        if(expected!=row->member_handles)return failure("selected army complete membership changed");
        A gui_gate{};
        if(!read(row->pointer+0x1b0,gui_gate)||gui_gate)return failure("normal GUI group-create gate is not empty");
        selected.push_back(h);pointers.push_back(row->pointer);
    }
    if(cursor!=args.size())return failure("extra tree guards");
    using Allocate=void* (__fastcall*)(std::size_t);using Destroy=void* (__fastcall*)(void*,unsigned);
    const auto object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x80));
    if(!object)return failure("native allocation failed");
    struct Array {const A* data;int capacity,count;void* allocator;} input{pointers.data(),static_cast<int>(pointers.size()),static_cast<int>(pointers.size()),nullptr};
    using Ctor=void* (__fastcall*)(void*,const Array*,void*);
    reinterpret_cast<Ctor>(image+0x18c6840)(reinterpret_cast<void*>(object),&input,reinterpret_cast<void*>(reinterpret_cast<void* (__fastcall*)(const std::uint64_t*)>(image+0x2284870)(&theatre)));
    const auto destroy=reinterpret_cast<Destroy>(image+0x18cc5a0);
    A vt{},data{},allocator{};std::uint64_t command_theatre{},front{};int count{},capacity{},nested_count{},section{};
    bool verified=read(object,vt)&&vt==image+0x2a846e0&&read(object+0x28,command_theatre)&&command_theatre==theatre&&
        read(object+0x30,data)&&data&&read(object+0x38,capacity)&&read(object+0x3c,count)&&count==selected_count&&capacity>=count&&
        read(object+0x40,allocator)&&allocator&&read(object+0x54,nested_count)&&nested_count==0&&
        read(object+0x60,front)&&front==0&&read(object+0x68,section)&&section==-1;
    for(std::size_t i=0;verified&&i<selected.size();++i){std::uint64_t h{};verified=read(data+i*8,h)&&h==selected[i];}
    if(!verified){destroy(reinterpret_cast<void*>(object),1);return failure("normal army-group constructor fields failed verification");}
    using Can=bool (__fastcall*)(void*);
    const bool can=reinterpret_cast<Can>(image+0x18ddfe0)(reinterpret_cast<void*>(object));
    bool accepted{},effect{};std::uint64_t created{};std::string after_json;
    if(!post||!can)destroy(reinterpret_cast<void*>(object),1);
    else {
        iron::NativeArmyHierarchy fresh;
        if(!iron::read_native_army_hierarchy(image,args[2],fresh,error)||!equal(before,fresh,args[2])) {
            destroy(reinterpret_cast<void*>(object),1);return failure("complete hierarchy changed before normal Post");
        }
        A idler{};
        if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
        using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);
        const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));
        if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("normal queue unavailable");}
        accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);
        if(accepted) {
            iron::NativeArmyHierarchy after;
            if(iron::read_native_army_hierarchy(image,args[2],after,error)) {
                after_json=iron::native_army_hierarchy_json(after,args[2]);
                std::vector<iron::NativeHierarchyGroup> added;
                for(const auto& g:after.groups)if(std::none_of(before.groups.begin(),before.groups.end(),[&](const auto& old){return old.handle==g.handle;}))added.push_back(g);
                if(added.size()==1&&added[0].army_group&&added[0].theatre_handle==theatre&&added[0].parent_handle==0&&added[0].member_handles.empty()) {
                    auto children=added[0].child_handles;auto desired_children=selected;std::sort(desired_children.begin(),desired_children.end());
                    if(children==desired_children) {
                        auto desired=before;created=added[0].handle;
                        for(auto& g:desired.groups)if(std::find(selected.begin(),selected.end(),g.handle)!=selected.end())g.parent_handle=created;
                        desired.groups.push_back(added[0]);std::sort(desired.groups.begin(),desired.groups.end(),[](const auto& a,const auto& b){return a.handle<b.handle;});
                        for(auto& t:desired.theatres)if(t.handle==theatre){t.registered_group_handles.push_back(created);std::sort(t.registered_group_handles.begin(),t.registered_group_handles.end());}
                        effect=equal(desired,after,args[2]);
                    }
                }
            }
        }
    }
    std::ostringstream out;
    out<<"{\"ok\":"<<((can&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_army_tree_v14\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
       <<",\"posted\":"<<((post&&can)?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":"<<(effect?"true":"false")<<",\"created_group_handle\":";
    if(created)out<<"\"0x"<<std::hex<<created<<std::dec<<'"';else out<<"null";
    if(!after_json.empty())out<<",\"after\":"<<after_json;
    out<<'}';return out.str();
}
std::string members_run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_tree_v14\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"normal_command_queue\":true,\"assign_top_level_armies\":true,\"remove_child_armies\":true,\"last_child_auto_deletes_parent\":true,\"live_validated\":true}";
    if(args.size()==2&&args[0]=="list"&&tag(args[1])) {
        iron::NativeArmyHierarchy s;std::string e;if(!iron::read_native_army_hierarchy(image,args[1],s,e))return failure(e);
        if(!s.membership.paused)return failure("requires pause");return iron::native_army_hierarchy_json(s,args[1]);
    }
    const bool assign=!args.empty()&&(args[0]=="build_assign_armies"||args[0]=="post_assign_armies");
    const bool remove=!args.empty()&&(args[0]=="build_remove_armies"||args[0]=="post_remove_armies");
    const bool post=!args.empty()&&args[0].starts_with("post_");
    if(args.size()<8||(!assign&&!remove)||!tag(args[2]))return failure("expected guarded assign/remove_armies");
    int date{},unit_count{},group_count{},child_count{},selected_count{};std::uint64_t target{};
    if(!integer(args[1],date)||date<=0||!integer(args[3],unit_count)||unit_count<0||!integer(args[4],group_count)||group_count<0||
        !handle(args[5],target)||!integer(args[6],child_count)||child_count<0||args.size()<8+static_cast<std::size_t>(child_count))return failure("invalid tree guards");
    iron::NativeArmyHierarchy before;std::string error;
    if(!iron::read_native_army_hierarchy(image,args[2],before,error))return failure(error);
    if(!before.membership.paused||before.membership.date_raw!=date||before.membership.units.size()!=static_cast<std::size_t>(unit_count)||before.groups.size()!=static_cast<std::size_t>(group_count))return failure("captured date or inventory changed");
    const auto target_row=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==target;});
    if(target_row==before.groups.end()||!target_row->army_group||target_row->parent_handle||!target_row->member_handles.empty())return failure("target must be a registered top-level ArmyGroup");
    std::vector<std::uint64_t> expected_children,selected;
    std::size_t cursor=7;
    for(int i=0;i<child_count;++i){std::uint64_t h{};if(!handle(args[cursor++],h))return failure("invalid expected child");expected_children.push_back(h);}
    std::sort(expected_children.begin(),expected_children.end());
    if(expected_children!=target_row->child_handles)return failure("complete target child inventory changed");
    if(!integer(args[cursor++],selected_count)||selected_count<1||selected_count>group_count)return failure("invalid selected count");
    std::vector<A> pointers;
    for(int i=0;i<selected_count;++i) {
        std::uint64_t h{},old_parent{};int member_count{};
        if(cursor+3>args.size()||!handle(args[cursor++],h)||!integer(args[cursor++],old_parent,16)||!integer(args[cursor++],member_count)||member_count<0||
            cursor+static_cast<std::size_t>(member_count)>args.size()||std::find(selected.begin(),selected.end(),h)!=selected.end())return failure("invalid selected army guard");
        const auto g=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& value){return value.handle==h;});
        if(g==before.groups.end()||g->army_group||!g->child_handles.empty()||g->theatre_handle!=target_row->theatre_handle||
            g->parent_handle!=old_parent||(assign?old_parent!=0:old_parent!=target))return failure("assign requires unparented normal armies; remove requires current target children in same theatre");
        std::vector<std::uint64_t> members;
        for(int j=0;j<member_count;++j){std::uint64_t member{};if(!handle(args[cursor++],member))return failure("invalid expected member");members.push_back(member);}
        std::sort(members.begin(),members.end());if(members!=g->member_handles)return failure("complete selected membership changed");
        selected.push_back(h);pointers.push_back(g->pointer);
    }
    if(cursor!=args.size())return failure("extra tree guards");
    using Allocate=void* (__fastcall*)(std::size_t);using Destroy=void* (__fastcall*)(void*,unsigned);
    const auto object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(assign?0x50:0x40));
    if(!object)return failure("native allocation failed");
    struct Array {const A* data;int capacity,count;void* allocator;} input{pointers.data(),selected_count,selected_count,nullptr};
    if(assign){using Ctor=void* (__fastcall*)(void*,const Array*,void*,int);reinterpret_cast<Ctor>(image+0x18c6ae0)(reinterpret_cast<void*>(object),&input,reinterpret_cast<void*>(target_row->pointer),-1);}
    else {using Ctor=void* (__fastcall*)(void*,const Array*);reinterpret_cast<Ctor>(image+0x18cb590)(reinterpret_cast<void*>(object),&input);}
    const auto destroy=reinterpret_cast<Destroy>(image+(assign?0x13e06d0:0x13e0570));
    A vt{},data{},allocator{};int count{},capacity{},position{};std::uint64_t command_target{};
    bool verified=read(object,vt)&&vt==image+(assign?0x2a847a0:0x2a84860)&&read(object+0x28,data)&&data&&read(object+0x30,capacity)&&
        read(object+0x34,count)&&count==selected_count&&capacity>=count&&read(object+0x38,allocator)&&allocator;
    if(assign)verified=verified&&read(object+0x40,command_target)&&command_target==target&&read(object+0x48,position)&&position==-1;
    for(std::size_t i=0;verified&&i<selected.size();++i){std::uint64_t h{};verified=read(data+i*8,h)&&h==selected[i];}
    if(!verified){destroy(reinterpret_cast<void*>(object),1);return failure("normal tree membership constructor fields failed verification");}
    using Can=bool (__fastcall*)(void*);const bool can=reinterpret_cast<Can>(image+(assign?0x18de2c0:0x18e0380))(reinterpret_cast<void*>(object));
    bool accepted{},effect{};std::string after_json;
    if(!post||!can)destroy(reinterpret_cast<void*>(object),1);
    else {
        iron::NativeArmyHierarchy fresh;
        if(!iron::read_native_army_hierarchy(image,args[2],fresh,error)||!equal(before,fresh,args[2])){destroy(reinterpret_cast<void*>(object),1);return failure("complete hierarchy changed before normal Post");}
        A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
        using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);
        const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));
        if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("normal queue unavailable");}
        accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);
        if(accepted){
            auto desired=before;
            auto& children=std::find_if(desired.groups.begin(),desired.groups.end(),[&](const auto& g){return g.handle==target;})->child_handles;
            for(auto& g:desired.groups)if(std::find(selected.begin(),selected.end(),g.handle)!=selected.end()){
                g.parent_handle=assign?target:0;
                if(assign)children.push_back(g.handle);else children.erase(std::remove(children.begin(),children.end(),g.handle),children.end());
            }
            std::sort(children.begin(),children.end());
            if(remove&&children.empty()){
                desired.groups.erase(std::remove_if(desired.groups.begin(),desired.groups.end(),[&](const auto& g){return g.handle==target;}),desired.groups.end());
                for(auto& t:desired.theatres)t.registered_group_handles.erase(std::remove(t.registered_group_handles.begin(),t.registered_group_handles.end(),target),t.registered_group_handles.end());
            }
            iron::NativeArmyHierarchy after;
            if(iron::read_native_army_hierarchy(image,args[2],after,error)){after_json=iron::native_army_hierarchy_json(after,args[2]);effect=equal(desired,after,args[2]);}
        }
    }
    std::ostringstream out;out<<"{\"ok\":"<<((can&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_army_tree_v14\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
        <<",\"posted\":"<<((post&&can)?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":"<<(effect?"true":"false");
    if(!after_json.empty())out<<",\"after\":"<<after_json;out<<'}';return out.str();
}
std::string run(std::string_view payload) {
    if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_tree_v14\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"create_army_group\":true,\"assign_top_level_armies\":true,\"remove_child_armies\":true,\"last_child_auto_deletes_parent\":true}";
    if(payload.starts_with("build_create_army_group ")||payload.starts_with("post_create_army_group "))return create_run(payload);
    return members_run(payload);
}
const char* __cdecl callback(A base,const char* payload){static thread_local std::string result;result=base==image?run(payload?payload:""):failure("image mismatch");return result.c_str();}
DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) !=
        "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    if (!iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c") ||
        !iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec") ||
        !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d68120000") ||
        !iron::sidecar::pin(image, 0xc4f0e0, "488b81a0020000c3") ||
        !iron::sidecar::pin(image, 0xf68bf0, "48895c241848897424208954241048894c2408574883") ||
        !iron::sidecar::pin(image, 0x74f66b, "49638774010000418b8f700100003bc10f8596000000") ||
        !iron::sidecar::pin(image, 0xf702d0, "48895c241848896c2420565741564883ec204d8bf149") ||
        !iron::sidecar::pin(image, 0xf70110, "48895c241855565741544155415641574883ec20498b") ||
        !iron::sidecar::pin(image, 0xc3f430, "89542410534883ec20488d542438488bd9e83a000000") ||
        !iron::sidecar::pin(image, 0xf7f930, "48895c24084889542410574883ec20488bd9488d5424") ||
        !iron::sidecar::pin(image, 0xf7f360, "48895c24084889742410574883ec20488bd94533c98b") ||
        !iron::sidecar::pin(image, 0x18c6840, "48895c241048894c2408574883ec3048") ||
        !iron::sidecar::pin(image, 0x18c5440, "48895c241848896c242048894c240856") ||
        !iron::sidecar::pin(image, 0x18c5241, "488b12488bc8488b03488d0cc8488b05") ||
        !iron::sidecar::pin(image, 0x18ddfe0, "48895c241048896c2418565741564883") ||
        !iron::sidecar::pin(image, 0x18d2640, "48894c24085553565741544155415641") ||
        !iron::sidecar::pin(image, 0x18cc5a0, "48895c240848896c2410488974241857") ||
        !iron::sidecar::pin(image, 0xfcf52c, "b980000000e8a60c5d01488944245048") ||
        !iron::sidecar::pin(image, 0xfcf540, "4c8b4370488d542420488bc8e8ef728f") ||
        !iron::sidecar::pin(image, 0x18d2a7c, "4533c94533c0488d55c8488bc8e882d6") ||
        !iron::sidecar::pin(image, 0xf70110, "48895c24185556574154415541564157") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89d") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff") ||
        !iron::sidecar::pin(image, 0x18c6ae0, "48895c241848894c2408555657415441") ||
        !iron::sidecar::pin(image, 0x18c6c00, "498b0424488b0ce8488b059146b20148") ||
        !iron::sidecar::pin(image, 0x18de2c0, "48895c24084889742410574883ec2083") ||
        !iron::sidecar::pin(image, 0x18d2e70, "488bc448895810488970184889782055") ||
        !iron::sidecar::pin(image, 0x1eeb304, "41b9ffffffff4d8bc6488d55ef488bc8") ||
        !iron::sidecar::pin(image, 0x18cb590, "48895c242048894c2408555657415441") ||
        !iron::sidecar::pin(image, 0x18cb610, "498b0424488b0ce8488b0581fcb10148") ||
        !iron::sidecar::pin(image, 0x18e0380, "48895c240848896c2410488974241848") ||
        !iron::sidecar::pin(image, 0x18db246, "48895c243033db0f1f00488b4628833c") ||
        !iron::sidecar::pin(image, 0x174d7c2, "e8152ae500488945304885c0740e488d") ||
        !iron::sidecar::pin(image, 0xc4b310, "48895c24084889742410574883ec2048") ||
        !iron::sidecar::pin(image, 0xc4b339, "488b83b801000083b83c020000007513") ||
        !iron::sidecar::pin(image, 0x13e06d0, "48895c2408574883ec208bfa488bd948") ||
        !iron::sidecar::pin(image, 0x13e0570, "48895c2408574883ec208bfa488bd948")) return 14;
    return add("native_army_tree_v14", callback);
}
}
#ifndef IRON_ARMY_ORGANIZATION_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
#endif
