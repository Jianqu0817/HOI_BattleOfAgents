#define IRON_PRODUCTION_LIFECYCLE_HOST 1
#ifdef IRON_PRODUCTION_DISCOVERY_V10
#include "production_discovery_v10_sidecar.cpp"
#else
#include "production_lifecycle_sidecar.cpp"
#endif

#include <cassert>
#include <cstdlib>
#include <iostream>
#include <tuple>
#include <unordered_map>

namespace {

using U = std::uintptr_t;
struct EntityRefArgument { std::uint64_t unused_vtable{}; std::uint64_t handle{}; };
constexpr U kImage = 0x10000000;
constexpr U kImageBytes = 0x04000000;
constexpr U kObjects = 0x50000000;
constexpr U kObjectsBytes = 0x00020000;
constexpr U kState = kObjects + 0x1000;
constexpr U kCountryTable = kObjects + 0x2000;
constexpr U kCountry = kObjects + 0x3000;
constexpr U kIdler = kObjects + 0x4000;
constexpr U kProductionManager = kObjects + 0x5000;
constexpr U kPoliticalManager = kObjects + 0x6000;
constexpr U kLineArray = kObjects + 0x7000;
constexpr U kLineA = kObjects + 0x8000;
constexpr U kLineB = kObjects + 0x9000;
constexpr U kNavalLine = kObjects + 0xa000;
constexpr U kVariantA = kObjects + 0xb000;
constexpr U kVariantB = kObjects + 0xc000;
constexpr U kTypeA = kObjects + 0xd000;
constexpr U kTypeB = kObjects + 0xe000;
constexpr U kQueue = kObjects + 0xf000;
constexpr U kVariantC = kObjects + 0x10000;
constexpr U kTypeC = kObjects + 0x11000;
constexpr U kVariantD = kObjects + 0x12000;
constexpr U kTypeD = kObjects + 0x13000;
constexpr U kVariantE = kObjects + 0x14000;
constexpr U kTypeE = kObjects + 0x15000;
constexpr U kVariantF = kObjects + 0x16000;
constexpr U kTypeF = kObjects + 0x17000;
constexpr U kVariantPool = kObjects + 0x1f000;

struct Region {
    U base{};
    std::vector<unsigned char> bytes;
};

Region image_memory{kImage, std::vector<unsigned char>(kImageBytes)};
Region object_memory{kObjects, std::vector<unsigned char>(kObjectsBytes)};
std::unordered_map<U, std::size_t> local_allocations;
std::unordered_map<std::uint64_t, U> entities;
std::vector<U> production_lines;
int allocations{};
int destructions{};
int can_execute_calls{};
int posts{};
int next_line_id{0x300};
int efficiency_current_calls{};
int efficiency_average_calls{};
int normal_gui_filter_calls{};
bool can_execute_result{true};
bool post_accepts{true};

template <class T>
void put(U address, const T& value) {
    if (address >= image_memory.base && address + sizeof(T) <= image_memory.base + image_memory.bytes.size()) {
        std::memcpy(image_memory.bytes.data() + (address - image_memory.base), &value, sizeof(T));
        return;
    }
    if (address >= object_memory.base && address + sizeof(T) <= object_memory.base + object_memory.bytes.size()) {
        std::memcpy(object_memory.bytes.data() + (address - object_memory.base), &value, sizeof(T));
        return;
    }
    std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(T));
}

template <class T>
T get(U address) {
    T value{};
    if (!IronProductionLifecycleTestRead(address, &value, sizeof(T))) return value;
    return value;
}

void put_native_text(U address, std::string_view text) {
    assert(text.size() <= 15);
    std::array<unsigned char, 32> bytes{};
    std::memcpy(bytes.data(), text.data(), text.size());
    const std::uint64_t size = text.size();
    const std::uint64_t capacity = 15;
    std::memcpy(bytes.data() + 16, &size, sizeof(size));
    std::memcpy(bytes.data() + 24, &capacity, sizeof(capacity));
    for (std::size_t i = 0; i < bytes.size(); ++i) put(address + i, bytes[i]);
}

