#pragma once

#include <windows.h>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

namespace iron::air_v6_inventory {
template<class T> inline bool read(std::uintptr_t p, T& value) {
    SIZE_T got{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), &value, sizeof(value), &got) && got == sizeof(value);
}
inline std::string error(const char* message) { return std::string("{\"ok\":false,\"error\":\"") + message + "\"}"; }
inline std::vector<std::string_view> words(std::string_view text) {
    std::vector<std::string_view> out;
    while (!text.empty()) {
        const auto p = text.find_first_not_of(" \r\n\t"); if (p == text.npos) break;
        text.remove_prefix(p); const auto n = text.find_first_of(" \r\n\t"); out.push_back(text.substr(0, n));
        if (n == text.npos) break; text.remove_prefix(n);
    }
    return out;
}
inline bool number(std::string_view text, unsigned& out) {
    const auto result = std::from_chars(text.data(), text.data() + text.size(), out);
    return result.ec == std::errc{} && result.ptr == text.data() + text.size();
}
inline bool array(std::uintptr_t address, std::vector<std::uintptr_t>& out) {
    std::uintptr_t data{}; int capacity{}, count{};
    if (!read(address, data) || !read(address + 8, capacity) || !read(address + 12, count) || count < 0 ||
        count > 200000 || capacity < count || capacity > 1000000 || (count && !data)) return false;
    out.resize(count); SIZE_T got{};
    return !count || (ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data), out.data(), out.size() * 8, &got) && got == out.size() * 8);
}
inline bool typed(std::uintptr_t image, std::uintptr_t pointer, std::uintptr_t vtable) {
    std::uintptr_t actual{}; return pointer && read(pointer, actual) && actual == image + vtable;
}
struct Country { std::uintptr_t state{}, pointer{}; int index{}, played{}; };
inline bool country(std::uintptr_t image, std::string_view tag, Country& result) {
    if (tag.size() != 3) return false;
    for (char c : tag) if (c < 'A' || c > 'Z') return false;
    struct NativeString { char text[16]; std::uint64_t size, capacity; } name{};
    memcpy(name.text, tag.data(), 3); name.size = 3; name.capacity = 15;
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    using Lookup = void* (__fastcall*)(const void*);
    reinterpret_cast<Parse>(image + 0x1168ae0)(native_tag.data(), &name);
    memcpy(&result.index, native_tag.data(), 4);
    std::vector<std::uintptr_t> table;
    if (result.index <= 0 || !read(image + 0x33dd6b0, result.state) || !result.state ||
        !read(result.state + 0x520, result.played) || !array(result.state + 0x310, table) ||
        static_cast<std::size_t>(result.index) >= table.size()) return false;
    result.pointer = table[result.index];
    const auto native = reinterpret_cast<std::uintptr_t>(reinterpret_cast<Lookup>(image + 0xc07690)(native_tag.data()));
    int actual{};
    return native == result.pointer && typed(image, native, 0x2864730) && read(native + 8, actual) && actual == result.index;
}
struct Wing { std::uintptr_t pointer{},pool{}; std::uint64_t handle{},base{},destination{}; unsigned day{},intensity{},count{}; };
inline bool wings(std::uintptr_t image,const Country& owner,std::vector<Wing>& out) {
    std::uintptr_t manager{}; std::vector<std::uintptr_t> countries,pools;
    if (!read(owner.state+0x690,manager)||!typed(image,manager,0x29d5218)||!array(manager+0x30,countries)||static_cast<std::size_t>(owner.index)>=countries.size()) return false;
    auto strategic=countries[owner.index]; if (!strategic) return true;
    if (!typed(image,strategic,0x29d50f8)||!array(strategic+0x58,pools)) return false;
    for(auto pool:pools) { std::uintptr_t actual{}; std::vector<std::uintptr_t> members; std::uint64_t base{};
        if(!typed(image,pool,0x29f77d8)||!read(pool+0x40,actual)||actual!=strategic||!read(pool+0x18,base)||!array(pool+0x28,members))return false;
        for(auto p:members) { Wing w;w.pointer=p;w.pool=pool;w.base=base; unsigned char day{};
            if(!typed(image,p,0x29f7748)||!read(p+0x18,w.handle)||!w.handle||!read(p+0x38,actual)||actual!=pool||!read(p+0xa8,day)||!read(p+0xac,w.intensity)||!read(p+0x48,w.destination)||!read(p+0x7c,w.count))return false;
            w.day=day;out.push_back(w);
        }
    }return true;
}
struct Base {std::uintptr_t pointer{};std::uint64_t handle{};unsigned region{},kind{};};
inline bool bases(std::uintptr_t image,const Country& owner,std::vector<Base>& out) {
    std::uintptr_t manager{};std::vector<std::uintptr_t> table;
    if(!read(owner.state+0x690,manager)||!typed(image,manager,0x29d5218)||!array(manager+0x90,table))return false;
    for(std::size_t i=0;i<table.size();++i) {auto p=table[i];if(!p)continue;Base b;b.pointer=p;std::uintptr_t region{};
        if(!typed(image,p,0x29d50a0)||!read(p+8,b.handle)||!b.handle||!read(p+0x68,region)||!typed(image,region,0x29b4d58)||!read(region+0x58,b.region)||b.region!=i||!read(p+0x7c,b.kind)||b.kind!=0)return false;
        out.push_back(b);
    }return true;
}
inline bool handle(std::string_view s,std::uint64_t& n) {if(s.starts_with("0x"))s.remove_prefix(2);else return false;auto r=std::from_chars(s.data(),s.data()+s.size(),n,16);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
inline void wing_json(std::ostringstream& out,const Wing& w) {out<<"{\"handle\":\"0x"<<std::hex<<w.handle<<"\",\"base_handle\":\"0x"<<w.base<<"\",\"destination_handle\":\"0x"<<w.destination<<std::dec<<"\",\"daynight\":"<<w.day<<",\"intensity\":"<<w.intensity<<",\"aircraft_count\":"<<w.count<<'}';}
}
