#pragma once
#include <vector>

namespace aether {
struct Scene {
    // Paths are relative to the repository root, in Metal compilation order.
    std::vector<const char*> shaders;
    unsigned aspectWidth;
    unsigned aspectHeight;
    unsigned fps;
    // The host writes the matching Metal SceneData struct before each sample.
    // Leave this null to use a single zero-initialized uint.
    void (*sample)(float seconds, void* data) = nullptr;
    unsigned dataBytes = sizeof(unsigned);
};

int render(int argc, char** argv, const Scene& scene);
} // namespace aether
