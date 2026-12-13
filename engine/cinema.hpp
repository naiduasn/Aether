#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>

namespace cinema {
struct Vec {
    double x, y, z;
    Vec operator+(Vec b) const { return {x + b.x, y + b.y, z + b.z}; }
    Vec operator-(Vec b) const { return {x - b.x, y - b.y, z - b.z}; }
    Vec operator*(double b) const { return {x * b, y * b, z * b}; }
};

struct Camera {
    Vec eye, forward;
    double focus, exposure;
};

// Piecewise cubic Hermite. Harmonic slopes stop on reversals and bound overshoot.
// Interpolate positive quantities spanning orders of magnitude in log space.
struct Key {
    double time, value;
};
template <size_t N> double curve(double t, const Key (&keys)[N], bool logarithmic = false) {
    static_assert(N >= 2);
    auto value = [&](size_t i) { return logarithmic ? std::log(keys[i].value) : keys[i].value; };
    auto slope = [&](size_t i) {
        if (i == 0 || i == N - 1)
            return 0.;
        double a = (value(i) - value(i - 1)) / (keys[i].time - keys[i - 1].time);
        double b = (value(i + 1) - value(i)) / (keys[i + 1].time - keys[i].time);
        return a * b <= 0 ? 0. : 2 * a * b / (a + b);
    };
    size_t i = 0;
    while (i + 2 < N && t > keys[i + 1].time)
        ++i;
    double dt = keys[i + 1].time - keys[i].time;
    double u = std::clamp((t - keys[i].time) / dt, 0., 1.);
    double v = 1 - u;
    double result = value(i) * v * v * (1 + 2 * u) + value(i + 1) * u * u * (1 + 2 * v) +
                    dt * u * v * (v * slope(i) - u * slope(i + 1));
    return logarithmic ? std::exp(result) : result;
}

// A floating origin on a binary grid near the eye. Subtract in double before
// packing either endpoint. Never add the planetary translation back on GPU.
struct Space {
    Vec origin;
    explicit Space(Camera c) {
        double cell = std::exp2(std::floor(std::log2(c.focus)));
        auto snap = [cell](double x) { return std::nearbyint(x / cell) * cell; };
        origin = {snap(c.eye.x), snap(c.eye.y), snap(c.eye.z)};
    }
};
} // namespace cinema
