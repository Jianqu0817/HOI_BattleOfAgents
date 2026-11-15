// Interactive protocol host for the formal v5 Python contract tests.
// Reuse the actual sidecar and original-PE execution fixture, not the lambda API stub.
#define main construction_add_engine_checks_main
#include "construction_add_engine_test.cpp"
#undef main

int main() {
    setup();
    std::string payload;
    while (std::getline(std::cin, payload)) {
        if (payload == "host_counts") {
            std::cout << "{\"allocations\":" << allocations << ",\"posts\":" << post_calls
                      << ",\"queue_count\":" << get<int>(ita_manager + 0x7c) << "}" << std::endl;
        } else {
            std::cout << run(payload.c_str()) << std::endl;
        }
    }
    for (const auto command : posted_commands) std::free(reinterpret_cast<void*>(command));
    return 0;
}