void set_line(U pointer, std::uint64_t handle, U vtable, int priority, int requested,
              int active, U variant, U manager = kProductionManager) {
    put(pointer, kImage + vtable);
    put(pointer + 8, handle);
    put(pointer + 0x20, manager);
    put(pointer + 0x18, active);
    put(pointer + 0x1c, 0);
    put(pointer + 0x44, priority);
    put(pointer + 0xe8, requested);
    if (variant) put(pointer + 0x88, variant);
    entities[handle] = pointer;
}

void refresh_queue() {
    for (std::size_t i = 0; i < production_lines.size(); ++i) {
        put(kLineArray + i * sizeof(U), production_lines[i]);
        put(production_lines[i] + 0x44, static_cast<int>(i));
    }
    put(kProductionManager + 0x60, static_cast<int>(production_lines.size() + 4));
    put(kProductionManager + 0x64, static_cast<int>(production_lines.size()));
}

void* fake_parse_tag(void* destination, const NativeString* input) {
    if (!input || input->size != 3 || std::memcmp(input->inline_data, "ITA", 3) != 0) return nullptr;
    const int index = 7;
    std::memcpy(destination, &index, sizeof(index));
    return destination;
}

void* fake_resolve(const std::uint64_t* handle) {
    if (!handle) return nullptr;
    const auto it = entities.find(*handle);
    return it == entities.end() ? nullptr : reinterpret_cast<void*>(it->second);
}

void* fake_allocate(std::size_t size) {
    auto* memory = static_cast<unsigned char*>(std::calloc(1, size));
    if (memory) {
        ++allocations;
        local_allocations[reinterpret_cast<U>(memory)] = size;
    }
    return memory;
}

void fake_destroy(void* command, unsigned) {
    if (!command) return;
    ++destructions;
    const U address = reinterpret_cast<U>(command);
    local_allocations.erase(address);
    std::free(command);
}

void* fake_add_constructor(void* command, const int* country, const EntityRefArgument* model,
                           const EntityRefArgument* manufacturer, unsigned char front) {
    const U address = reinterpret_cast<U>(command);
    put(address, kImage + 0x2a0fbc8);
    put(address + 0x28, get<int>(reinterpret_cast<U>(country)));
    put(address + 0x2c, model->handle);
    put(address + 0x34, manufacturer ? manufacturer->handle : std::uint64_t{});
    put(address + 0x3c, front);
    return command;
}

void* fake_set_constructor(void* command, const EntityRefArgument* line, const EntityRefArgument* model) {
    const U address = reinterpret_cast<U>(command);
    put(address, kImage + 0x2a0ff88);
    put(address + 0x28, line->handle);
    put(address + 0x30, model->handle);
    return command;
}

void* fake_remove_constructor(void* command, const EntityRefArgument* line) {
    const U address = reinterpret_cast<U>(command);
    put(address, kImage + 0x2a10048);
    put(address + 0x28, line->handle);
    return command;
}

