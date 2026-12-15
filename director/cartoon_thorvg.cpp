// ThorVG CPU adapter for Aether cartoon pictures (Aether 1.3 F2). See director/cartoon_thorvg.md.
//
// director/cartoon_thorvg.py evaluates the prepared picture with Director's evaluator and streams one text
// scene per frame on stdin. This program draws each scene with ThorVG's CPU (software) canvas and writes
// tightly packed opaque RGBA8 to stdout. It holds no animation state: every frame is rebuilt from its scene.
//
//   cartoon-thorvg probe            print the linked ThorVG version
//   cartoon-thorvg render < SCENE   raw RGBA8 frames to stdout
//
// SCENE grammar (whitespace separated, decimal numbers, refused on any deviation):
//   aether-thorvg 1 WIDTH HEIGHT
//   d INDEX COUNT                      drawing INDEX (0, 1, 2, ... in order) with COUNT shapes:
//     e CX CY RX RY R G B A            ellipse in the drawing's local units
//     p N X1 Y1 ... XN YN R G B A      even-odd polygon with N >= 3 points
//   f R G B LAYERS                     one frame: opaque background, then LAYERS in paint order:
//     l DRAWING A B C D E F MASK [MA MB MC MD ME MF]
//                                      x' = A x + C y + E, y' = B x + D y + F in output pixels.
//                                      MASK is -1 or a drawing whose alpha, at its own matrix, masks the layer.
//   end FRAMES                         required last line: the number of frames sent
// Colors are straight-alpha display sRGB code values 0..255. Numbers are plain decimals. A layer wholly outside
// the frame is skipped; a layer reaching beyond 1e6 pixels on any side is refused. Nothing else is accepted.

#include <thorvg.h>

#include <cctype>
#include <cerrno>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

constexpr long kMaxSide = 16384;
constexpr long kMaxCount = 1 << 20;
constexpr uint32_t kMinAlpha = 240;
constexpr float kMaxReach = 1e6f;  // output pixels; far larger coordinates stall the scanline rasterizer

struct Shape {
    bool ellipse;
    std::vector<float> v;  // ellipse: cx cy rx ry; polygon: x y pairs
    uint8_t rgba[4];
};

[[noreturn]] void fail(const std::string& why) { throw std::runtime_error(why); }

void check(tvg::Result r, const char* what) {
    if (r != tvg::Result::Success) fail(std::string("thorvg ") + what + " failed (" + std::to_string(int(r)) + ")");
}

struct Reader {
    std::string token;

    bool next() {
        token.clear();
        int c;
        while ((c = std::getchar()) != EOF && std::isspace(c)) {}
        if (c == EOF) return false;
        do token.push_back(char(c)); while ((c = std::getchar()) != EOF && !std::isspace(c));
        return true;
    }
    std::string word() {
        if (!next()) fail("unexpected end of scene");
        return token;
    }
    void expect(const char* w) {
        if (word() != w) fail(std::string("expected '") + w + "', got '" + token + "'");
    }
    long integer(long lo, long hi) {
        word();
        char* end = nullptr;
        errno = 0;
        long v = std::strtol(token.c_str(), &end, 10);
        if (errno || *end || token.empty() || v < lo || v > hi) fail("bad integer '" + token + "'");
        return v;
    }
    float number() {
        word();
        if (token.find_first_not_of("0123456789+-.eE") != std::string::npos) fail("bad number '" + token + "'");
        char* end = nullptr;
        errno = 0;
        double v = std::strtod(token.c_str(), &end);
        if (errno || *end || !std::isfinite(v) || std::fabs(v) > 1e7) fail("bad number '" + token + "'");
        return float(v);
    }
    void color(uint8_t out[4]) {
        for (int i = 0; i < 4; ++i) out[i] = uint8_t(integer(0, 255));
    }
    tvg::Matrix matrix() {
        float m[6];
        for (float& x : m) x = number();
        // Aether [a b c d e f] maps x' = a x + c y + e, y' = b x + d y + f.
        return {m[0], m[2], m[4], m[1], m[3], m[5], 0, 0, 1};
    }
};

// Output-pixel bounds of a drawing: ellipse bounding-box corners or polygon points through the matrix.
void bounds(const std::vector<Shape>& drawing, const tvg::Matrix& m, float box[4]) {
    box[0] = box[1] = INFINITY;
    box[2] = box[3] = -INFINITY;
    auto add = [&](float x, float y) {
        float X = m.e11 * x + m.e12 * y + m.e13, Y = m.e21 * x + m.e22 * y + m.e23;
        box[0] = std::fmin(box[0], X), box[1] = std::fmin(box[1], Y);
        box[2] = std::fmax(box[2], X), box[3] = std::fmax(box[3], Y);
    };
    for (const Shape& s : drawing) {
        if (s.ellipse) {
            for (int sx = -1; sx <= 1; sx += 2)
                for (int sy = -1; sy <= 1; sy += 2) add(s.v[0] + sx * s.v[2], s.v[1] + sy * s.v[3]);
        } else {
            for (size_t i = 0; i < s.v.size(); i += 2) add(s.v[i], s.v[i + 1]);
        }
    }
    for (int i = 0; i < 4; ++i)
        if (!(std::fabs(box[i]) <= kMaxReach)) fail("layer reaches beyond 1e6 pixels");
}

