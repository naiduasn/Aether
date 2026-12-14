#include "path.hpp"
#include <cstdio>
#include <cstring>

// Half-frame knots include both coverage endpoints and every shutter centre.
int main(int argc, char** argv) {
    bool tracked = argc == 2 && !strcmp(argv[1], "--tracked");
    if (argc != 1 && !tracked)
        return 1;
    printf("%.17g %d\n", drop::focal, drop::impact);
    for (int tick = 0; tick <= 2 * drop::frames; ++tick) {
        double t = double(tick) / (2 * drop::fps);
        auto [camera, source] = drop::evaluate(t);
        if (tracked)
            drop::track(camera, t);
        auto xyz = [](cinema::Vec v) { printf("%.17g %.17g %.17g ", v.x, v.y, v.z); };
        xyz(camera.eye);
        xyz(camera.forward);
        xyz(source);
        printf("%.17g %.17g\n", camera.focus, camera.exposure);
    }
}
