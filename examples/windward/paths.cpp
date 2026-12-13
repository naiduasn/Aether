// Windward's camera and the three scored towers, evaluated on the CPU in double precision.
// A transcription of track() and towers() in world.metal and the camera in flight.metal.
// paths.py pins those shader files, so an edit there refuses the export until this file follows.
#include "../../engine/cinema.hpp"
#include <cstdio>

using cinema::Vec;

static double ss(double a, double b, double x) {
    double t = std::clamp((x - a) / (b - a), 0., 1.);
    return t * t * (3 - 2 * t);
}
static double dot(Vec a, Vec b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static Vec cross(Vec a, Vec b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
static Vec unit(Vec a) { return a * (1 / std::sqrt(dot(a, a))); }

static Vec track(double t) {
    double x = (1 - ss(13, 18, t)) * (7.8 * sin(t * 1.047 - 1.99) + 2 * sin(.44 * t)) * ss(1, 6, t) +
               6 * sin(t * .62) * ss(21, 27, t);
    double y = 1.35 + .38 * sin(t * 1.89) + .58 * ss(1, 5, t) + 2.6 * ss(6, 8.5, t) -
               2.75 * ss(8.7, 11.5, t) + 14.3 * ss(12.5, 19.6, t) + 33 * ss(21, 34, t);
    double back = std::max(9 - t, 0.);
    return {x, y, 23 * (t - 20) + 1.1 * back * back};
}
static double rollAt(double t) {
    return .115 * sin(1.84 * t) + .036 * sin(t * 3.1) +
           .55 * sin(1.047 * t - 1.99) * ss(1, 6, t) * (1 - ss(13, 18, t)) +
           .24 * sin(t * .62) * ss(21, 26, t);
}

struct Eye {
    Vec position, right;
};
static Eye camera(double t) {
    Vec hero = track(t), fw = unit(track(t + .02) - track(t - .02));
    double bank = rollAt(t);
    double open = ss(0, 6.7, t), climb = ss(14, 19.5, t), launch = ss(21, 30, t), end = ss(29, 36, t);
    double dist = 2.39 + 4.07 * open + 2 * ss(7, 12, t) + 1.9 * climb - 3 * ss(19.5, 23.4, t) +
                  3.6 * launch + 4.6 * end;
    double yaw = 1.04 * (1 - open) + .16 * sin(.72 * t) * open * (1 - climb) +
                 .135 * sin(.52 * t + 1) * launch * (1 - end);
    double elev = .54 - .32 * open + .048 * sin(1.5 * t) * open * (1 - launch) - .08 * climb +
                  .006 * launch - .15 * end;
    double chase = .88 * open * (1 - climb) + .38 * launch * (1 - end);
    Vec back = unit({sin(yaw) - fw.x * chase, sin(elev) - fw.y * .57 * open, -cos(yaw)});
    Vec look = back * -1;
    Vec cr = unit(cross({0, 1, 0}, look)), cu = cross(look, cr);
    double tilt = (.49 * bank * open + .055 * sin(t * .67)) * (1 - end);
    return {hero + back * dist, cr * cos(tilt) + cu * sin(tilt)};
}

int main() {
    // Towers 4, 9 and 12 of towers(): side +1, -1, +1, centred 4.1 + 6.9 m off the track, 6 m behind
    // the glider at the scored time. The acoustic point is on the tower's axis at the glider's height then.
    const struct {
        int index;
        double seconds, side;
    } towers[] = {{4, 8, 1}, {9, 11, -1}, {12, 14, 1}};
    for (auto [index, seconds, side] : towers) {
        Vec path = track(seconds);
        Vec at{path.x + side * 11, path.y, path.z - 6};
        // When the camera's z reaches the tower's: bisect within two seconds of the scored pass.
        double lo = seconds - 2, hi = seconds + 2;
        for (int i = 0; i < 80; ++i) {
            double mid = (lo + hi) / 2;
            (camera(mid).position.z < at.z ? lo : hi) = mid;
        }
        // Closest approach: golden-section search for the least distance within a second of the pass.
        auto distance = [&](double t) {
            Vec d = at - camera(t).position;
            return std::sqrt(dot(d, d));
        };
        double a = seconds - 1, b = seconds + 1, g = (std::sqrt(5.) - 1) / 2;
        for (int i = 0; i < 120; ++i) {
            double c = b - g * (b - a), d = a + g * (b - a);
            if (distance(c) < distance(d))
                b = d;
            else
                a = c;
        }
        printf("tower %d %.17g %.17g %.17g %.17g %.17g\n", index, at.x, at.y, at.z, (lo + hi) / 2, (a + b) / 2);
    }
    // Half-frame knots over 36 s at 24 fps: both coverage ends and every shutter centre.
    for (int tick = 0; tick <= 36 * 48; ++tick) {
        Eye eye = camera(tick / 48.);
        printf("knot %d %.17g %.17g %.17g %.17g %.17g %.17g\n", tick, eye.position.x, eye.position.y,
               eye.position.z, eye.right.x, eye.right.y, eye.right.z);
    }
}
