#define IRON_DIVISION_TEMPLATE_TEST_HOST
#include "division_template_edit_v5_sidecar.cpp"
#include <iostream>
#include <map>
#include <stdexcept>
namespace {
using iron::division_template::A;
A image{}, country{}, state{}, clock_ptr{}, source{}, draft{}, unit{};
std::array<unsigned char, 0x248> draft_data{};
std::vector<A> templates, units, regiments, support, working_support;
std::map<std::uint64_t, A> resolved;
int allocations{}, destroys{}, posts{}, changes{}, ctor_count{};
std::int64_t xp = 40 * 32768, cost = 1000000;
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
void select(void* model, void* data, void* referenced) { check(reinterpret_cast<A>(data) == source + 0x18 && reinterpret_cast<A>(referenced) == source, "source selection"); memcpy(draft_data.data(), data, draft_data.size()); working_support = support; grid(draft + 0x68, working_support); put(reinterpret_cast<A>(model) + 0x8d0, source); }
int slot(void*, const void* position, int kind) { const auto xy = reinterpret_cast<const short*>(position); check(kind == 1, "support slot kind"); return xy[0] == 0 && xy[1] >= 0 && xy[1] < static_cast<short>(working_support.size()) ? 0 : 1; }
void remove_support(void*, const void* position) { ++changes; const auto xy = reinterpret_cast<const short*>(position); working_support.erase(working_support.begin() + xy[1]); grid(draft + 0x68, working_support); }
bool save_gate(void*, void* text) { check(text == nullptr, "normal GUI optional reason"); return gui_save; }
std::int64_t* diff(std::int64_t* out, void* old_data, void*, const int* tag) { check(reinterpret_cast<A>(old_data) == source + 0x18 && *tag == 1, "normal diff quote source/tag"); *out = cost; return out; }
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
    support = working_support; grid(source + 0x18 + 0x68, support);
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
        alignas(8) unsigned char s[0x600]{}, c[0x1900]{}, clock[0x700]{}, t[0x260]{}, u[0x700]{}, infantry[0x80]{}, engineer[0x80]{}, artillery[0x80]{};
        state = reinterpret_cast<A>(s); country = reinterpret_cast<A>(c); clock_ptr = reinterpret_cast<A>(clock); source = reinterpret_cast<A>(t); unit = reinterpret_cast<A>(u); draft = reinterpret_cast<A>(draft_data.data());
        A countries[]{0, country}; put(image + 0x33dd6b0, state); put(image + 0x33ddb10, clock_ptr); put(state + 0x468, int{123}); put(state + 0x520, int{1}); put(state + 0x310, reinterpret_cast<A>(countries)); put(state + 0x31c, int{2}); put(country, image + 0x2864730); put(country + 8, int{1}); put(clock_ptr, image + 0x29e58d8); put(clock_ptr + 0x6c1, static_cast<unsigned char>(1));
        put(source, image + 0x29cc350); put(source + 8, std::uint64_t{0x100000034}); put(source + 0x18, image + 0x29cc300); put(source + 0x18 + 0x1d4, int{1}); str(source + 0x20, "步兵师复制"); resolved[0x100000034] = source; templates = {source};
        for (auto row : {std::pair{infantry, "infantry"}, std::pair{engineer, "engineer"}, std::pair{artillery, "artillery"}}) { A p = reinterpret_cast<A>(row.first); put(p, image + 0x2807710); put(p + 8, row.second[0] == 'i' ? 1 : row.second[0] == 'e' ? 2 : 3); put(p + 0x10, static_cast<unsigned char>(1)); str(p + 0x18, row.second); }
        regiments = {reinterpret_cast<A>(infantry), 0}; support = {reinterpret_cast<A>(engineer), reinterpret_cast<A>(artillery)}; grid(source + 0x18 + 0x48, regiments); grid(source + 0x18 + 0x68, support); sync();
        const std::string build = "build_remove_support ITA 123 1 0x100000034 4000000 0 1 artillery", post_text = "post_remove_support ITA 123 1 0x100000034 4000000 0 1 artillery 1000000";
        auto op = [&](std::string_view text) { return operation(image, text); };
        check(op("list ITA 123").find("artillery") != std::string::npos, "own active cells and known empty null cell");
        put(reinterpret_cast<A>(artillery) + 0x10, static_cast<unsigned char>(2)); check(op("list ITA 123").find("identity unavailable") != std::string::npos, "unknown definition marker is not empty"); put(reinterpret_cast<A>(artillery) + 0x10, static_cast<unsigned char>(1));
        check(op(build).find("army_xp_cost_raw\":1000000") != std::string::npos && posts == 0 && support.size() == 2 && allocations == destroys, "nonmutating normal remove/diff/Update build");
        check(op("build_remove_support ITA 123 1 0x100000034 4000000 0 1 engineer").find("slot/key changed") != std::string::npos, "wrong exact key");
        check(op("build_remove_support ITA 123 1 0x100000034 4000000 9 9 artillery").find("slot/key changed") != std::string::npos, "out of own active slots");
        check(op("build_remove_support ITA 123 1 0x100000034 3999999 0 1 artillery").find("XP changed") != std::string::npos, "stale exact XP");
        check(op("post_remove_support ITA 123 1 0x100000034 4000000 0 1 artillery 0").find("price changed") != std::string::npos && posts == 0, "not assumed free");
        deletable = false; const auto old_ctor = ctor_count; check(op(post_text).find("local edit4") != std::string::npos && ctor_count == old_ctor, "explicit local first-slice unused subset"); deletable = true;
        editable = false; check(op(post_text).find("source edit gate") != std::string::npos && posts == 0, "normal source lock"); editable = true;
        gui_save = false; check(op(post_text).find("normal_save_gate\":false") != std::string::npos && posts == 0, "real GUI Save qualification"); gui_save = true;
        command_can = false; check(op(post_text).find("can_execute\":false") != std::string::npos && posts == 0, "normal Update Can"); command_can = true;
        corrupt_ctor = true; check(op(post_text).find("constructor identities") != std::string::npos && posts == 0, "Update country identity"); corrupt_ctor = false;
        cost = 5000000; check(op("post_remove_support ITA 123 1 0x100000034 4000000 0 1 artillery 5000000").find("can_execute\":false") != std::string::npos && posts == 0, "real affordability, not fake zero cost"); cost = 1000000;
        put(unit, image + 0x29d6d98); put(unit + 0x18, std::uint64_t{0x100001269}); put(unit + 0x3b8, source); resolved[0x100001269] = unit + 0x10; units = {unit}; sync();
        check(op(post_text).find("local edit4") != std::string::npos && posts == 0, "referenced template not touched by first slice"); units.clear(); sync();
        check(op(post_text).find("posted\":true") != std::string::npos && posts == 1 && templates.size() == 1 && support.size() == 1 && xp == 30 * 32768, "same existing template update, true 10XP debit");
        check(op("list ITA 123").find("artillery") == std::string::npos, "independent removal readback");
        check(op("list ITA 124").find("identity mismatch") != std::string::npos, "date guard");
        put(clock_ptr + 0x6c1, static_cast<unsigned char>(0)); check(op("list ITA 123").find("paused") != std::string::npos, "pause guard"); put(clock_ptr + 0x6c1, static_cast<unsigned char>(1));
        resolved[0x100000034] = 0; check(op("list ITA 123").find("template identity") != std::string::npos, "normal object pool resolver"); resolved[0x100000034] = source;
        *reinterpret_cast<unsigned char*>(image + 0x172f680) ^= 1; check(op("status").find("PE witnesses") != std::string::npos, "PE pinned setter");
        check(allocations == destroys, "command ownership released once");
        VirtualFree(reinterpret_cast<void*>(image), 0, MEM_RELEASE); std::cout << "template edit5 included-sidecar host: 21 checks passed\n"; return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}