void* fake_refit_remove_constructor(void* command,const EntityRefArgument* line){
    const U address=reinterpret_cast<U>(command);put(address,kImage+0x2a10108);put(address+0x28,line->handle);return command;
}
bool fake_refit_blocked=false;
void* fake_ship_refit(void* ship){const auto h=get<std::uint64_t>(reinterpret_cast<U>(ship)+0x738);return entities.contains(h)?reinterpret_cast<void*>(entities[h]):nullptr;}
bool fake_ship_refit_blocked(void*){return fake_refit_blocked;}
bool fake_can_execute(void* command, void*) {
    ++can_execute_calls;
    if (!command) return false;
    const U address = reinterpret_cast<U>(command);
    const U vtable = get<U>(address);
    if (vtable == kImage + 0x2a0fbc8) {
        const int country = get<int>(address + 0x28);
        const auto model = get<std::uint64_t>(address + 0x2c);
        const auto manufacturer = get<std::uint64_t>(address + 0x34);
        const auto found = entities.find(model);
        if (country != 7 || found == entities.end()) return false;
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 7
        if (manufacturer != 0) return false;
#else
        if (get<std::uint64_t>(found->second + 0x1ec) != manufacturer) return false;
#endif
    } else if (vtable == kImage + 0x2a0ff88) {
        const auto line = get<std::uint64_t>(address + 0x28);
        const auto model = get<std::uint64_t>(address + 0x30);
        if (!entities.contains(line) || !entities.contains(model)) return false;
    } else if ((vtable == kImage + 0x2a10048 || vtable == kImage+0x2a10108)) {
        const auto line = get<std::uint64_t>(address + 0x28);
        if (!entities.contains(line)) return false;
    } else {
        return false;
    }
    return can_execute_result;
}

std::int64_t* fake_efficiency_current(void* line, std::int64_t* out, void* logger) {
    assert(logger == nullptr);
    ++efficiency_current_calls;
    *out = line == reinterpret_cast<void*>(kLineA) ? 2097152 : 1048576;
    return out;
}

std::int64_t* fake_line_average(void* line, std::int64_t* out) {
    ++efficiency_average_calls;
    *out = line == reinterpret_cast<void*>(kLineA) ? 4915200 : 3276800;
    return out;
}

#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
bool fake_military_land(void* type) { return get<unsigned char>(reinterpret_cast<U>(type) + 0x700) == 1; }
bool fake_military_air(void* type) { return get<unsigned char>(reinterpret_cast<U>(type) + 0x700) == 3; }
bool fake_naval(void* type) { return get<unsigned char>(reinterpret_cast<U>(type) + 0x700) == 2; }
#endif

bool fake_normal_gui_excluded(void* variant) {
    ++normal_gui_filter_calls;
    return get<unsigned char>(reinterpret_cast<U>(variant) + 0x41e) != 0;
}

#ifdef IRON_PRODUCTION_DISCOVERY_V10
bool mio_visible=true, mio_compatible=true;
std::int64_t* fake_efficiency_cap(void*,std::int64_t* out){*out=8500000;return out;}
std::int64_t* fake_cap_convert(const std::int64_t* in,std::int64_t* out){*out=*in*32768/100000;return out;}
bool fake_mio_visible(void*) {return mio_visible;}
bool fake_mio_compatible(void*,void*) {return mio_compatible;}
bool fake_mio_applicable(void* org, void* variant, const int* country) {
    return org == reinterpret_cast<void*>(kObjects+0x1d000) && variant != nullptr && *country == 7;
}
#endif
void* fake_get_queue(void* idler) {
    return idler == reinterpret_cast<void*>(kIdler) ? reinterpret_cast<void*>(kQueue) : nullptr;
}

