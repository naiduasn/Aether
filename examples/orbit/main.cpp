#include "aether.hpp"

int main(int argc, char** argv) {
    const aether::Scene orbit{{"examples/orbit/orbit.metal"}, 16, 9, 30};
    return aether::render(argc, argv, orbit);
}
