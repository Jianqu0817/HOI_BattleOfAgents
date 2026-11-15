#include "command_politics.hpp"
#include <algorithm>
#include <charconv>
#include <sstream>
namespace iron { namespace {
std::string error(const char* message){return std::string("{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\"")+message+"\"}";}
std::vector<std::string_view> split(std::string_view s){std::vector<std::string_view>a;while(!s.empty()){auto p=s.find_first_not_of(" \t\r\n");if(p==s.npos)break;s.remove_prefix(p);p=s.find_first_of(" \t\r\n");a.push_back(s.substr(0,p));if(p==s.npos)break;s.remove_prefix(p);}return a;}
template<class T>bool number(std::string_view s,T& n){auto r=std::from_chars(s.data(),s.data()+s.size(),n);return r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
bool ident(std::string_view s){if(s.empty()||s.size()>127)return false;for(char c:s)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'))return false;return true;}
void law(std::ostream&o,const Law&l){o<<"{\"id\":\""<<l.id<<"\",\"slot\":\""<<l.slot<<"\",\"owned\":"<<(l.owned?"true":"false")<<",\"purchase_cost_raw\":"<<l.cost_raw<<",\"removal_cost_raw\":"<<l.removal_raw<<'}';}
void snapshot(std::ostream&o,std::string_view tag,const PoliticsSnapshot&s){o<<"{\"country\":\""<<tag<<"\",\"country_index\":"<<s.country<<",\"played\":"<<(s.country==s.played?"true":"false")<<",\"date_raw\":"<<s.date_raw<<",\"paused\":"<<(s.paused?"true":"false")<<",\"political_power_raw\":"<<s.political_power_raw<<",\"fixed_point_scale\":100000,\"laws\":[";for(size_t i=0;i<s.laws.size();++i){if(i)o<<',';law(o,s.laws[i]);}o<<"]}";}
const Law* find(const PoliticsSnapshot&s,std::string_view id){const Law*found=nullptr;for(const auto&l:s.laws)if(l.id==id){if(found)return nullptr;found=&l;}return found;}
bool cost(const Law&old,const Law&next,std::int64_t&out){if(next.cost_raw<0||(old.removal_raw>0&&next.cost_raw>INT64_MAX-old.removal_raw))return false;out=std::max<std::int64_t>(0,next.cost_raw+old.removal_raw);return true;}
}
std::string politics_command(const PoliticsApi&api,std::string_view payload){
 auto a=split(payload);if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"" IRON_POLITICS_OPERATION "\",\"ready\":" IRON_POLITICS_VALIDATION_JSON ",\"abi_ready\":true,\"live_validated\":" IRON_POLITICS_VALIDATION_JSON ",\"law_replace\":true,\"advisors\":false,\"decisions\":false,\"normal_command_queue\":true,\"effect_verified\":false}";
 bool list=!a.empty()&&a[0]=="list",quote=!a.empty()&&a[0]=="law_quote",build=!a.empty()&&a[0]=="law_build",post=!a.empty()&&a[0]=="law_post";
 if((!list&&!quote&&!build&&!post)||a.size()!=(list?2:quote?4:7))return error("expected list TAG, law_quote TAG OLD NEW, law_build/post TAG DATE OLD NEW PP_RAW COST_RAW");
 if(a[1].size()!=3||!std::all_of(a[1].begin(),a[1].end(),[](char c){return c>='A'&&c<='Z';}))return error("invalid country tag");
 PoliticsSnapshot s;if(!api.read||!api.read(api.context,a[1],s))return error("validated politics snapshot unavailable");if(s.country!=s.played)return error("requires current played country");
 if(list){std::ostringstream o;o<<"{\"ok\":true,\"snapshot\":";snapshot(o,a[1],s);o<<'}';return o.str();}
 if(!s.paused)return error("requires paused game");int date{};std::int64_t expected_pp{},expected_cost{};auto oldid=a[quote?2:3],nextid=a[quote?3:4];
 if(!ident(oldid)||!ident(nextid))return error("invalid law identifier");if(!quote&&(!number(a[2],date)||!number(a[5],expected_pp)||!number(a[6],expected_cost)))return error("invalid date or raw cost");
 if(!quote&&date!=s.date_raw)return error("date changed since snapshot");if(!quote&&expected_pp!=s.political_power_raw)return error("political power changed since snapshot");
 const auto*old=find(s,oldid);const auto*next=find(s,nextid);if(!old||!next)return error("law identifier not in validated runtime database");if(!old->owned||next->owned||old->slot!=next->slot||old->group!=next->group)return error("requires owned old and unowned new law in same slot");
 std::int64_t total{};if(!cost(*old,*next,total))return error("invalid runtime law cost");if(!quote&&expected_cost!=total)return error("law cost changed since quote");
 PoliticsResult r;if(!api.command||!api.command(api.context,s.country,*old,*next,post,r)||!r.constructed_verified)return error("native construction or field verification failed");
 std::ostringstream o;o<<"{\"ok\":"<<(r.can_execute&&(!post||r.queue_accepted)?"true":"false")<<",\"constructed_verified\":true,\"can_execute\":"<<(r.can_execute?"true":"false")<<",\"posted\":"<<(r.posted?"true":"false")<<",\"queue_accepted\":"<<(r.queue_accepted?"true":"false")<<",\"effect_verified\":false,\"readback_required\":true,\"cost_raw\":"<<total<<",\"affordability_cost_raw\":"<<(next->cost_raw+std::max<std::int64_t>(0,old->removal_raw))<<",\"before\":";snapshot(o,a[1],s);o<<",\"old\":";law(o,*old);o<<",\"new\":";law(o,*next);o<<'}';return o.str();
}
}