bool fake_post(void* queue, void* command, unsigned char) {
    ++posts;
    if (queue != reinterpret_cast<void*>(kQueue) || !command) return false;
    const U address = reinterpret_cast<U>(command);
    const auto command_vtable = get<U>(address);
    if (!post_accepts) {
        local_allocations.erase(address);
        std::free(command);
        return false;
    }
    if (command_vtable == kImage + 0x2a0fbc8) {
        const auto model_handle = get<std::uint64_t>(address + 0x2c);
        const auto model_it = entities.find(model_handle);
        assert(model_it != entities.end());
        const U line = kObjects + 0x18000 + static_cast<U>(posts) * 0x1000;
        const bool naval =
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
            fake_naval(reinterpret_cast<void*>(get<U>(model_it->second + 0x3f0)));
#else
            false;
#endif
        const std::uint64_t handle = (static_cast<std::uint64_t>(next_line_id++) << 32) | (naval ? 57 : 56);
        set_line(line, handle, naval ? 0x29f86a0 : 0x29f8520, static_cast<int>(production_lines.size()),
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 17
                 naval ? 1 : 0,
#else
                 0,
#endif
                 0,
                 model_it->second);
        production_lines.push_back(line);
        refresh_queue();
    } else if (command_vtable == kImage + 0x2a0ff88) {
        const auto line_handle = get<std::uint64_t>(address + 0x28);
        const auto model_handle = get<std::uint64_t>(address + 0x30);
        const auto line_it = entities.find(line_handle);
        const auto model_it = entities.find(model_handle);
        assert(line_it != entities.end() && model_it != entities.end());
        put(line_it->second + 0x88, model_it->second);
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
        put(line_it->second+0x38,std::int64_t{0});put(line_it->second+0x28,std::int64_t{12000000});put(line_it->second+0x118,20);
#endif
    } else if ((command_vtable == kImage + 0x2a10048 || command_vtable == kImage+0x2a10108)) {
        const auto line_handle = get<std::uint64_t>(address + 0x28);
        const auto line_it = entities.find(line_handle);
        assert(line_it != entities.end());
        const U line = line_it->second;
        production_lines.erase(std::remove(production_lines.begin(), production_lines.end(), line),
                               production_lines.end());
        entities.erase(line_handle);
        refresh_queue();
    } else {
        assert(false && "unexpected CCommand vtable");
    }
    local_allocations.erase(address);
    std::free(command);
    return true;
}

void setup() {
    image = kImage;
    const int country_count = 16;
    put(kImage + 0x33dd6b0, kState);
    put(kState + 0x310, kCountryTable);
    put(kState + 0x31c, country_count);
    put(kState + 0x520, 7);
    put(kState + 0x468, 60793794);
    put(kCountryTable + 7 * sizeof(U), kCountry);
    put(kImage + 0x33ddb10, kIdler);
    put(kCountry, kImage + 0x2864730);
    put(kCountry + 8, 7);
    put(kCountry + 0xf68, kProductionManager);
    put(kCountry + 0xf90, kPoliticalManager);
    put(kIdler, kImage + 0x29e58d8);
    put(kIdler + 0x6c1, static_cast<unsigned char>(1));
    put(kProductionManager + 0x2a8, kCountry);
    put(kProductionManager + 0x58, kLineArray);
    put(kPoliticalManager + 0xc8, kCountry);
    put(kPoliticalManager + 0xe0, std::int64_t{12345600});

    put(kVariantA, kImage + 0x29ce250);
    put(kVariantA + 8, std::uint64_t{0x68e00000046});
    put(kVariantA + 0x1ec, std::uint64_t{0});
    put(kVariantA + 0x3f0, kTypeA);
    put(kTypeA, kImage + 0x29b5e20);
    put(kTypeA + 0x446, static_cast<unsigned char>(1));
    put_native_text(kTypeA + 0xd8, "infantry_1");
    entities[0x68e00000046ULL] = kVariantA;

    put(kVariantB, kImage + 0x29ce250);
    put(kVariantB + 8, std::uint64_t{0x69200000046});
    put(kVariantB + 0x1ec, std::uint64_t{0});
    put(kVariantB + 0x3f0, kTypeB);
    put(kTypeB, kImage + 0x29b5e20);
    put(kTypeB + 0x446, static_cast<unsigned char>(1));
    put_native_text(kTypeB + 0xd8, "artillery_1");
    entities[0x69200000046ULL] = kVariantB;

    set_line(kLineA, 0xa100000038ULL, 0x29f8520, 0, 3, 2, kVariantA);
    set_line(kLineB, 0x39e00000038ULL, 0x29f8520, 1, 4, 3, kVariantB);
    set_line(kNavalLine, 0x200000039ULL, 0x29f86a0, 2, 2, 2,
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
             kVariantC
#else
             0
#endif
    );
    production_lines = {kLineA, kLineB, kNavalLine};
    refresh_queue();

    put(kProductionManager + 0xa0, kVariantPool);
    put(kProductionManager + 0xac, 6);
    const std::array<std::tuple<U, U, std::uint64_t, std::string_view, int, unsigned char>, 4> extra = {{
        {kVariantC, kTypeC, 0x6a100000046ULL, "motorized_2", 0, static_cast<unsigned char>(1)},
        {kVariantD, kTypeD, 0x6a200000046ULL, "outdated_1", 1, static_cast<unsigned char>(1)},
        {kVariantE, kTypeE, 0x6a300000046ULL, "hidden_1", 0, static_cast<unsigned char>(0)},
        {kVariantF, kTypeF, 0x6a400000046ULL, "native_filter_1", 0, static_cast<unsigned char>(1)},
    }};
    for (const auto& [variant, type, handle, key, unavailable, type_candidate] : extra) {
        put(variant, kImage + 0x29ce250);
        put(variant + 8, handle);
        put(variant + 0x20, unavailable);
        put(variant + 0x1ec, std::uint64_t{0});
        put(variant + 0x3f0, type);
        put(type, kImage + 0x29b5e20);
        put(type + 0x446, type_candidate);
        put_native_text(type + 0xd8, key);
        entities[handle] = variant;
    }
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
    for (U type : {kTypeA, kTypeB, kTypeC, kTypeD, kTypeE, kTypeF})
        put(type + 0x700, static_cast<unsigned char>(1));
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
    put(kTypeC + 0x700, static_cast<unsigned char>(2));
#endif
    put(kVariantF + 0x41e, static_cast<unsigned char>(1));
    const std::array<U, 6> pool = {kVariantA, kVariantB, kVariantC, kVariantD, kVariantE, kVariantF};
    for (std::size_t i = 0; i < pool.size(); ++i) put(kVariantPool + i * sizeof(U), pool[i]);
}

}  // namespace

