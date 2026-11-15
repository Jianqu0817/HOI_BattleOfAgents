#define IRON_RESOURCE_VIEW_TEST_HOST
#include "resource_view_exp_v1_sidecar.cpp"
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <stdexcept>
namespace {
using A = std::uintptr_t;
std::vector<std::pair<A, std::size_t>> allocations;
int selects{};
A mem(std::size_t n) { auto p = reinterpret_cast<A>(std::calloc(1, n)); if (!p) throw std::bad_alloc(); allocations.emplace_back(p, n); return p; }
template<class T> void put(A p, T value) { std::memcpy(reinterpret_cast<void*>(p), &value, sizeof(value)); }
void select_tab(void* pointer) { auto tab = reinterpret_cast<A>(pointer); A view{}, resource{}; std::memcpy(&view, reinterpret_cast<void*>(tab + 0xb88), 8); std::memcpy(&resource, reinterpret_cast<void*>(tab + 0x20), 8); put(view + 0x22d8, resource); ++selects; }
void expect(bool value) { if (!value) throw std::runtime_error("resource view test failed"); }
}
bool IronResourceViewRead(std::uintptr_t p, void* out, std::size_t size) {
    for (auto [begin, length] : allocations) if (p >= begin && p - begin <= length && size <= length - (p - begin)) { std::memcpy(out, reinterpret_cast<void*>(p), size); return true; } return false;
}
void* IronResourceViewFunction(std::uintptr_t rva) { if (rva == 0x1d4c960) return reinterpret_cast<void*>(select_tab); throw std::runtime_error("unexpected engine call"); }
int main() {
    try {
        auto base = mem(0x3400000), state = mem(0x600), countries = mem(64), country = mem(32), idler = mem(0x700), holder = mem(0x200), view = mem(0x2400), tabs = mem(16);
        put(base + 0x33dd6b0, state); put(state + 0x310, countries); put(state + 0x31c, 8); put(state + 0x520, 7); put(state + 0x468, 12345);
        put(countries + 7 * 8, country); put(country, base + 0x2864730); put(country + 8, 7); put(base + 0x33ddb10, idler); put(idler, base + 0x29e58d8); put(idler + 0x6c1, static_cast<unsigned char>(1)); put(idler + 0x6b8, holder); put(holder + 0x140, view);
        put(view, base + 0x2a5b550); put(view + 0x5f0, idler); put(view + 0x2278, tabs); put(view + 0x2280, 2); put(view + 0x2284, 2);
        A resources[2]{};
        for (int i = 0; i < 2; ++i) { auto tab = mem(0xc00), resource = mem(0xe0); resources[i] = resource; put(tabs + A(i) * 8, tab); put(tab, base + 0x2ad9070); put(tab + 0xb88, view); put(tab + 0x20, resource); put(resource, base + 0x29ce150); put(resource + 0x10, static_cast<unsigned char>(1)); put(resource + 0xd8, i + 4); }
        put(view + 0x22d8, resources[0]);
        auto run = [&](const char* p) { return iron::resource_view::operation(base, p); };
        expect(run("resources 7").find("\"resource_indices\":[4,5]") != std::string::npos); expect(selects == 0);
        expect(run("select 7 12345 4 5").find("\"selected_resource_native_index\":5") != std::string::npos); expect(selects == 1);
        for (const char* p : {"select 7 12344 5 4", "select 7 12345 4 5", "select 7 12345 5 99", "resources 6", "resources 7 extra"}) expect(run(p).find("\"ok\":false") != std::string::npos);
        expect(selects == 1); put(idler + 0x6c1, static_cast<unsigned char>(0)); expect(run("select 7 12345 5 4").find("\"ok\":false") != std::string::npos); expect(selects == 1);
        for (auto [p, n] : allocations) { (void)n; std::free(reinterpret_cast<void*>(p)); }
        std::cout << "resource view actual-sidecar fakehost: PASS (8 checks; no gameplay engine call)\n";
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
