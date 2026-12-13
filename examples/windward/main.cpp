#include "aether.hpp"
#include <cmath>
#include <cstring>
#include "flock.h"

static void animate(float time, void* data) {
    Bird birds[112];
    buildFleet(birds, time);
    static_assert(sizeof(Bird) == 32, "Expected two Metal float4 vectors");
    std::memcpy(data, birds, sizeof birds);
}

int main(int argc, char** argv) {
    const aether::Scene windward{{"examples/windward/light.metal", "examples/windward/paper.metal",
                                  "examples/windward/sky.metal", "examples/windward/vapor.metal",
                                  "examples/windward/world.metal",
                                  "examples/windward/flight.metal"},
                                 160,
                                 67,
                                 24,
                                 animate,
                                 112 * sizeof(Bird)};
    return aether::render(argc, argv, windward);
}
