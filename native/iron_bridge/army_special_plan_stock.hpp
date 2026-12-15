#pragma once

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <sstream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "army_organization_native_reader.hpp"
#include "game_build.hpp"
#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace iron::stock_army_plan {
using Address = std::uintptr_t;
using Handle = std::uint64_t;

Address image{};

template<class T>
bool read(Address address,T& value) {
    SIZE_T copied{};
    return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(address),&value,sizeof(value),&copied)
        && copied==sizeof(value);
}

template<class T>
bool list_at(Address field,std::vector<T>& values) {
    Address data{};
    int capacity{}, count{};
    if (!read(field,data) || !read(field+8,capacity) || !read(field+12,count)
        || count<0 || count>200000 || capacity<count || (count && !data)) return false;
    values.resize(count);
    SIZE_T copied{};
    return !count || (ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(data),values.data(),
                                       values.size()*sizeof(T),&copied) && copied==values.size()*sizeof(T));
}

bool typed(Address address,Address table) {
    Address actual{};
    return address && read(address,actual) && actual==image+table;
}

template<class T>
bool resolve_number(std::string_view value,T& out,int base=10) {
    if (base==16) {
        if (!value.starts_with("0x")) return false;
        value.remove_prefix(2);
    }
    auto result = std::from_chars(value.data(),value.data()+value.size(),out,base);
    return result.ec==std::errc{} && result.ptr==value.data()+value.size();
}

std::vector<std::string_view> words(std::string_view text) {
    std::vector<std::string_view> result;
    while (!text.empty()) {
        const auto start=text.find_first_not_of(' ');
        if (start==text.npos) break;
        text.remove_prefix(start);
        const auto end=text.find(' ');
        result.push_back(text.substr(0,end));
        if (end==text.npos) break;
        text.remove_prefix(end+1);
    }
    return result;
}

std::string error(std::string_view message) {
    return "{\"ok\":false,\"posted\":false,\"error\":\""+std::string(message)+"\"}";
}

bool paused_actor(const iron::NativeArmySnapshot& own,Address& clock) {
    Address state{};
    int date{}, country{};
    unsigned char paused{};
    return own.paused && read(image+0x33dd6b0,state) && state
        && read(state+0x468,date) && date==own.date_raw
        && read(state+0x520,country) && country==own.country
        && read(image+0x33ddb10,clock) && typed(clock,0x29e58d8)
        && read(clock+0x6c1,paused) && paused==1;
}

using FindOrder = Address (__fastcall*)(Address,int);
using OrderForMember = Address (__fastcall*)(Address);
using ValidProvince = bool (__fastcall*)(Address,Address);

struct ProvinceDirectory {
    Address data{};
    int count{};
    bool load() {
        Address state{};
        return read(image+0x33dd6b0,state) && state && read(state+0x2b0,data) && data
            && read(state+0x2bc,count) && count>0 && count<=100000;
    }
    Address get(int id) const {
        Address province{};
        int raw_id{};
        if (id<=0 || id>=count || !read(data+static_cast<Address>(id)*8,province)
            || !typed(province,0x29ee358) || !read(province+0xa4,raw_id) || raw_id!=id) return 0;
        return province;
    }
};

bool unit_offered(Address unit,Address group,bool requires_paratrooper) {
    Address template_at{}, table{}, valid_at{}, derived_at{};
    unsigned subtype{};
    unsigned char permits{};
    if (!read(unit+8,subtype) || (subtype!=0 && subtype!=13)
        || (requires_paratrooper && (!read(unit+0x138,template_at) || !template_at
                                     || !read(template_at+0x5b5,permits) || !permits))
        || !read(unit,table) || !read(table+0x28,valid_at) || !valid_at) return false;
    using IsSelectable = bool (__fastcall*)(Address);
    using Derived = Address (__fastcall*)(Address);
    if (!reinterpret_cast<IsSelectable>(valid_at)(unit)) return false;
    if (subtype==0) {
        if (!read(table+0x40,derived_at) || !derived_at) return false;
        const auto derived = reinterpret_cast<Derived>(derived_at)(unit);
        if (!derived || reinterpret_cast<IsSelectable>(image+0xce5ff0)(derived)) return false;
    }
    if (reinterpret_cast<OrderForMember>(image+0xc44d20)(unit+0xb8)) return false;
    const auto old = reinterpret_cast<OrderForMember>(image+0xc45310)(unit+0xb8);
    Address assigned_group{};
    unsigned kind{};
    return !old || (read(old+0x30,kind) && kind==5 && read(old+0x38,assigned_group) && assigned_group==group);
}

void handle_json(std::ostream& out,Handle handle) {
    out << "\"0x" << std::hex << handle << std::dec << "\"";
}

void handles_json(std::ostream& out,const std::vector<Handle>& handles) {
    out << '[';
    for (std::size_t index=0;index<handles.size();++index) {
        if (index) out << ',';
        handle_json(out,handles[index]);
    }
    out << ']';
}

template<class Army>
bool find_units(std::string_view value,const iron::NativeArmySnapshot& state,const Army& army,
                std::vector<Address>& selected,std::vector<Handle>& handles) {
    while (!value.empty()) {
        const auto comma=value.find(',');
        Handle handle{};
        if (!resolve_number(value.substr(0,comma),handle,16) || !std::binary_search(army.offered.begin(),army.offered.end(),handle)
            || (!handles.empty() && handles.back()>=handle)) return false;
        const auto unit=std::lower_bound(state.units.begin(),state.units.end(),handle,[](const auto& row,Handle key){return row.handle<key;});
        if (unit==state.units.end() || unit->handle!=handle || unit->army_handle!=army.entry->handle) return false;
        handles.push_back(handle);
        selected.push_back(unit->pointer);
        if (comma==value.npos) break;
        value.remove_prefix(comma+1);
        if (value.empty()) return false;
    }
    return !selected.empty();
}

template<class Visitor>
bool visit_registered_orders(const iron::NativeArmyGroup& group,Visitor&& accept) {
    const auto find = reinterpret_cast<FindOrder>(image+0xc402a0);
    std::unordered_set<Address> seen;
    const auto visit = [&](auto&& self,Address order)->bool {
        if (seen.contains(order)) return true;
        int id{};
        unsigned kind{};
        Address owner{};
        if (!typed(order,0x2a026e8) || !read(order+0x244,id) || id<=0 || find(group.pointer,id)!=order
            || !read(order+0x38,owner) || owner!=group.pointer || !read(order+0x30,kind)) return false;
        seen.insert(order);
        if (!accept(order,id,kind)) return false;
        for (Address link:{0x1f8,0x2d0}) {
            std::vector<Address> orders;
            if (!list_at(order+link,orders)) return false;
            for (Address next:orders)
                if (!self(self,next)) return false;
        }
        return true;
    };
    for (Address link:{0x98,0xb0,0xc8}) {
        std::vector<Address> orders;
        if (!list_at(group.pointer+link,orders)) return false;
        for (Address order:orders)
            if (!visit(visit,order)) return false;
    }
    return true;
}

}
