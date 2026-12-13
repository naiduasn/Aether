#include "path.hpp"
#include <cstdio>

// Half-frame knots include both coverage endpoints and every shutter centre.
int main() {
    printf("%.17g %d\n", drop::focal, drop::impact);
    for (int tick = 0; tick <= 2 * drop::frames; ++tick) {
        double t = double(tick) / (2 * drop::fps);
        auto [camera, source] = drop::evaluate(t);
        auto xyz = [](cinema::Vec v) { printf("%.17g %.17g %.17g ", v.x, v.y, v.z); };
        xyz(camera.eye);
        xyz(camera.forward);
        xyz(source);
        printf("%.17g %.17g\n", camera.focus, camera.exposure);
    }
}
