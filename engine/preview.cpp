// Supply a composed shader to the standard renderer. Arguments before the
// renderer's width are scene, aspect numerator, aspect denominator and fps.
#include "aether.hpp"
#include <charconv>
#include <cstring>

int main(int argc, char** argv) {
    if (argc != 10 && argc != 11)
        return 2;
    aether::Scene scene{};
    scene.shaders.push_back(argv[1]);
    int index = 2;
    for (auto* value : {&scene.aspectWidth, &scene.aspectHeight, &scene.fps}) {
        const char* text = argv[index++];
        const char* end = text + std::strlen(text);
        auto parsed = std::from_chars(text, end, *value);
        if (parsed.ec != std::errc{} || parsed.ptr != end || !*value)
            return 2;
    }
    argv[index - 1] = argv[0];
    return aether::render(argc - index + 1, argv + index - 1, scene);
}
