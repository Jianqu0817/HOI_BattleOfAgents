// Exercise the exact compiled capability response without loading a DLL or accessing HOI4.
#include "research_focus_sidecar.cpp"
#include <iostream>
int main(int argc, char** argv) {
    image = 1;
    std::cout << callback(1, argc > 1 ? argv[1] : "status") << std::endl;
}