bool IronProductionLifecycleTestRead(U address, void* output, std::size_t size) {
    if (!output && size) return false;
    auto copy_region = [&](const Region& region) {
        if (address < region.base || size > region.bytes.size() ||
            address - region.base > region.bytes.size() - size) return false;
        std::memcpy(output, region.bytes.data() + (address - region.base), size);
        return true;
    };
    if (copy_region(image_memory) || copy_region(object_memory)) return true;
    for (const auto& [base, length] : local_allocations) {
        if (address >= base && size <= length && address - base <= length - size) {
            std::memcpy(output, reinterpret_cast<const void*>(address), size);
            return true;
        }
    }
    return false;
}

void* IronProductionLifecycleTestFunction(std::uintptr_t rva) {
    switch (rva) {
        case 0x1168ae0: return reinterpret_cast<void*>(&fake_parse_tag);
        case 0x2284870: return reinterpret_cast<void*>(&fake_resolve);
        case 0x25a01dc: return reinterpret_cast<void*>(&fake_allocate);
        case 0x11cd270: return reinterpret_cast<void*>(&fake_add_constructor);
        case 0x11d1550: return reinterpret_cast<void*>(&fake_set_constructor);
        case 0x11d0210: return reinterpret_cast<void*>(&fake_remove_constructor);
        case 0x11d0320: return reinterpret_cast<void*>(&fake_refit_remove_constructor);
        case 0x11f1900: return reinterpret_cast<void*>(&fake_can_execute);
        case 0xc90240: return reinterpret_cast<void*>(&fake_ship_refit);
        case 0xc8a210: return reinterpret_cast<void*>(&fake_ship_refit_blocked);
        case 0x11edb10: return reinterpret_cast<void*>(&fake_can_execute);
        case 0x11f2c30: return reinterpret_cast<void*>(&fake_can_execute);
        case 0x11f18b0: return reinterpret_cast<void*>(&fake_can_execute);
        case 0xe22190: return reinterpret_cast<void*>(&fake_destroy);
        case 0xe220f0: return reinterpret_cast<void*>(&fake_destroy);
        case 0x244930: return reinterpret_cast<void*>(&fake_destroy);
        case 0x19bf350: return reinterpret_cast<void*>(&fake_efficiency_current);
        case 0x19bef10: return reinterpret_cast<void*>(&fake_line_average);
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
        case 0xcf4fe0: return reinterpret_cast<void*>(&fake_military_land);
        case 0xcf4e10: return reinterpret_cast<void*>(&fake_military_air);
        case 0xcf5570: return reinterpret_cast<void*>(&fake_naval);
#endif
        case 0xc33e20: return reinterpret_cast<void*>(&fake_normal_gui_excluded);
#ifdef IRON_PRODUCTION_DISCOVERY_V10
        case 0x19c0bf0:return reinterpret_cast<void*>(&fake_efficiency_cap);
        case 0x2572c20:return reinterpret_cast<void*>(&fake_cap_convert);
        case 0xe28b60:return reinterpret_cast<void*>(&fake_mio_visible);
        case 0xe24980:return reinterpret_cast<void*>(&fake_mio_compatible);
        case 0xe23d30: return reinterpret_cast<void*>(&fake_mio_applicable);
#endif
        case 0xb8e400: return reinterpret_cast<void*>(&fake_get_queue);
        case 0x22c4250: return reinterpret_cast<void*>(&fake_post);
        default: return nullptr;
    }
}

