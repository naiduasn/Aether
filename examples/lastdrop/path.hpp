#pragma once
#include "../../engine/cinema.hpp"

namespace drop {
using namespace cinema;
constexpr double radius = 6371000;
constexpr Vec pole{0, radius, 0};
constexpr int frames = 1440, fps = 24, impact = 11;
constexpr double focal = 1.05; // in picture widths
struct Pose {
    Camera camera;
    Vec source;
};
inline Pose evaluate(double t) {
    static constexpr Key range[] = {{0, .0088},  {4, .012},    {8, .032},      {11, .105},
                                    {14, .29},   {19, 2.4},    {23, 7},        {26, 14},
                                    {31, 87},    {36, 480},    {40, 1950},     {44, 7500},
                                    {48, 52000}, {52, 580000}, {56, 10300000}, {60, 36500000}};
    static constexpr Key tilt[] = {{0, .47},  {6, .34},   {10, .46},  {13, .62},
                                   {20, .24}, {25, .155}, {28, .215}, {32, .255},
                                   {39, .47}, {44, .89},  {51, 1.19}, {60, 1.5}};
    static constexpr Key pan[] = {{0, -.24}, {8, .12},   {15, .29}, {23, .14}, {26, -.255},
                                  {29, .13}, {39, -.31}, {49, .18}, {60, .04}};
    static constexpr Key light[] = {{0, 1.04}, {12, .96}, {23, 1.08}, {40, 1}, {60, .95}};
    static constexpr Key slide[] = {{0, -.009}, {4, -.008}, {8, 0}, {9, .002}};
    static constexpr Key fall[] = {{0, .05635}, {8, .05635}, {9, .05}, {impact, 0}};
    static constexpr Key travel[] = {{0, 0},    {11, 0},   {16, .24},  {20, 3},    {25, 22},
                                     {31, 120}, {37, 620}, {43, 1900}, {50, 4300}, {60, 4300}};
    double focus = curve(t, range, true), a = curve(t, tilt), b = curve(t, pan);
    Vec forward{sin(b) * cos(a), -sin(a), cos(b) * cos(a)};
    Vec source = pole + Vec{curve(t, slide), curve(t, fall), 0};
    double z = curve(t, travel);
    // Release the stream's short bends as the camera rises. Following them
    // at valley speed would shake the whole landscape several times a second.
    double u = std::clamp((t - 26.) / 6., 0., 1.);
    double follow = 1. - u * u * u * (10. + u * (-15. + 6. * u));
    Vec target = source + Vec{follow * 2.6 * sin(z * .12) + .025 * z * sin(z * .006), 0, z};
    return {{target - forward * focus, forward, focus, curve(t, light)}, source};
}
// Integration only. Pitch in projected pixels at the 960-wide gate.
// Lead the turn around the leaf, then leave room below for the landing.
inline void track(Camera& c, double t) {
    static constexpr Key pitch[] = {{145, 0}, {162, 22}, {174, 72}, {188, 114},
                                    {202, 94}, {215, 74}, {222, 49}, {232, -34},
                                    {241, -103}, {249, -127}, {255, -113},
                                    {264, -53}, {274, -14}, {294, 0}};
    double angle = curve(t * fps, pitch) / (960 * focal);
    if (angle == 0.)
        return;
    Vec f = c.forward;
    double h = hypot(f.x, f.z);
    Vec up{-f.x * f.y / h, h, -f.z * f.y / h};
    c.forward = f * cos(angle) - up * sin(angle);
}
} // namespace drop