tvg::Scene* build(const std::vector<Shape>& drawing, const tvg::Matrix& m) {
    auto scene = tvg::Scene::gen();
    for (const Shape& s : drawing) {
        auto shape = tvg::Shape::gen();
        if (s.ellipse) {
            check(shape->appendCircle(s.v[0], s.v[1], s.v[2], s.v[3]), "appendCircle");
        } else {
            check(shape->moveTo(s.v[0], s.v[1]), "moveTo");
            for (size_t i = 2; i < s.v.size(); i += 2) check(shape->lineTo(s.v[i], s.v[i + 1]), "lineTo");
            check(shape->close(), "close");
            check(shape->fillRule(tvg::FillRule::EvenOdd), "fillRule");
        }
        check(shape->fill(s.rgba[0], s.rgba[1], s.rgba[2], s.rgba[3]), "fill");
        check(scene->add(shape), "scene add");
    }
    check(scene->transform(m), "transform");
    return scene;
}

int render() {
    Reader in;
    in.expect("aether-thorvg");
    in.expect("1");
    const uint32_t width = uint32_t(in.integer(1, kMaxSide)), height = uint32_t(in.integer(1, kMaxSide));
    std::vector<std::vector<Shape>> drawings;
    std::vector<uint32_t> pixels(size_t(width) * height);

    check(tvg::Initializer::init(0), "init");  // no worker threads: one deterministic pass per frame
    auto canvas = tvg::SwCanvas::gen();
    if (!canvas) fail("no CPU canvas");
    // ABGR8888S is straight-alpha 0xAABBGGRR, which little-endian memory stores as R, G, B, A bytes.
    check(canvas->target(pixels.data(), width, width, height, tvg::ColorSpace::ABGR8888S), "target");

    long frames = 0;
    bool ended = false;
    while (!ended && in.next()) {
        if (in.token == "d") {
            if (in.integer(0, kMaxCount) != long(drawings.size())) fail("drawings must be numbered in order");
            long count = in.integer(1, kMaxCount);
            std::vector<Shape> drawing;
            while (count--) {
                Shape s{};
                std::string kind = in.word();
                if (kind == "e") {
                    s.ellipse = true;
                    for (int i = 0; i < 4; ++i) s.v.push_back(in.number());
                    if (!(s.v[2] > 0 && s.v[3] > 0)) fail("ellipse radii must be positive");
                } else if (kind == "p") {
                    long n = in.integer(3, kMaxCount);
                    for (long i = 0; i < 2 * n; ++i) s.v.push_back(in.number());
                } else {
                    fail("unsupported shape '" + kind + "'");
                }
                in.color(s.rgba);
                drawing.push_back(std::move(s));
            }
            drawings.push_back(std::move(drawing));
        } else if (in.token == "f") {
            uint8_t back[4];
            for (int i = 0; i < 3; ++i) back[i] = uint8_t(in.integer(0, 255));
            long layers = in.integer(0, kMaxCount);
            auto bg = tvg::Shape::gen();
            check(bg->appendRect(0, 0, float(width), float(height)), "background");
            check(bg->fill(back[0], back[1], back[2], 255), "background fill");
            check(canvas->add(bg), "add background");
            while (layers--) {
                in.expect("l");
                long d = in.integer(0, long(drawings.size()) - 1);
                tvg::Matrix m = in.matrix();
                long mask = in.integer(-1, long(drawings.size()) - 1);
                tvg::Matrix mm{};
                if (mask >= 0) mm = in.matrix();
                float box[4], mbox[4];
                if (mask >= 0) bounds(drawings[size_t(mask)], mm, mbox);  // the mask's reach is bounded too
                bounds(drawings[size_t(d)], m, box);
                if (box[2] < 0 || box[3] < 0 || box[0] > float(width) || box[1] > float(height)) continue;
                auto layer = build(drawings[size_t(d)], m);
                if (mask >= 0) check(layer->mask(build(drawings[size_t(mask)], mm), tvg::MaskMethod::Alpha), "mask");
                check(canvas->add(layer), "add layer");
            }
            check(canvas->draw(true), "draw");
            check(canvas->sync(), "sync");
            check(canvas->remove(), "remove");  // frees this frame's paints; nothing carries to the next frame
            // The background is opaque, so true coverage is 1 everywhere. ThorVG's 8-bit blend (x * a >> 8) can
            // leave 254 or 253 after translucent layers; seal it to 255. A low alpha means a hole: refuse.
            for (uint32_t& p : pixels) {
                if ((p >> 24) < kMinAlpha) fail("frame is not opaque");
                p |= 0xff000000u;
            }
            if (std::fwrite(pixels.data(), 4, pixels.size(), stdout) != pixels.size()) fail("short write");
            ++frames;
        } else if (in.token == "end") {
            if (in.integer(0, kMaxCount) != frames) fail("frame count differs from the frames sent");
            if (in.next()) fail("nothing may follow end");
            ended = true;
        } else {
            fail("unexpected '" + in.token + "'");
        }
    }
    if (!ended) fail("scene ended without 'end'");
    if (std::fflush(stdout)) fail("flush failed");
    delete canvas;
    tvg::Initializer::term();
    std::fprintf(stderr, "cartoon-thorvg: %ld frames %ux%u\n", frames, width, height);
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    const uint16_t endian = 1;
    if (*reinterpret_cast<const uint8_t*>(&endian) != 1) {
        std::fprintf(stderr, "invalid: big-endian hosts are unsupported\n");
        return 2;
    }
    try {
        if (argc == 2 && !std::strcmp(argv[1], "probe")) {
            uint32_t major = 0, minor = 0, micro = 0;
            const char* v = tvg::Initializer::version(&major, &minor, &micro);
            std::printf("thorvg %s\n", v ? v : "?");
            return 0;
        }
        if (argc == 2 && !std::strcmp(argv[1], "render")) return render();
        std::fprintf(stderr, "usage: cartoon-thorvg probe | render < SCENE\n");
        return 2;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "invalid: %s\n", e.what());
        return 2;
    }
}
