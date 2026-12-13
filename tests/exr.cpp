// Optional interoperability probe. Reads and writes through OpenEXR C++.
#include <ImfChannelList.h>
#include <ImfFrameBuffer.h>
#include <ImfHeader.h>
#include <ImfInputFile.h>
#include <ImfOutputFile.h>
#include <ImfStandardAttributes.h>
#include <chrono>
#include <iostream>
#include <vector>

using namespace OPENEXR_IMF_NAMESPACE;
using Clock = std::chrono::steady_clock;

int main(int argc, char** argv) {
    if (argc != 3)
        return 2;
    const int w = 1920, h = 804;
    const char* names[] = {"B", "G", "N.X", "N.Y", "N.Z", "R", "albedo.B", "albedo.G", "albedo.R"};
    std::vector<char> pixels(w * h * 9 * 4);
    FrameBuffer fb;
    Header header(w, h);
    header.compression() = NO_COMPRESSION;
    addChromaticities(header, Chromaticities());
    for (int i = 0; i < 9; ++i) {
        header.channels().insert(names[i], Channel(FLOAT));
        fb.insert(names[i], Slice(FLOAT, pixels.data() + i * w * 4, 4, w * 9 * 4));
    }
    auto read = [&](const char* path) {
        InputFile input(path);
        if (!input.isComplete() || input.header().dataWindow() != header.dataWindow() ||
            chromaticities(input.header()) != chromaticities(header))
            throw std::runtime_error("bad header");
        for (auto name : names)
            if (input.header().channels()[name].type != FLOAT)
                throw std::runtime_error("not float");
        input.setFrameBuffer(fb);
        input.readPixels(0, h - 1);
    };
    auto start = Clock::now();
    auto elapsed = [&]() {
        auto now = Clock::now();
        std::cerr << std::chrono::duration<double>(now - start).count() << " ";
        start = now;
    };
    read(argv[1]);
    elapsed();
    auto original = pixels;
    start = Clock::now();
    {
        OutputFile output(argv[2], header);
        output.setFrameBuffer(fb);
        output.writePixels(h);
    }
    elapsed();
    std::fill(pixels.begin(), pixels.end(), 0);
    start = Clock::now();
    read(argv[2]);
    elapsed();
    if (pixels != original)
        return 1;
    std::cerr << "\n";
    std::cout.write(pixels.data(), pixels.size());
}
