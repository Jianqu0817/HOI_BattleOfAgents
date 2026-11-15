#include "command_production.hpp"
#include <charconv>
#include <climits>
#include <sstream>
namespace iron { namespace {
std::string error(const char* text) { return std::string("{\"ok\":false,\"error\":\"")+text+"\",\"posted\":false,\"effect_verified\":false}"; }
std::vector<std::string_view> split(std::string_view s) { std::vector<std::string_view> a; while(!s.empty()){auto p=s.find_first_not_of(" \t\r\n");if(p==s.npos)break;s.remove_prefix(p);p=s.find_first_of(" \t\r\n");a.push_back(s.substr(0,p));if(p==s.npos)break;s.remove_prefix(p);}return a; }
template<class T> bool number(std::string_view s,T& n,int base=10){if(base==16&&s.starts_with("0x"))s.remove_prefix(2);if(s.empty())return false;auto r=std::from_chars(s.data(),s.data()+s.size(),n,base);return r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
void line(std::ostream& o,const ProductionLine& l){o<<"{\"handle\":\"0x"<<std::hex<<l.handle<<std::dec<<"\",\"id\":"<<(l.handle>>32)<<",\"type\":"<<static_cast<unsigned>(l.handle)<<",\"priority\":"<<l.priority<<",\"requested_factories\":"<<l.requested<<",\"active_factories\":"<<l.active<<",\"auxiliary_factory_count_raw\":"<<l.auxiliary<<'}';}
void snapshot(std::ostream& o,std::string_view tag,const ProductionSnapshot& s){o<<"{\"country\":\""<<tag<<"\",\"country_index\":"<<s.country<<",\"played\":"<<(s.country==s.played?"true":"false")<<",\"date_raw\":"<<s.date_raw<<",\"paused\":"<<(s.paused?"true":"false")<<",\"lines\":[";long long active=0,requested=0;for(size_t i=0;i<s.lines.size();++i){if(i)o<<',';line(o,s.lines[i]);active+=s.lines[i].active;requested+=s.lines[i].requested;}o<<"],\"active_factories_sum\":"<<active<<",\"requested_factories_sum\":"<<requested<<",\"factory_supply\":null}";}
}
std::string production_command(const ProductionApi& api,std::string_view payload){
 const auto a=split(payload);if(a.empty())return error("expected status, list, factories_build/post or priority_build/post");
 if(a[0]=="status"&&a.size()==1)return "{\"ok\":true,\"operation\":\"native_production_v1\",\"ready\":true,\"normal_command_queue\":true,\"factories_delta\":true,\"queue_priority\":true,\"delta_field\":\"requested_factories\",\"auto_reallocate_other_lines\":true,\"factory_supply_verified\":false,\"construction_enqueue\":false,\"effect_verified\":false}";
 const bool list=a[0]=="list",priority=a[0]=="priority_build"||a[0]=="priority_post",factories=a[0]=="factories_build"||a[0]=="factories_post",post=a[0]=="factories_post"||a[0]=="priority_post";
 if((!list&&!priority&&!factories)||a.size()!=(list?2:6))return error("invalid production payload");
 if(a[1].size()!=3)return error("invalid country tag");for(char c:a[1])if(c<'A'||c>'Z')return error("invalid country tag");
 ProductionSnapshot s;if(!api.read||!api.read(api.context,a[1],s))return error("owned production snapshot unavailable");
 if(s.country!=s.played)return error("requires the current played country");
 if(list){std::ostringstream o;o<<"{\"ok\":true,\"kind\":\"production_snapshot\",\"snapshot\":";snapshot(o,a[1],s);o<<'}';return o.str();}
 int date{},expected{},value{};std::uint64_t handle{};
 if(!number(a[2],date)||!number(a[3],handle,16)||!number(a[4],expected)||!number(a[5],value))return error("invalid date, typed handle or integer");
 if(!s.paused)return error("requires a paused game");if(s.date_raw!=date)return error("date changed since snapshot");
 if(static_cast<unsigned>(handle)!=56&&static_cast<unsigned>(handle)!=57)return error("only military and naval line handles are enabled");
 const ProductionLine* target=nullptr;for(const auto& l:s.lines)if(l.handle==handle){if(target)return error("ambiguous owned line handle");target=&l;}
 if(!target)return error("line is not owned by the current played country");
 if((priority?target->priority:target->requested)!=expected)return error("line changed since snapshot");
 if(priority&&(value<0||value>=static_cast<int>(s.lines.size())))return error("priority outside the current production queue");
 const auto requested=static_cast<long long>(target->requested)+value;
 if(factories&&(requested<0||requested>INT_MAX))return error("requested factories outside integer bounds");
 ProductionCommandResult r;if(!api.command||!api.command(api.context,*target,priority,value,post,r))return error("native command construction or field verification failed");
 std::ostringstream o;o<<"{\"ok\":"<<(r.constructed_verified&&r.can_execute&&(!post||r.queue_accepted)?"true":"false")<<",\"constructed_verified\":"<<(r.constructed_verified?"true":"false")<<",\"can_execute\":"<<(r.can_execute?"true":"false")<<",\"posted\":"<<(r.posted?"true":"false")<<",\"queue_accepted\":"<<(r.queue_accepted?"true":"false")<<",\"effect_verified\":false,\"delta_field\":\"requested_factories\",\"auto_reallocate_other_lines\":true,\"before\":";snapshot(o,a[1],s);o<<",\"target\":";line(o,*target);o<<",\"value\":"<<value<<",\"readback_required\":true}";return o.str();
}
}
