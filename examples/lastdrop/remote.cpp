// CPU precision control for a 1.35 mm separation far from the reference pole.
#include "path.hpp"
#include <cstdio>

int main() {
    using namespace drop;
    Camera camera{pole + Vec{64000, 0, 0}, {0, 0, 1}, .0088, 1};
    Vec edge = camera.eye + Vec{.00135, 0, 0};
    auto separation = [&](Vec origin) {
        return float((edge - origin).x) - float((camera.eye - origin).x);
    };
    printf("%.17g %.17g\n", separation(pole), separation(Space(camera).origin));
}
