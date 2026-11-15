#define IRON_DIVISION_TEMPLATE_TEST_HOST
#include "division_template_edit_v10_sidecar.cpp"
#include <iostream>
#include <map>
#include <stdexcept>
namespace {
using iron::division_template::A;
A image{}, country{}, state{}, clock_ptr{}, source{}, draft{}, unit{};
std::array<unsigned char, 0x248> draft_data{};
std::vector<A> templates, units, regiments, support, working_support, working_regiments, definitions;
std::map<std::uint64_t, A> resolved;
int allocations{}, destroys{}, posts{}, changes{}, ctor_count{};
std::int64_t xp = 40 * 32768, cost = 1000000;
bool unlocked = true;
std::map<int, unsigned char> recorded_selector_al;
bool editable = true, deletable = true, gui_save = true, command_can = true, corrupt_ctor = false, probe_drift = false;
template<class T> void put(A at, T value) { memcpy(reinterpret_cast<void*>(at), &value, sizeof(value)); }
void check(bool value, const char* why) { if (!value) throw std::runtime_error(why); }
void str(A at, const std::string& value) { check(value.size() <= 15, "inline fixture string"); memset(reinterpret_cast<void*>(at), 0, 32); memcpy(reinterpret_cast<void*>(at), value.data(), value.size()); put(at + 16, static_cast<std::uint64_t>(value.size())); put(at + 24, std::uint64_t{15}); }
void arr(A at, const std::vector<A>& values) { put(at, reinterpret_cast<A>(values.data())); put(at + 8, static_cast<int>(values.size())); put(at + 12, static_cast<int>(values.size())); }
void grid(A at, const std::vector<A>& values) { put(at, short{1}); put(at + 2, short{5}); put(at + 8, reinterpret_cast<A>(values.data())); put(at + 16, static_cast<int>(values.size())); put(at + 20, static_cast<int>(values.size())); }
void sync() { arr(country + 0x1b8, templates); arr(country + 0x290, units); put(country + 0x1810, xp); }
void* parse(void* out, const void*) { put(reinterpret_cast<A>(out), int{1}); return out; }
void* lookup(const void*) { return reinterpret_cast<void*>(country); }
void* resolve(const std::uint64_t* id) { return reinterpret_cast<void*>(resolved[*id]); }
void* experience(void*) { return reinterpret_cast<void*>(country + 0x1800); }
std::int64_t* fixed(std::int64_t* out, const void* p) { std::int64_t q15{}; memcpy(&q15, p, 8); *out = q15 * 100000 / 32768; return out; }
bool edit_gate(void*) { return editable; }
bool delete_gate(void*, void*, void*) { return deletable; }
void* allocate(std::size_t size) { check(size == 0x288, "Update command size, not Create"); ++allocations; return new unsigned char[size]{}; }
void* model_ctor(void* out, const int* tag, unsigned char flag) { ++ctor_count; check(*tag == 1 && !flag, "model ctor args"); const A p = reinterpret_cast<A>(out); put(p, int{2}); put(p + 4, *tag); put(p + 8, draft); return out; }
void select(void* model, void* data, void* referenced) { check(reinterpret_cast<A>(data) == source + 0x18 && reinterpret_cast<A>(referenced) == source, "source selection"); memcpy(draft_data.data(), data, draft_data.size()); working_support = support; working_regiments = regiments; grid(draft + 0x68, working_support); grid(draft + 0x48, working_regiments); put(reinterpret_cast<A>(model) + 0x8d0, source); }
int slot(void*, const void* position, int kind) { const auto xy = reinterpret_cast<const short*>(position); const auto& values = kind ? working_support : working_regiments; if (xy[0] != 0 || xy[1] < 0 || xy[1] > 4) return 4; return static_cast<std::size_t>(xy[1]) < values.size() && values[xy[1]] ? 0 : 1; }
void* empty() { static unsigned char value[0x20]{}; return value; }
bool offered(void* data, void* def, const int* tag, int kind, const int* position, void* old) {
    check(reinterpret_cast<A>(data) == draft && *tag == 1 && old, "selector draft/country/existing definition");
    const auto p = reinterpret_cast<A>(def);
    if (!recorded_selector_al.empty()) { int id{}; memcpy(&id, reinterpret_cast<void*>(p + 8), 4); return recorded_selector_al.at(id) != 0; }
    std::string key;
    check(iron::division_template::native_string(p + 0x18, key), "selector fixture identity");
    const auto xy = reinterpret_cast<const short*>(position); check(xy[0] == 0 && xy[1] >= 0 && xy[1] <= 4, "packed selector position ABI");
    if (!unlocked || key == "blocked") return false;
    if (!kind) return true;
    const auto q = reinterpret_cast<A>(old);
    int candidate{}, original{}; memcpy(&candidate, reinterpret_cast<void*>(p + 8), 4); memcpy(&original, reinterpret_cast<void*>(q + 8), 4);
    if (candidate == original) return false;
    for (A v : working_support) if (v == p && v != q) return false;
    return true;
}
unsigned char is_support(void* def) {
    int group{}; memcpy(&group, reinterpret_cast<unsigned char*>(def) + 0x5a4, 4);
    return static_cast<unsigned char>(group == 0x2f9c);
}
void set_support(void*, const void* pos, void* def) { const auto y = reinterpret_cast<const short*>(pos)[1]; if (static_cast<std::size_t>(y) == working_support.size()) working_support.push_back(reinterpret_cast<A>(def)); else working_support[y] = reinterpret_cast<A>(def); grid(draft + 0x68, working_support); }
void set_regiment(void*, const void* pos, void* def, unsigned char flag) { check(flag == 1, "normal regiment setter flag"); const auto y = reinterpret_cast<const short*>(pos)[1]; if (static_cast<std::size_t>(y) == working_regiments.size()) working_regiments.push_back(reinterpret_cast<A>(def)); else working_regiments[y] = reinterpret_cast<A>(def); grid(draft + 0x48, working_regiments); }
void remove_regiment(void*, const void* pos) { const auto y = reinterpret_cast<const short*>(pos)[1]; working_regiments.erase(working_regiments.begin() + y); grid(draft + 0x48, working_regiments); }
void remove_support(void*, const void* position) { ++changes; const auto xy = reinterpret_cast<const short*>(position); working_support.erase(working_support.begin() + xy[1]); grid(draft + 0x68, working_support); }
bool save_gate(void*, void* text) { check(text == nullptr, "normal GUI optional reason"); return gui_save; }
std::int64_t* diff(std::int64_t* out, void* old_data, void*, const int* tag) { check((reinterpret_cast<A>(old_data) == source + 0x18 || reinterpret_cast<A>(old_data) == draft) && *tag == 1, "normal forward/reverse diff quote source/tag"); *out = cost; return out; }
void model_destroy(void*) {}
void* update_ctor(void* out, void* data, std::int64_t quote, const int* tag, void* target) {
    const A p = reinterpret_cast<A>(out); check(reinterpret_cast<A>(data) == draft && quote == cost && *tag == 1 && reinterpret_cast<A>(target) == source, "same-template Update ctor args");
    put(p, image + 0x2a26e38); memcpy(reinterpret_cast<void*>(p + 0x28), data, 0x248);
    put(p + 0x270, std::uint64_t{0x100000034}); put(p + 0x278, corrupt_ctor ? 2 : *tag); put(p + 0x280, quote);
    if (probe_drift) put(source + 0x230, int{123});
    return out;
}
bool can(void*) { return command_can && xp * 100000 / 32768 >= cost; }
void* destroy(void* p, unsigned flag) { check(flag == 1, "normal destroy flags"); ++destroys; delete[] reinterpret_cast<unsigned char*>(p); return p; }
void* queue(void*) { return reinterpret_cast<void*>(country); }
bool post(void*, void* command, unsigned char flag) {
    ++posts; check(!flag, "normal queue flag");
    memcpy(reinterpret_cast<void*>(source + 0x18), reinterpret_cast<void*>(reinterpret_cast<A>(command) + 0x28), 0x248);
    support = working_support, working_regiments, definitions; grid(source + 0x18 + 0x68, support);
    xp -= cost * 32768 / 100000; sync(); destroy(command, 1); return true;
}
}
void* DivisionTemplateTestFunction(A rva) {
    switch (rva) {
    case 0x1168ae0: return reinterpret_cast<void*>(&parse);
    case 0xc07690: return reinterpret_cast<void*>(&lookup);
    case 0x2284870: return reinterpret_cast<void*>(&resolve);
    case 0x7171e0: return reinterpret_cast<void*>(&experience);
    case 0x2572db0: return reinterpret_cast<void*>(&fixed);
    case 0xbf57f0: return reinterpret_cast<void*>(&edit_gate);
    case 0x726e60: return reinterpret_cast<void*>(&delete_gate);
    case 0x172ac10: return reinterpret_cast<void*>(&model_ctor);
    case 0x1730320: return reinterpret_cast<void*>(&select);
    case 0x172c5f0: return reinterpret_cast<void*>(&slot);
    case 0xbf1d50: return reinterpret_cast<void*>(&empty);
    case 0x10a28b0: return reinterpret_cast<void*>(&is_support);
    case 0xbf5340: return reinterpret_cast<void*>(&offered);
    case 0x172fb70: return reinterpret_cast<void*>(&set_support);
    case 0x172fa00: return reinterpret_cast<void*>(&set_regiment);
    case 0x172f640: return reinterpret_cast<void*>(&remove_regiment);
    case 0x172f680: return reinterpret_cast<void*>(&remove_support);
    case 0x172dd50: return reinterpret_cast<void*>(&save_gate);
    case 0x172cb90: return reinterpret_cast<void*>(&diff);
    case 0x172ae00: return reinterpret_cast<void*>(&model_destroy);
    case 0x25a01dc: return reinterpret_cast<void*>(&allocate);
    case 0x1c2bc60: return reinterpret_cast<void*>(&update_ctor);
    case 0x138c690: return reinterpret_cast<void*>(&destroy);
    case 0x1c2dd90: return reinterpret_cast<void*>(&can);
    case 0xb8e400: return reinterpret_cast<void*>(&queue);
    case 0x22c4250: return reinterpret_cast<void*>(&post);
    default: throw std::runtime_error("unexpected engine function");
    }
}
int main() {
    try {
        using iron::division_template_edit::operation;
        image = reinterpret_cast<A>(VirtualAlloc(nullptr, 0x3400000, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE)); check(image != 0, "image");
        memcpy(reinterpret_cast<void*>(image + 0x1168ae0), "\x40\x53\x48\x83\xec\x50\x48\x8b\xd9\x48\x8d\x4c\x24\x30\xe8\xdd\x6e\xfb\xfe\x90", 20);
        memcpy(reinterpret_cast<void*>(image + 0xc07690), "\x48\x89\x5c\x24\x10\x57\x48\x83\xec\x30\x80\x3d\x70\x7f\xa8\x02\x00\x48\x8b\xd9", 20);
        memcpy(reinterpret_cast<void*>(image + 0x2284870), "\x48\x83\xec\x28\x8b\x01\x3d\x68\x12\x00\x00\x76\x24\x48\x8b\x05\x6c\xb3\x27\x01", 20);
        memcpy(reinterpret_cast<void*>(image + 0x7171e0), "\x48\x8b\x81\x88\x15\x00\x00\xc3\xcc\xcc\xcc\xcc\xcc\xcc\xcc\xcc\x48\x8b\x41\x30", 20);
        memcpy(reinterpret_cast<void*>(image + 0x2572db0), "\x40\x53\x48\x83\xec\x30\x4c\x8b\x02\x48\x8b\xd9\x49\x8b\xc0\x48\xc1\xf8\x0f\x48", 20);
        memcpy(reinterpret_cast<void*>(image + 0x726e60), "\x4c\x89\x44\x24\x18\x48\x89\x4c\x24\x08\x55\x53\x56\x57\x41\x54\x41\x55\x41\x56", 20);
        memcpy(reinterpret_cast<void*>(image + 0xbf57f0), "\x40\x53\x48\x83\xec\x20\x48\x8b\xd9\x48\x81\xc1\xd4\x01\x00\x00\x83\x39\x00\x7e", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172ac10), "\x48\x89\x5c\x24\x20\x48\x89\x4c\x24\x08\x55\x56\x57\x48\x83\xec\x20\x41\x0f\xb6", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1730320), "\x48\x89\x5c\x24\x08\x48\x89\x74\x24\x10\x57\x48\x83\xec\x40\x49\x8b\xd8\x48\x8b", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172d120), "\x48\x89\x5c\x24\x18\x48\x89\x74\x24\x20\x55\x57\x41\x56\x48\x8d\x6c\x24\xb9\x48", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172cb90), "\x48\x89\x5c\x24\x10\x48\x89\x74\x24\x18\x48\x89\x7c\x24\x20\x41\x56\x48\x83\xec", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172ae00), "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x20\x48\x8b\xd9\x33\xff\x48\x89\xb9\xd8\x08", 20);
        memcpy(reinterpret_cast<void*>(image + 0x25a01dc), "\x40\x53\x48\x83\xec\x20\x48\x8b\xd9\xeb\x0f\x48\x8b\xcb\xe8\x9d\xea\x04\x00\x85", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2b7d0), "\x48\x89\x5c\x24\x10\x48\x89\x74\x24\x18\x48\x89\x4c\x24\x08\x57\x48\x83\xec\x30", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2b8f0), "\x48\x89\x4c\x24\x08\x53\x48\x83\xec\x30\x48\x8b\xd9\xc6\x41\x08\x00\xc7\x41\x0c", 20);
        memcpy(reinterpret_cast<void*>(image + 0x138c640), "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x20\x48\x8d\x05\xa7\xa8\x69\x01\x48\x8b\xf9", 20);
        memcpy(reinterpret_cast<void*>(image + 0x244930), "\x40\x53\x48\x83\xec\x20\x48\x8d\x05\x63\xab\x55\x02\x48\x8b\xd9\x48\x89\x01\xf6", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2bd70), "\x48\x89\x5c\x24\x08\x48\x89\x74\x24\x10\x57\x48\x81\xec\x70\x02\x00\x00\x48\x8b", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2dbf0), "\x48\x89\x5c\x24\x10\x48\x89\x74\x24\x20\x57\x48\x83\xec\x20\x33\xc0\x48\x8b\xf9", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2dce0), "\x40\x53\x48\x83\xec\x20\x48\x8d\x59\x28\x48\x8b\xcb\xe8\x2e\xd1\xb1\xfe\x84\xc0", 20);
        memcpy(reinterpret_cast<void*>(image + 0xb8e400), "\x48\x8b\x89\x30\x05\x00\x00\x48\x8b\x01\x48\xff\xa0\x88\x00\x00\x00\xcc\xcc\xcc", 20);
        memcpy(reinterpret_cast<void*>(image + 0x22c4250), "\x48\x89\x5c\x24\x08\x55\x56\x57\x48\x8d\xac\x24\x70\xff\xff\xff\x48\x81\xec\x90", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172f2a3), "\x48\x8d\x8c\x24\x88\x00\x00\x00\xe8\x40\xd5\xff\xff\x4c\x8b\x00\x4c\x03\xc3\x48", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1db3e57), "\x48\x8b\xd7\x48\x8b\xc8\xe8\x8e\x7a\xe7\xff\x48\x8b\xf0\xeb\x03\x48\x8b\xf3\xb9", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2c230), "\x49\x8b\xcf\xe8\xa8\xaf\xae\xfe\x48\x8b\xd8\x48\x8b\x95\xc8\x00\x00\x00\x48\x8d", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2c8fd), "\x48\x8d\x48\x18\x48\x89\x5c\x24\x50\xe8\xd5\xdc\xfb\xfe\x8b\x08\x89\x4c\x24\x48", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172c5f0), "\x48\x89\x5c\x24\x20\x55\x56\x41\x54\x41\x55\x41\x57\x48\x83\xec\x30\x4c\x8b\xe9", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172f680), "\x40\x53\x48\x83\xec\x30\x44\x0f\xb7\x42\x02\x48\x8b\xd9\x48\x8b\x49\x08\x41\xb1", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172dd50), "\x48\x89\x5c\x24\x08\x55\x56\x57\x41\x54\x41\x55\x41\x56\x41\x57\x48\x8d\x6c\x24", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2bc60), "\x48\x89\x5c\x24\x10\x48\x89\x74\x24\x18\x48\x89\x4c\x24\x08\x57\x48\x83\xec\x30", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2dd90), "\x48\x89\x6c\x24\x10\x48\x89\x74\x24\x20\x57\x41\x56\x41\x57\x48\x83\xec\x20\x48", 20);
        memcpy(reinterpret_cast<void*>(image + 0x138c690), "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x20\x48\x8d\x05\x97\xa7\x69\x01\x48\x8b\xf9", 20);
        memcpy(reinterpret_cast<void*>(image + 0x3e75bf), "\x0f\xb6\x42\x10\x88\x41\x10\x48\x83\xc2\x18\x48\x83\xc1\x18\xe8\x9d\x81\xd3\xff", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1804750), "\x48\x8d\x54\x24\x40\xe8\x26\xaf\xf2\xff\x48\x83\xc4\x28\xc3\x41\x83\xf9\x02\x75", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172aee4), "\x48\x8b\xcb\x48\x83\xc4\x30\x5b\xe9\xff\x40\x00\x00\x80\x3d\x18\x47\xf6\x01\x00", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172f0c3), "\x4d\x8b\xb7\xd0\x08\x00\x00\x49\x8b\x7f\x08\x49\x8b\xb7\xd8\x08\x00\x00\x4c\x8d", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172f14d), "\xe8\x0e\xcb\x4f\x00\x48\x8b\xf8\xeb\x02\x33\xff\x48\x8b\xd7\x49\x8b\xcf\xe8\x4c", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2de06), "\x48\x8b\xcf\xe8\x62\x6a\x65\x00\x48\x8d\x50\x18\x4c\x8d\x8d\x78\x02\x00\x00\x4c", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2de3a), "\x48\x8d\x4c\x24\x40\x48\x8d\x50\x10\xe8\x68\x4f\x94\x00\x48\x8b\x44\x24\x50\x48", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2d075), "\x48\x8b\xcb\xe8\xf3\x77\x65\x00\x4c\x8d\xbf\x78\x02\x00\x00\x48\x8d\x50\x18\x4d", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2d0b5), "\x48\x8d\x57\x28\x48\x8d\x4e\x18\xe8\x1e\x48\xfc\xfe\x80\x3d\xa0\x32\x8d\x01\x00", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2d17d), "\x48\x8b\x95\xb8\x00\x00\x00\x48\x8d\x8d\xc0\x00\x00\x00\xe8\x10\x7a\x94\x00\x4c", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1043fd0), "\x48\x89\x5c\x24\x18\x48\x89\x7c\x24\x20\x41\x54\x41\x56\x41\x57\x48\x83\xec\x20", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1044404), "\x18\x73\x01\xe8\x44\xc0\x55\x01\x48\x8d\x0d\x0d\x8d\x39\x02\xe8\x04\xc1\x55\x01", 20);
        memcpy(reinterpret_cast<void*>(image + 0xbf5340), "\x48\x89\x5c\x24\x08\x48\x89\x6c\x24\x18\x48\x89\x74\x24\x20\x57\x41\x54\x41\x55", 20);
        memcpy(reinterpret_cast<void*>(image + 0x10a28c0), "\x48\x89\x5c\x24\x10\x48\x89\x6c\x24\x18\x48\x89\x74\x24\x20\x57\x41\x54\x41\x55", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbe72e), "\x48\x8b\x88\x70\x0f\x00\x00\x4c\x8b\x61\x20\x48\x63\x41\x2c\x4d\x8d\x34\xc4\x4c", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbe7bc), "\xe8\x7f\x6b\xf3\xfe\x84\xc0\x0f\x84\x57\x01\x00\x00\x80\xbb\xb4\x01\x00\x00\x00", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbe7c9), "\x80\xbb\xb4\x01\x00\x00\x00\x74\x0a\x41\x0f\xb6\x86\xc3\x05\x00\x00\xeb\x08\x41", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbebf0), "\x48\x8b\x47\x20\x4a\x8b\x3c\xf8\x80\xb9\xb4\x01\x00\x00\x00\x74\x09\x0f\xb6\x87", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbec19), "\x80\xbf\xbf\x05\x00\x00\x00\x0f\x84\x19\x01\x00\x00\x48\x8b\xd3\x48\x8b\xcf\xe8", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbec39), "\x48\x63\xb7\xa8\x05\x00\x00\x8b\x9f\xa4\x05\x00\x00\x48\x8b\xcf\xe8\x62\x3c\x3e", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbec56), "\x48\xb9\x3c\x00\x00\x80\x40\x00\x00\x00\x48\x85\xf1\x0f\x84\xc6\x00\x00\x00\x33", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172fb70), "\x40\x56\x41\x57\x48\x83\xec\x38\x41\x80\x78\x10\x00\x4d\x8b\xc8\x4c\x8b\xf9\x0f", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172fa00), "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x20\x48\x8b\xd9\x41\x0f\xb6\xf9\x48\x8b\x49", 20);
        memcpy(reinterpret_cast<void*>(image + 0x172f640), "\x40\x53\x48\x83\xec\x20\x8b\x12\x48\x8b\xd9\x48\x8b\x49\x08\xe8\x7c\x86\x4c\xff", 20);
        memcpy(reinterpret_cast<void*>(image + 0xbf7cd0), "\x48\x89\x5c\x24\x08\x48\x89\x74\x24\x18\x89\x54\x24\x10\x57\x48\x83\xec\x30\x44", 20);
        memcpy(reinterpret_cast<void*>(image + 0xbf1d50), "\x48\x83\xec\x38\x80\x3d\xb6\xd8\xa9\x02\x00\x48\x8b\x05\x7e\x5e\x7f\x02\x74\x59", 20);
        memcpy(reinterpret_cast<void*>(image + 0x10a28b0), "\x81\xb9\xa4\x05\x00\x00\x9c\x2f\x00\x00\x0f\x94\xc0\xc3\xcc\xcc\x48\x89\x5c\x24", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbe7ec), "\x41\x8b\x86\xa4\x05\x00\x00\x3b\x85\xf0\x05\x00\x00\x0f\x85\x21\x01\x00\x00\x44", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbec40), "\x8b\x9f\xa4\x05\x00\x00\x48\x8b\xcf\xe8\x62\x3c\x3e\xff\x84\xc0\x0f\x85\xd9\x00", 20);
        memcpy(reinterpret_cast<void*>(image + 0xbf535c), "\x80\xba\xbf\x05\x00\x00\x00\x41\x8b\xd9\x48\x8b\xf2\x48\x8b\xe9\x0f\x84\x71\x03", 20);
        memcpy(reinterpret_cast<void*>(image + 0xbf5385), "\x83\xfb\x01\x0f\x85\xa7\x01\x00\x00\x80\xbe\xc1\x05\x00\x00\x00\x0f\x84\x48\x03", 20);
        memcpy(reinterpret_cast<void*>(image + 0xbf56df), "\xb0\x01\xeb\x02\x32\xc0\x4c\x8d\x5c\x24\x40\x49\x8b\x5b\x30\x49\x8b\x6b\x40\x49", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbe79a), "\x48\x89\x54\x24\x28\x48\x8d\x84\x24\xb0\x00\x00\x00\x48\x89\x44\x24\x20\x44\x8b", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbe7ac), "\x44\x8b\x8f\xc4\x05\x00\x00\x4c\x8b\xc6\x49\x8b\xd6\x48\x8b\xcb\xe8\x7f\x6b\xf3", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1cbe7c1), "\x84\xc0\x0f\x84\x57\x01\x00\x00\x80\xbb\xb4\x01\x00\x00\x00\x74\x0a\x41\x0f\xb6", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2d0b5), "\x48\x8d\x57\x28\x48\x8d\x4e\x18\xe8\x1e\x48\xfc\xfe\x80\x3d\xa0\x32\x8d\x01\x00", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2d203), "\x41\xb1\x01\x45\x0f\xb6\xc1\x41\x0f\xb6\xd1\x49\x8b\xcd\xe8\xfa\x77\xb2\xfe\x80", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2d262), "\x48\x8b\xd6\x49\x8b\xcd\xe8\xc3\xf0\xb1\xfe\x48\x8d\x56\x18\x49\x8b\x4d\x70\xe8", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1c2d286), "\x49\x8b\xcd\xe8\xd2\xa0\xae\xfe\x48\x8b\xd6\x48\x8b\xc8\xe8\xb7\x57\x45\xff\x49", 20);
        memcpy(reinterpret_cast<void*>(image + 0x74c3b0), "\x48\x8b\x3c\xda\x48\x39\xaf\xb8\x03\x00\x00\x75\x19\x48\x8b\xcf\xe8\x0b\xbf\x59", 20);
        memcpy(reinterpret_cast<void*>(image + 0x1082ac0), "\x45\x33\xc9\x4c\x8b\xc6\x48\x8d\x54\x24\x20\x48\x8b\x0b\xe8\x5d\xfb\xff\xff\x48", 20);
        alignas(8) unsigned char s[0x600]{}, c[0x1900]{}, clock[0x700]{}, t[0x260]{}, u[0x700]{}, infantry[0x600]{}, engineer[0x600]{}, artillery[0x600]{}, medic[0x600]{}, blocked[0x600]{}, tech[0x40]{};
        state = reinterpret_cast<A>(s); country = reinterpret_cast<A>(c); clock_ptr = reinterpret_cast<A>(clock); source = reinterpret_cast<A>(t); unit = reinterpret_cast<A>(u); draft = reinterpret_cast<A>(draft_data.data());
        A countries[]{0, country}; put(image + 0x33dd6b0, state); put(image + 0x33ddb10, clock_ptr); put(state + 0x468, int{123}); put(state + 0x520, int{1}); put(state + 0x310, reinterpret_cast<A>(countries)); put(state + 0x31c, int{2}); put(country, image + 0x2864730); put(country + 8, int{1}); put(clock_ptr, image + 0x29e58d8); put(clock_ptr + 0x6c1, static_cast<unsigned char>(1));
        put(source, image + 0x29cc350); put(source + 8, std::uint64_t{0x100000034}); put(source + 0x18, image + 0x29cc300); put(source + 0x18 + 0x1d4, int{1}); str(source + 0x20, "步兵师复制"); resolved[0x100000034] = source; templates = {source};
        for (auto row : {std::pair{infantry, "infantry"}, std::pair{engineer, "engineer"}, std::pair{artillery, "artillery"}, std::pair{medic, "medic"}, std::pair{blocked, "blocked"}}) { A p = reinterpret_cast<A>(row.first); put(p, image + 0x2807710); put(p + 8, row.second[0] == 'i' ? 1 : row.second[0] == 'e' ? 2 : row.second[0] == 'a' ? 3 : row.second[0] == 'm' ? 4 : 5); put(p + 0x10, static_cast<unsigned char>(1)); str(p + 0x18, row.second); put(p + 0x5c4, static_cast<unsigned char>(1)); put(p + 0x5a4, row.first == infantry ? int{7} : int{0x2f9c}); put(p + 0x5a8, std::uint64_t{4}); definitions.push_back(p); }
        alignas(8) unsigned char recon[0x600]{}, fighter[0x600]{}, cas[0x600]{}, destroyer[0x600]{}, submarine[0x600]{}, infantry_alt[0x600]{};
        int extra_id = 6;
        for (auto row : {std::pair{infantry_alt, "infantry_alt"}, std::pair{recon, "recon"}, std::pair{fighter, "fighter"}, std::pair{cas, "cas"}, std::pair{destroyer, "destroyer"}, std::pair{submarine, "submarine"}}) {
            const A p = reinterpret_cast<A>(row.first); put(p, image + 0x2807710); put(p + 8, extra_id++); put(p + 0x10, static_cast<unsigned char>(1)); str(p + 0x18, row.second); put(p + 0x5c4, static_cast<unsigned char>(1));
            put(p + 0x5a4, row.first == recon ? int{0x2f9c} : row.first == infantry_alt ? int{7} : int{0}); put(p + 0x5a8, std::uint64_t{4}); definitions.push_back(p);
        }
        put(country + 0xf70, reinterpret_cast<A>(tech)); arr(reinterpret_cast<A>(tech) + 0x20, definitions);
        regiments = {reinterpret_cast<A>(infantry), 0}; support = {reinterpret_cast<A>(engineer), reinterpret_cast<A>(artillery)}; grid(source + 0x18 + 0x48, regiments); grid(source + 0x18 + 0x68, support); sync();
        const std::string build = "build ITA 123 1 0x100000034 4000000 1 0 1 artillery remove 0 -", post_text = "post ITA 123 1 0x100000034 4000000 1 0 1 artillery remove 0 - 1000000";
        auto op = [&](std::string_view text) {
            if (text == "status" || text.starts_with("list ")) return operation(image, text);
            iron::division_template::Snapshot snapshot; std::string error, guard, association;
            check(iron::division_template::snapshot(image, "ITA", 123, snapshot, error), "fixture snapshot");
            check(iron::division_template_edit::inventory_guard(image, snapshot, guard, association), "fixture explicit guard");
            return operation(image, std::string(text) + " " + guard);
        };
        check(operation(image, build + " wrong-guard").find("snapshot guard changed") != std::string::npos, "explicit stale association/composition guard denied");
        check(op("list ITA 123").find("artillery") != std::string::npos, "own active cells and known empty null cell");
        put(reinterpret_cast<A>(artillery) + 0x10, static_cast<unsigned char>(2)); check(op("list ITA 123").find("association inventory unavailable") != std::string::npos, "unknown definition marker is not empty"); put(reinterpret_cast<A>(artillery) + 0x10, static_cast<unsigned char>(1));
        check(op(build).find("army_xp_cost_raw\":1000000") != std::string::npos && posts == 0 && support.size() == 2 && allocations == destroys, "nonmutating normal remove/diff/Update build");
        check(op("build ITA 123 1 0x100000034 4000000 1 0 1 engineer remove 0 -").find("slot/key changed") != std::string::npos, "wrong exact key");
        check(op("build ITA 123 1 0x100000034 4000000 1 9 9 artillery remove 0 -").find("slot/key changed") != std::string::npos, "out of own active slots");
        check(op("build ITA 123 1 0x100000034 3999999 1 0 1 artillery remove 0 -").find("XP changed") != std::string::npos, "stale exact XP");
        check(op("post ITA 123 1 0x100000034 4000000 1 0 1 artillery remove 0 - 0").find("price changed") != std::string::npos && posts == 0, "not assumed free");
        deletable = false; const auto old_ctor = ctor_count; check(op(build).find("can_execute\":true") != std::string::npos && ctor_count > old_ctor, "normal edit remains available when delete is denied"); deletable = true;
        editable = false; check(op(post_text).find("source edit gate") != std::string::npos && posts == 0, "normal source lock"); editable = true;
        gui_save = false; check(op(post_text).find("normal_save_gate\":false") != std::string::npos && posts == 0, "real GUI Save qualification"); gui_save = true;
        command_can = false; check(op(post_text).find("can_execute\":false") != std::string::npos && posts == 0, "normal Update Can"); command_can = true;
        corrupt_ctor = true; check(op(post_text).find("constructor identities") != std::string::npos && posts == 0, "Update country identity"); corrupt_ctor = false;
        cost = 5000000; check(op("post ITA 123 1 0x100000034 4000000 1 0 1 artillery remove 0 - 5000000").find("can_execute\":false") != std::string::npos && posts == 0, "real affordability, not fake zero cost"); cost = 1000000;
        put(unit, image + 0x29d6d98); put(unit + 0x18, std::uint64_t{0x100001269}); put(unit + 0x3b8, source); resolved[0x100001269] = unit + 0x10; units = {unit}; sync();
        check(op(build).find("can_execute\":true") != std::string::npos && posts == 0, "normal independent in-use build with primary reference");
        put(unit + 0x3c0, source); sync(); deletable = false;
        iron::division_template::Snapshot linked_before; std::string linked_error, linked_guard, linked_json;
        check(iron::division_template::snapshot(image, "ITA", 123, linked_before, linked_error) && iron::division_template_edit::inventory_guard(image, linked_before, linked_guard, linked_json), "all primary and secondary links listed");
        put(unit + 0x3c0, A{});
        check(operation(image, build + " " + linked_guard).find("snapshot guard changed") != std::string::npos, "same unit count but changed secondary link rejects stale guard");
        put(unit + 0x3c0, source);
        const std::string catalog = "catalog ITA 123 1 0x100000034 4000000 1 0 2 -";
        check(op(catalog).find("medic") != std::string::npos && op(catalog).find("blocked") == std::string::npos, "country normal offered predicate, not static definition existence");
        const auto normal_catalog = op(catalog);
        check(normal_catalog.find("recon") != std::string::npos && normal_catalog.find("fighter") == std::string::npos && normal_catalog.find("cas") == std::string::npos && normal_catalog.find("destroyer") == std::string::npos && normal_catalog.find("submarine") == std::string::npos && normal_catalog.find("infantry_alt") == std::string::npos, "normal pane group gate excludes candidates whose bf5340 returns true, including live ship/plane counterexample");
        const auto saved_support = support; support.clear(); grid(source + 0x18 + 0x68, support);
        check(op(catalog).find("engineer") != std::string::npos, "engineer comes from normal country array when not already in draft");
        support = saved_support; grid(source + 0x18 + 0x68, support);
        // Exact private Edit7 trace: 100 real country rows, including AL=true
        // aircraft/ships and engineer AL=false because already in this draft.
        struct RecordedRow { int id, group, al, type; const char* key; };
        const RecordedRow recorded[] = {
            {12223, 0, 1, 1, "fighter"},
            {10781, 0, 0, 1, "cv_fighter"},
            {12224, 0, 1, 1, "cas"},
            {12937, 0, 0, 1, "cv_cas"},
            {29037, 0, 1, 1, "nav_bomber"},
            {29042, 0, 0, 1, "cv_nav_bomber"},
            {29047, 0, 0, 1, "suicide_craft"},
            {29052, 0, 0, 1, "cv_suicide_craft"},
            {29057, 0, 1, 1, "tac_bomber"},
            {12954, 0, 1, 1, "heavy_fighter"},
            {19417, 0, 0, 1, "scout_plane"},
            {29070, 0, 1, 1, "strat_bomber"},
            {12192, 0, 0, 1, "maritime_patrol_plane"},
            {29079, 0, 0, 1, "jet_fighter"},
            {29084, 0, 0, 1, "jet_tac_bomber"},
            {29089, 0, 0, 1, "jet_strat_bomber"},
            {29094, 0, 0, 1, "rocket_interceptor"},
            {29099, 0, 1, 1, "transport_plane"},
            {29104, 0, 0, 1, "guided_missile"},
            {29109, 0, 1, 1, "explosive_ammo"},
            {10093, 0, 0, 1, "ballistic_missile"},
            {10094, 0, 0, 1, "nuclear_missile"},
            {10099, 0, 0, 1, "sam_missile"},
            {29126, 0, 0, 1, "mothership"},
            {29131, 0, 0, 1, "strat_bomber_intercontinental"},
            {29136, 12165, 0, 1, "amphibious_armor"},
            {29141, 12165, 0, 1, "amphibious_light_armor"},
            {29146, 12165, 0, 1, "amphibious_medium_armor"},
            {29151, 12165, 0, 1, "amphibious_heavy_armor"},
            {29156, 29161, 0, 1, "amphibious_mechanized"},
            {12166, 12188, 1, 1, "anti_air"},
            {29166, 29171, 1, 1, "anti_air_brigade"},
            {29172, 29177, 1, 1, "mot_anti_air_brigade"},
            {12167, 12188, 1, 1, "anti_tank"},
            {29182, 29171, 1, 1, "anti_tank_brigade"},
            {29187, 29177, 1, 1, "mot_anti_tank_brigade"},
            {29192, 29161, 0, 1, "armored_car"},
            {10114, 12188, 0, 1, "artillery"},
            {29201, 12188, 0, 1, "rocket_artillery"},
            {29206, 12188, 0, 1, "super_heavy_artillery"},
            {29211, 12188, 0, 1, "self_propelled_super_heavy_artillery"},
            {29216, 29171, 1, 1, "artillery_brigade"},
            {29221, 29177, 1, 1, "mot_artillery_brigade"},
            {29226, 29171, 0, 1, "rocket_artillery_brigade"},
            {29231, 29177, 0, 1, "mot_rocket_artillery_brigade"},
            {29241, 0, 1, 1, "battle_cruiser"},
            {29246, 0, 1, 1, "battleship"},
            {12175, 0, 0, 1, "carrier"},
            {10112, 29161, 1, 1, "cavalry"},
            {20154, 0, 1, 1, "destroyer"},
            {29323, 12188, 0, 1, "field_guns"},
            {29328, 12188, 0, 1, "rocket_battery"},
            {29333, 12188, 0, 1, "anti_air_battery"},
            {29338, 12188, 0, 1, "anti_tank_battery"},
            {20011, 12165, 1, 1, "heavy_armor"},
            {29362, 0, 1, 1, "heavy_cruiser"},
            {12169, 29161, 0, 1, "mechanized"},
            {10077, 12188, 0, 1, "land_cruiser"},
            {29526, 12165, 1, 1, "light_armor"},
            {20255, 0, 1, 1, "light_cruiser"},
            {29554, 12165, 0, 1, "medium_armor"},
            {29569, 12165, 0, 1, "modern_armor"},
            {19732, 0, 0, 1, "railway_gun"},
            {29578, 0, 0, 1, "super_heavy_railway_gun"},
            {29636, 0, 0, 1, "repair_ship"},
            {29651, 29322, 0, 1, "light_sp_anti_air_brigade"},
            {29656, 29322, 0, 1, "medium_sp_anti_air_brigade"},
            {29661, 29322, 0, 1, "heavy_sp_anti_air_brigade"},
            {29666, 12188, 0, 1, "super_heavy_sp_anti_air_brigade"},
            {29671, 29322, 0, 1, "modern_sp_anti_air_brigade"},
            {29676, 12188, 0, 1, "light_sp_anti_air_support"},
            {29681, 12188, 0, 1, "medium_sp_anti_air_support"},
            {29686, 12188, 0, 1, "heavy_sp_anti_air_support"},
            {29691, 12188, 0, 1, "modern_sp_anti_air_support"},
            {29696, 29322, 0, 1, "light_sp_artillery_brigade"},
            {29701, 29322, 0, 1, "medium_sp_artillery_brigade"},
            {29706, 29322, 0, 1, "heavy_sp_artillery_brigade"},
            {29711, 12188, 0, 1, "super_heavy_sp_artillery_brigade"},
            {29716, 29322, 0, 1, "modern_sp_artillery_brigade"},
            {12173, 0, 1, 1, "submarine"},
            {29730, 12188, 0, 1, "super_heavy_armor"},
            {10231, 0, 0, 1, "support_ship"},
            {29739, 29322, 0, 1, "light_tank_destroyer_brigade"},
            {29744, 29322, 0, 1, "medium_tank_destroyer_brigade"},
            {29749, 29322, 0, 1, "heavy_tank_destroyer_brigade"},
            {29754, 12188, 0, 1, "super_heavy_tank_destroyer_brigade"},
            {29759, 29322, 0, 1, "modern_tank_destroyer_brigade"},
            {29764, 12188, 0, 1, "light_tank_destroyer_support"},
            {29769, 12188, 0, 1, "medium_tank_destroyer_support"},
            {29774, 12188, 0, 1, "heavy_tank_destroyer_support"},
            {29779, 12188, 0, 1, "modern_tank_destroyer_support"},
            {10113, 10113, 1, 1, "infantry"},
            {13806, 10113, 1, 1, "mountaineers"},
            {29517, 10113, 0, 1, "militia"},
            {12170, 29161, 1, 1, "motorized"},
            {20004, 29161, 0, 1, "camelry"},
            {20014, 10113, 0, 1, "irregular_infantry"},
            {29277, 12188, 0, 1, "engineer"},
            {29312, 12188, 0, 1, "fire_support"},
            {29317, 12188, 0, 1, "mot_fire_support"},
        };
        std::vector<std::array<unsigned char, 0x600>> recorded_definitions(std::size(recorded));
        const auto saved_definitions = definitions; definitions.clear();
        for (std::size_t i = 0; i < std::size(recorded); ++i) {
            const auto& row = recorded[i]; const A p = reinterpret_cast<A>(recorded_definitions[i].data());
            put(p, image + 0x2807710); put(p + 8, row.id); put(p + 0x10, static_cast<unsigned char>(1));
            // Live keys can exceed the host inline-string capacity; allocate
            // the normal heap-backed native string shape for these records.
            const std::string key = row.key;
            if (key.size() <= 15) str(p + 0x18, key);
            else { put(p + 0x18, reinterpret_cast<A>(row.key)); put(p + 0x28, static_cast<std::uint64_t>(key.size())); put(p + 0x30, static_cast<std::uint64_t>(key.size())); }
            put(p + 0x5a4, row.group); put(p + 0x5c4, static_cast<unsigned char>(row.type));
            definitions.push_back(p); recorded_selector_al[row.id] = static_cast<unsigned char>(row.al);
        }
        arr(reinterpret_cast<A>(tech) + 0x20, definitions);
        const auto replayed = op(catalog);
        check(replayed.find("anti_air") != std::string::npos && replayed.find("anti_tank") != std::string::npos && replayed.find("fighter") == std::string::npos && replayed.find("destroyer") == std::string::npos && replayed.find("engineer") == std::string::npos, "exact live100 replay preserves normal AL and recovers only actual support-pane candidates");
        definitions = saved_definitions; recorded_selector_al.clear(); arr(reinterpret_cast<A>(tech) + 0x20, definitions);
        const std::string add = "build ITA 123 1 0x100000034 4000000 1 0 2 - add 4 medic";
        check(op(add).find("normal_save_gate\":true") != std::string::npos, "normal support add and exact draft");
        unlocked = false; check(op(add).find("not offered") != std::string::npos && posts == 0, "normal country unlock rejection"); unlocked = true;
        check(op("build ITA 123 1 0x100000034 4000000 1 0 1 artillery replace 4 medic").find("can_execute\":true") != std::string::npos, "normal support replace");
        check(op("build ITA 123 1 0x100000034 4000000 1 0 2 - add 2 engineer").find("not offered") != std::string::npos, "normal duplicate support exclusion");
        check(op("build ITA 123 1 0x100000034 4000000 0 0 0 infantry replace 6 infantry_alt").find("can_execute\":true") != std::string::npos, "existing same-group regiment replacement");
        put(reinterpret_cast<A>(infantry_alt) + 0x5a4, int{9}); check(op("build ITA 123 1 0x100000034 4000000 0 0 1 - add 6 infantry_alt").find("not offered") != std::string::npos, "normal group picker exact source group"); put(reinterpret_cast<A>(infantry_alt) + 0x5a4, int{7});
        check(op("build ITA 123 1 0x100000034 4000000 0 0 0 infantry remove 0 -").find("can_execute\":true") != std::string::npos, "normal battalion remove setter and draft");
        put(reinterpret_cast<A>(medic) + 0x5c4, static_cast<unsigned char>(0)); check(op(add).find("not offered") != std::string::npos, "GUI normal-template flag rejects static definition"); put(reinterpret_cast<A>(medic) + 0x5c4, static_cast<unsigned char>(1));
        put(country + 0xf70, A{}); check(op(catalog).find("inventory unavailable") != std::string::npos, "unknown country selector is not empty catalog"); put(country + 0xf70, reinterpret_cast<A>(tech));
        check(op("catalog ITA 123 1 0x100000034 4000000 1 1 0 -").find("slot state rejected") != std::string::npos, "GUI slot shape gate");
        check(op(post_text).find("posted\":true") != std::string::npos && posts == 1 && templates.size() == 1 && support.size() == 1 && xp == 30 * 32768, "same existing template update, true 10XP debit");
        const auto used_readback = op("list ITA 123");
        check(used_readback.find("unit_primary_references\":1") != std::string::npos && used_readback.find("unit_secondary_references\":1") != std::string::npos && used_readback.find("normal_delete_eligible\":false") != std::string::npos, "normal in-use undeletable Post preserves all primary/secondary associations");
        check(op("list ITA 123").find("artillery") == std::string::npos, "independent removal readback");
        check(op("post ITA 123 1 0x100000034 3000000 1 0 1 - add 4 medic 1000000").find("posted\":true") != std::string::npos && posts == 2 && support.size() == 2 && xp == 20 * 32768, "normal support Add positive queue/readback/debit");
        check(op("post ITA 123 1 0x100000034 2000000 1 0 0 engineer replace 3 artillery 1000000").find("posted\":true") != std::string::npos && posts == 3 && support.size() == 2 && xp == 10 * 32768, "normal support Replace positive queue/readback/debit");
        check(op("list ITA 123").find("artillery") != std::string::npos && op("list ITA 123").find("medic") != std::string::npos, "independent Add/Replace cell inventory");
        check(op("list ITA 124").find("identity mismatch") != std::string::npos, "date guard");
        put(clock_ptr + 0x6c1, static_cast<unsigned char>(0)); check(op("list ITA 123").find("paused") != std::string::npos, "pause guard"); put(clock_ptr + 0x6c1, static_cast<unsigned char>(1));
        resolved[0x100000034] = 0; check(op("list ITA 123").find("template identity") != std::string::npos, "normal object pool resolver"); resolved[0x100000034] = source;
        *reinterpret_cast<unsigned char*>(image + 0x172f680) ^= 1; check(op("status").find("PE witnesses") != std::string::npos, "PE pinned setter");
        check(allocations == destroys, "command ownership released once");
        VirtualFree(reinterpret_cast<void*>(image), 0, MEM_RELEASE); std::cout << "template edit10 included-sidecar host: 42 scenarios passed\n"; return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}

