#pragma once
#include "air_v6_inventory.hpp"

#include <algorithm>
#include <unordered_set>

namespace iron::navy_organization_inventory {
using namespace iron::air_v6_inventory;
using Address = std::uintptr_t;
using Handle = std::uint64_t;

struct TaskForce {
    Address pointer{};
    Handle id{};
    int logical_country{};
    std::vector<Handle> ships;
};

struct Fleet {
    Address pointer{};
    Handle id{}, theatre{};
    bool reserve{};
    std::vector<TaskForce> tasks;
};

inline bool paused_at(Address image, const Country& owner, unsigned date, Address& clock) {
    unsigned current{};
    int player{};
    unsigned char paused{};
    return date && read(owner.state+0x468,current) && current==date
        && read(owner.state+0x520,player) && player==owner.index
        && read(image+0x33ddb10,clock) && typed(image,clock,0x29e58d8)
        && read(clock+0x6c1,paused) && paused==1;
}

inline const char* inventory_error(Address image, const Country& owner, std::vector<Fleet>& result) {
    std::vector<Address> fleet_list;
    std::unordered_set<Handle> fleet_ids, task_ids, ship_ids;
    if (!array(owner.pointer+0x278,fleet_list)) return "own fleet catalogue unavailable";
    using TheatreGetter=Address (__fastcall*)(Address);
    const auto get_theatre=reinterpret_cast<TheatreGetter>(image+0xdb72a0);
    const auto is_reserve=reinterpret_cast<bool (__fastcall*)(Address)>(image+0xdbe060);
    for (auto pointer:fleet_list) {
        Fleet fleet;
        fleet.pointer=pointer;
        Address country_pointer{};
        std::vector<Address> tasks;
        if (!typed(image,pointer,0x29df3d8) || !read(pointer+8,fleet.id) || !fleet.id
            || !fleet_ids.insert(fleet.id).second || !read(pointer+0xa8,country_pointer)
            || country_pointer!=owner.pointer || !array(pointer+0xb8,tasks)) return "own fleet identity or task array differs";
        // The stock constructor uses the theatre getter and the returned CRef,
        // without narrowing the concrete theatre type.
        const auto theatre=get_theatre(pointer);
        if (theatre && !read(theatre+8,fleet.theatre)) return "normal naval theatre identity unavailable";
        if (!(fleet.theatre>>32)) fleet.theatre=0;
        fleet.reserve=is_reserve(pointer);
        for (auto task_pointer:tasks) {
            TaskForce task;
            task.pointer=task_pointer;
            Address parent{};
            std::vector<Address> ships;
            if (!typed(image,task_pointer,0x29df900) || !read(task_pointer+0x18,task.id) || !task.id
                || !task_ids.insert(task.id).second || !read(task_pointer+0x340,parent) || parent!=pointer
                || !read(task_pointer+0x1d8,task.logical_country) || !array(task_pointer+0x348,ships)) return "own task force identity, parent or ship array differs";
            for (auto ship:ships) {
                Handle id{};
                Address task_parent{};
                if (!typed(image,ship,0x29d4888) || !read(ship+8,id) || !id || !ship_ids.insert(id).second
                    || !read(ship+0x728,task_parent) || task_parent!=task_pointer) return "own ship identity or task force parent differs";
                task.ships.push_back(id);
            }
            fleet.tasks.push_back(std::move(task));
        }
        result.push_back(std::move(fleet));
    }
    return nullptr;
}

inline bool handles(std::string_view csv, std::vector<Handle>& result) {
    if (csv=="-") return true;
    std::unordered_set<Handle> seen;
    while (!csv.empty()) {
        const auto delimiter=csv.find(',');
        Handle parsed{};
        if (!handle(csv.substr(0,delimiter),parsed) || !parsed || !seen.insert(parsed).second) return false;
        result.push_back(parsed);
        if (delimiter==csv.npos) return true;
        csv.remove_prefix(delimiter+1);
    }
    return false;
}

inline bool membership_matches(const Fleet& fleet, const std::vector<Handle>& expected) {
    return fleet.tasks.size()==expected.size() && std::equal(fleet.tasks.begin(),fleet.tasks.end(),expected.begin(),
        [](const TaskForce& task,Handle id){return task.id==id;});
}

inline void write_handle(std::ostream& out, Handle id) {
    out << "\"0x" << std::hex << id << std::dec << '"';
}

inline void write_ids(std::ostream& out, const std::vector<Handle>& values) {
    out << '[';
    for (std::size_t i=0;i<values.size();++i) {
        if (i) out << ',';
        write_handle(out,values[i]);
    }
    out << ']';
}

inline void write_inventory(std::ostream& out, const Country& owner, const std::vector<Fleet>& fleets) {
    out << '[';
    for (std::size_t i=0;i<fleets.size();++i) {
        if (i) out << ',';
        const auto& fleet=fleets[i];
        out << "{\"fleet_handle\":";
        write_handle(out,fleet.id);
        out << ",\"theatre_handle\":";
        write_handle(out,fleet.theatre);
        out << ",\"reserve\":" << fleet.reserve << ",\"task_forces\":[";
        for (std::size_t j=0;j<fleet.tasks.size();++j) {
            if (j) out << ',';
            const auto& task=fleet.tasks[j];
            out << "{\"task_force_handle\":";
            write_handle(out,task.id);
            out << ",\"selectable_owner\":" << (task.logical_country==owner.index) << ",\"ships\":";
            write_ids(out,task.ships);
            out << '}';
        }
        out << "]}";
    }
    out << ']';
}

}  // namespace iron::navy_organization_inventory
