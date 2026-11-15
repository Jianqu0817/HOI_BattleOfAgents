#define IRON_DIVISION_TEMPLATE_TEST_HOST
#include "division_template_v3_sidecar.cpp"
#include <iostream>
#include <map>
#include <memory>
#include <stdexcept>
namespace {
using iron::division_template::A;
A image{}, country{}, state{}, clock_ptr{}, source{}, draft{};
int constructions{}, posts{}, allocations{}, destroys{}, quotes{};
bool duplicate_gate = true, delete_gate = true, can_execute = true, wrong_ctor = false, drift = false;
std::int64_t quote = 700000, xp = 20 * 32768;
std::vector<A> templates, units;
std::map<std::uint64_t, A> resolved;
std::vector<std::unique_ptr<char[]>> strings;
std::array<unsigned char, 0x248> draft_data{};
std::array<unsigned char, 0x260> clone_data{};
template<class T> void put(A p, T value) { memcpy(reinterpret_cast<void*>(p), &value, sizeof(value)); }
void check(bool x, const char* s) { if (!x) throw std::runtime_error(s); }
void array_at(A at, const std::vector<A>& values) { put(at, reinterpret_cast<A>(values.data())); put(at + 8, static_cast<int>(values.size())); put(at + 12, static_cast<int>(values.size())); }
void sync() { array_at(country + 0x1b8, templates); array_at(country + 0x290, units); }
void str(A at, const std::string& s) {
    memset(reinterpret_cast<void*>(at), 0, 32);
    if (s.size() <= 15) { memcpy(reinterpret_cast<void*>(at), s.data(), s.size()); put(at + 24, std::uint64_t{15}); }
    else { auto p = std::make_unique<char[]>(s.size() + 1); memcpy(p.get(), s.c_str(), s.size() + 1); put(at, reinterpret_cast<A>(p.get())); put(at + 24, static_cast<std::uint64_t>(s.size())); strings.push_back(std::move(p)); }
    put(at + 16, static_cast<std::uint64_t>(s.size()));
}
void* parse(void* out, const void*) { put(reinterpret_cast<A>(out), int{1}); return out; }
void* lookup(const void*) { return reinterpret_cast<void*>(country); }
void* resolve(const std::uint64_t* h) { return reinterpret_cast<void*>(resolved[*h]); }
void* xp_object(void*) { return reinterpret_cast<void*>(country + 0x1800); }
std::int64_t* fixed(std::int64_t* out, const void* input) { std::int64_t q15{}; memcpy(&q15, input, 8); *out = q15 * 100000 / 32768; return out; }
bool duplicate(void*) { return duplicate_gate; }
bool remove_gate(void*, void* p, void*) { return delete_gate && reinterpret_cast<A>(p) != source; }
bool can(void*) { return can_execute; }
void* allocate(std::size_t size) { ++allocations; return new unsigned char[size]{}; }
void* model_ctor(void* p, const int* tag, unsigned char flag) { ++constructions; check(*tag == 1 && !flag, "model ctor args"); put(reinterpret_cast<A>(p) + 8, draft); return p; }
void select(void*, void* data, void* ref) { check(reinterpret_cast<A>(data) == source + 0x18 && reinterpret_cast<A>(ref) == source, "normal source selection"); memcpy(draft_data.data(), data, draft_data.size()); }
void duplicate_model(void*) { str(draft + 8, "步兵师的复制"); }
void model_destroy(void*) {}
std::int64_t* diff(std::int64_t* out, void* old_data, void* new_data, const int* tag) { check(reinterpret_cast<A>(old_data) == source + 0x18 && reinterpret_cast<A>(new_data) == draft && *tag == 1, "diff args"); *out = quote; return out; }
void* create_ctor(void* p, void* data, std::int64_t price, const int* tag, void* ref) {
    A c = reinterpret_cast<A>(p); check(price == quote && *tag == 1 && reinterpret_cast<A>(ref) == source, "create ctor args");
    put(c, image + 0x2a26ef8); memcpy(reinterpret_cast<void*>(c + 0x28), data, 0x248); put(c + 0x270, *tag); put(c + 0x274, std::uint64_t{wrong_ctor ? 0x200000031ULL : 0x100000031ULL}); put(c + 0x280, price); return p;
}
void* delete_ctor(void* p, void* target) { put(reinterpret_cast<A>(p), image + 0x2a26fb8); std::uint64_t h{}; memcpy(&h, reinterpret_cast<void*>(reinterpret_cast<A>(target) + 8), 8); put(reinterpret_cast<A>(p) + 0x28, h); return p; }
void* destroy(void* p, unsigned flag) { check(flag == 1, "destroy flag"); ++destroys; delete[] reinterpret_cast<unsigned char*>(p); return p; }
std::int64_t* exact(void*, std::int64_t* out) { ++quotes; *out = quote; if (drift) put(source + 0x230, int{1234}); return out; }
void* queue(void*) { return reinterpret_cast<void*>(country); }
bool post(void*, void* p, unsigned char flag) {
    ++posts; check(!flag, "queue flag"); A command = reinterpret_cast<A>(p), vt{}; memcpy(&vt, p, 8);
    if (vt == image + 0x2a26ef8) {
        A cl = reinterpret_cast<A>(clone_data.data()); memcpy(reinterpret_cast<void*>(cl + 0x18), reinterpret_cast<void*>(command + 0x28), 0x248);
        put(cl, image + 0x29cc350); put(cl + 8, std::uint64_t{0x200000031}); resolved[0x200000031] = cl; templates.push_back(cl); xp -= quote * 32768 / 100000; put(country + 0x1810, xp);
    } else { templates.pop_back(); resolved.erase(0x200000031); }
    sync(); destroy(p, 1); return true;
}
}
void* DivisionTemplateTestFunction(A rva) {
    switch (rva) {
    case 0x1168ae0: return reinterpret_cast<void*>(&parse);
    case 0xc07690: return reinterpret_cast<void*>(&lookup);
    case 0x2284870: return reinterpret_cast<void*>(&resolve);
    case 0x7171e0: return reinterpret_cast<void*>(&xp_object);
    case 0x2572db0: return reinterpret_cast<void*>(&fixed);
    case 0xbf57f0: return reinterpret_cast<void*>(&duplicate);
    case 0x726e60: return reinterpret_cast<void*>(&remove_gate);
    case 0x25a01dc: return reinterpret_cast<void*>(&allocate);
    case 0x172ac10: return reinterpret_cast<void*>(&model_ctor);
    case 0x1730320: return reinterpret_cast<void*>(&select);
    case 0x172d120: return reinterpret_cast<void*>(&duplicate_model);
    case 0x172ae00: return reinterpret_cast<void*>(&model_destroy);
    case 0x172cb90: return reinterpret_cast<void*>(&diff);
    case 0x1c2b7d0: return reinterpret_cast<void*>(&create_ctor);
    case 0x1c2b8f0: return reinterpret_cast<void*>(&delete_ctor);
    case 0x138c640: case 0x244930: return reinterpret_cast<void*>(&destroy);
    case 0x1c2bd70: return reinterpret_cast<void*>(&exact);
    case 0x1c2dbf0: case 0x1c2dce0: return reinterpret_cast<void*>(&can);
    case 0xb8e400: return reinterpret_cast<void*>(&queue);
    case 0x22c4250: return reinterpret_cast<void*>(&post);
    default: throw std::runtime_error("unexpected native function");
    }
}
int main() {
    try {
        using namespace iron::division_template;
        image = reinterpret_cast<A>(VirtualAlloc(nullptr, 0x3400000, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE)); check(image != 0, "fake image");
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
        alignas(8) unsigned char st[0x600]{}, c[0x1900]{}, cl[0x700]{}, t[0x260]{}, u[0x700]{};
        state = reinterpret_cast<A>(st); country = reinterpret_cast<A>(c); clock_ptr = reinterpret_cast<A>(cl); source = reinterpret_cast<A>(t); draft = reinterpret_cast<A>(draft_data.data());
        A countries[]{0, country};
        put(image + 0x33dd6b0, state); put(image + 0x33ddb10, clock_ptr); put(state + 0x468, int{123}); put(state + 0x520, int{1}); put(state + 0x310, reinterpret_cast<A>(countries)); put(state + 0x31c, int{2}); put(country, image + 0x2864730); put(country + 8, int{1}); put(clock_ptr, image + 0x29e58d8); put(clock_ptr + 0x6c1, static_cast<unsigned char>(1));
        put(source, image + 0x29cc350); put(source + 8, std::uint64_t{0x100000031}); put(source + 0x18, image + 0x29cc300); put(source + 0x18 + 0x1d4, int{1}); str(source + 0x20, "步兵师"); resolved[0x100000031] = source; templates = {source};
        const auto unit = reinterpret_cast<A>(u); put(unit, image + 0x29d6d98); put(unit + 0x18, std::uint64_t{0x100001269}); put(unit + 0x3b8, source); resolved[0x100001269] = unit + 0x10; units = {unit}; sync(); put(country + 0x1810, xp); put(country + 0x1818, std::int64_t{756});
        auto op = [&](std::string_view s) { return operation(image, s); };
        check(op("status").find("live_validated\":true") != std::string::npos, "formal metadata status");
        check(op("list ITA 123").find("步兵师") != std::string::npos, "UTF-8 inventory");
        check(op("list ITA 123").find("army_xp_raw\":2000000") != std::string::npos, "current army XP offset, not daily gain");
        check(op("build_duplicate ITA 123 1 0x100000031").find("700000") != std::string::npos && posts == 0 && allocations == destroys, "normal model constructor, nonzero exact quote and nonmutating build");
        duplicate_gate = false; auto old_alloc = allocations; check(op("post_duplicate ITA 123 1 0x100000031 700000").find("eligibility rejected") != std::string::npos && allocations == old_alloc, "duplicate GUI gate before allocation"); duplicate_gate = true;
        check(op("post_duplicate ITA 123 1 0x100000031 0").find("quote changed") != std::string::npos && posts == 0, "cannot assume zero XP");
        wrong_ctor = true; check(op("post_duplicate ITA 123 1 0x100000031 700000").find("identities or quote") != std::string::npos && posts == 0, "ctor source mismatch"); wrong_ctor = false;
        can_execute = false; check(op("post_duplicate ITA 123 1 0x100000031 700000").find("can_execute\":false") != std::string::npos && posts == 0, "normal Can rejects"); can_execute = true;
        check(op("post_duplicate ITA 123 1 0x100000031 700000").find("posted\":true") != std::string::npos && posts == 1 && templates.size() == 2 && xp == 13 * 32768, "duplicate post with XP debit");
        check(op("list ITA 123").find("0x200000031") != std::string::npos && op("list ITA 123").find("步兵师的复制") != std::string::npos, "independent generated handle and default name");
        check(op("post_delete ITA 123 2 0x100000031").find("eligibility rejected") != std::string::npos && posts == 1, "referenced original cannot be deleted");
        delete_gate = false; check(op("post_delete ITA 123 2 0x200000031").find("eligibility rejected") != std::string::npos && posts == 1, "engine other-reference rejection"); delete_gate = true;
        check(op("build_delete ITA 123 2 0x200000031").find("probe_snapshot_unchanged\":true") != std::string::npos && posts == 1, "unused delete build");
        check(op("post_delete ITA 123 2 0x200000031").find("posted\":true") != std::string::npos && posts == 2 && templates.size() == 1 && xp == 13 * 32768, "unused clone delete preserves spent XP");
        check(op("list ITA 124").find("identity mismatch") != std::string::npos, "stale date");
        check(op("build_duplicate ITA 123 2 0x100000031").find("count changed") != std::string::npos, "stale inventory");
        check(op("build_duplicate ITA 123 1 0x900000031").find("own registered inventory") != std::string::npos, "foreign template");
        put(clock_ptr + 0x6c1, static_cast<unsigned char>(0)); check(op("list ITA 123").find("paused") != std::string::npos, "pause guard"); put(clock_ptr + 0x6c1, static_cast<unsigned char>(1));
        put(state + 0x520, int{2}); check(op("list ITA 123").find("identity mismatch") != std::string::npos, "played guard"); put(state + 0x520, int{1});
        resolved[0x100000031] = 0; check(op("list ITA 123").find("template identity") != std::string::npos, "pool resolver guard"); resolved[0x100000031] = source;
        drift = true; check(op("build_duplicate ITA 123 1 0x100000031").find("probe changed") != std::string::npos, "probe change guard"); drift = false;
        *reinterpret_cast<unsigned char*>(image + 0x172d120) ^= 1; check(op("status").find("PE witnesses") != std::string::npos, "PE pin denial");
        check(allocations == destroys, "all normal ownership paths released");
        VirtualFree(reinterpret_cast<void*>(image), 0, MEM_RELEASE);
        std::cout << "division template v3 included-sidecar host: 22 checks passed\n"; return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}