int main() {
    setup();
    std::string input;
    while (std::getline(std::cin, input)) {
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 8
        if (input == "host_candidate_naval") {
            put(kTypeC + 0x700, static_cast<unsigned char>(2));
            continue;
        }
        if (input == "host_candidate_unknown") {
            put(kTypeC + 0x700, static_cast<unsigned char>(0));
            continue;
        }
        if (input == "host_candidate_air") {
            put(kTypeC + 0x700, static_cast<unsigned char>(3));
            continue;
        }
        if (input == "host_candidate_unknown_key") {
            put(kTypeC + 0xd8 + 0x10, std::uint64_t{1000});
            continue;
        }
        if (input == "host_candidate_bad_type_identity") {
            put(kTypeC, kImage + 0x29b5e21);
            continue;
        }
#endif
        #if IRON_PRODUCTION_LIFECYCLE_VERSION >= 9
#if IRON_PRODUCTION_LIFECYCLE_VERSION >= 15
        if(input=="host_refit_line"){
            const U ship=kObjects+0x1b000;
            entities.erase(0x200000039ULL);
            set_line(kNavalLine,0x200000047ULL,0x29f8c60,2,2,2,kVariantC);
            put(kNavalLine+0x118,std::uint64_t{0x100000033});put(ship,kImage+0x29d4888);put(ship+8,std::uint64_t{0x100000033});entities[0x100000033]=ship;put(ship+0x738,std::uint64_t{0x200000047});
            continue;
        }
        if(input=="host_refit_menu_blocked"){fake_refit_blocked=true;continue;}
        if(input=="host_refit_backref_bad"){put(kObjects+0x1b000+0x738,std::uint64_t{0x99900000047});continue;}
        if(input=="host_refit_ship_stale"){entities.erase(0x100000033);continue;}
#endif
#if IRON_PRODUCTION_LIFECYCLE_VERSION == 18 || IRON_PRODUCTION_LIFECYCLE_VERSION == 19
        if(input=="host_active_naval_work"){
            put(kNavalLine+0x18,1);put(kNavalLine+0xe8,1);put(kNavalLine+0x38,std::int64_t{2000000});put(kNavalLine+0x28,std::int64_t{8000000});put(kNavalLine+0x30,std::int64_t{3000000});put(kNavalLine+0x118,10);put(kNavalLine+0x48,-1);continue;
        }
        if(input=="host_new_work"){put(kNavalLine+0x38,std::int64_t{500000});continue;}
        if(input=="host_same_definition"){put(kVariantD+0x3f0,kTypeC);continue;}
#endif
        if (input == "host_extra_naval_target") {put(kVariantD+0x20,0);put(kTypeD+0x700,static_cast<unsigned char>(2));continue;}
        if (input == "host_naval_has_mio") {put(kNavalLine+0x90,std::uint64_t{0x10000004f});continue;}
        if (input == "host_naval_variant_stale") { entities.erase(0x6a100000046ULL); continue; }
        if (input == "host_naval_bad_vtable") { put(kNavalLine, kImage + 0x29f8520); continue; }
#endif
        if (input == "host_poison_variant_metadata") {
            put(kVariantC + 0x1ec, std::uint64_t{100000} << 32);
            put(kVariantD + 0x1ec, std::uint64_t{900000} << 32);
            continue;
        }
        if (input == "host_poison_filtered_key") {
            put(kTypeD + 0xd8 + 0x10, std::uint64_t{1000});
            continue;
        }
        if (input == "host_duplicate_candidate") {
            put(kVariantPool + 5 * sizeof(U), kVariantC);
            continue;
        }
        if (input == "host_candidate_resolve_stale") {
            entities.erase(0x6a100000046ULL);
            continue;
        }
        if (input == "host_unpause") {
            put(kIdler + 0x6c1, static_cast<unsigned char>(0));
            continue;
        }
        if (input == "host_pause") {
            put(kIdler + 0x6c1, static_cast<unsigned char>(1));
            continue;
        }
        if (input == "host_next_day") {
            put(kState + 0x468, get<int>(kState + 0x468) + 1);
            continue;
        }
        if (input == "host_can_execute_false") {
            can_execute_result = false;
            continue;
        }
        if (input == "host_can_execute_true") {
            can_execute_result = true;
            continue;
        }
        if (input == "host_post_refuse") {
            post_accepts = false;
            continue;
        }
        if (input == "host_post_accept") {
            post_accepts = true;
            continue;
        }
        if (input == "host_counts") {
            std::cout << "{\"allocations\":" << allocations << ",\"destructions\":" << destructions
                      << ",\"can_execute_calls\":" << can_execute_calls << ",\"posts\":" << posts
                      << ",\"efficiency_current_calls\":" << efficiency_current_calls
                      << ",\"efficiency_average_calls\":" << efficiency_average_calls
                      << ",\"normal_gui_filter_calls\":" << normal_gui_filter_calls
                      << ",\"queue_count\":" << production_lines.size() << "}" << std::endl;
            continue;
        }
#ifdef IRON_PRODUCTION_DISCOVERY_V10
        if (input == "host_add_org") {
            const U org=kObjects+0x1d000, data=kObjects+0x1c000;
            put(kProductionManager+0x130,data);put(kProductionManager+0x138,1);put(kProductionManager+0x13c,1);
            put(data,org);put(org,kImage+0x29e4568);put(org+8,std::uint64_t{0x10000004f});
            put(org+0x120,7);put(org+0x38,500);put_native_text(org+0x40,"Ansaldo");entities[0x10000004f]=org;
            continue;
        }
        if (input == "host_hide_org") {mio_visible=false;continue;}
        if (input == "host_incompatible_org") {mio_compatible=false;continue;}
        if (input == "host_assign_org") {put(kNavalLine+0x90,std::uint64_t{0x10000004f});continue;}
        if (input == "host_stale_org") {entities.erase(0x10000004f);continue;}
        if (input == "host_foreign_org") {put(kObjects+0x1d000+0x120,8);continue;}
        if (input == "host_bad_assignment") {put(kNavalLine+0x90,std::uint64_t{0x9990000004f});continue;}
        const auto* result = discovery_callback(image, input.c_str());
#else
        const auto* result = IronProductionLifecycleTestCallback(image, input.c_str());
#endif
        std::cout << (result ? result : "{}") << std::endl;
    }
    return 0;
}
