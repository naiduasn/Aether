#if defined(MOTION) && !defined(WORLD)
#error "Motion needs World for stream intersections"
#endif

// A continuous, world-locked weather field. Coarse weather warps the
// smaller cells, which disappear into their mip averages with distance.
float field(texture3d<float> tex, float3 p, float scale, float footprint) {
    constexpr sampler s(coord::normalized, address::repeat, filter::linear, mip_filter::linear);
    return tex.sample(s, p / scale, level(log2(max(1., 128. * footprint / scale)))).r;
}

float cloud(texture3d<float> tex, float3 p, float footprint) {
    float h = (length(p) - planet - 1350.) / 2200.;
    if (h <= 0. || h >= 1.)
        return 0.;
    float3 q = p - float3(0, planet, 0);
    // Advect broad bands around a fixed low-pressure centre.
    float2 delta = q.xz - float2(-1900000., -950000.);
    float turn = 2.65 * exp(-dot(delta, delta) / 1.65e12);
    float2 bent = float2(cos(turn) * delta.x - sin(turn) * delta.y,
                         sin(turn) * delta.x + cos(turn) * delta.y);
    float3 w = q;
    w.xz += bent - delta;
    w *= float3(1, 1, 1.55);
    float a = field(tex, w, 17800000., footprint);
    w.z += 780000. * (a - .5);
    float b = field(tex, w, 3100000., footprint);
    w.x += 92000. * (b - .5);
    float c = field(tex, w, 375000., footprint);
    float e = field(tex, q, 42000., footprint);
    float f = field(tex, q, 7200., footprint);
    float g = field(tex, q, 1650., footprint);
    float shape = .106 * exp(-length(q.xz) / 21000.) + .38 * a + .30 * b + .19 * c + .24 * e +
                  .16 * f + .11 * g;
    return smoothstep(.66, .785, shape - .16 * h * h) * smoothstep(0., .13, h) *
           (1. - smoothstep(.62, 1., h));
}

float2 shell(float3 o, float3 d, float radius) {
    float b = -dot(o, d);
    float l = length(cross(o, d));
    float det = (radius - l) * (radius + l);
    return det > 0. ? max(float2(0), b + float2(-1, 1) * sqrt(det)) : float2(0);
}

// First visible shell segment, clipped by terrain. Below the base we must
// leave the inner sphere before integrating. Inside, a downward ray stops
// where it enters that sphere. A tangent that misses it runs to the top.
float2 cloudInterval(float3 o, float3 d, float limit) {
    float2 outer = shell(o, d, planet + 3550.);
    float2 inner = shell(o, d, planet + 1350.);
    bool below = length(o) < planet + 1350.;
    float start = below ? inner.y : outer.x;
    float stop = !below && inner.y > 0. ? inner.x : outer.y;
    return float2(start, min(limit, stop));
}

float3 sampleFlight(constant Params& p, texture3d<float> tex, float2 uv) {
    float3 f = p.forward.xyz, x = normalize(float3(f.z, 0, -f.x));
    float3 d = normalize(p.water.w * f + uv.x * x - uv.y * cross(f, x));
    float3 eye = p.eye.xyz - p.water.xyz;
    float3 o = eye + float3(0, planet, 0);
    float focus = p.eye.w;
    float2 rock = shell(o, d, planet);
    float end = rock.x;
    float3 col = float3(.00055, .0011, .0036);
    if (dot(d, sun) >= diskCos)
        col = solar / (2. * M_PI_F * (1. - diskCos));
    float3 n = normalize(o + end * d);
#ifdef WORLD
    // Retain the sphere normal for the 0.5 projected shadow during the handoff.
    float join = smoothstep(41.6, 42.333333, p.source.w);
    if (join > 0. && end > 0.) {
#else
    if (end > 0.) {
#endif
        col = atlas(n, focus, d);
        // Cool the distant palette and hold detail in sunlit water.
        col *= mix(float3(1), float3(.11, .21, .40), smoothstep(6000., 125000., focus));
        if (focus < 16000.) {
            float water = -eye.y / d.y, distance = water;
            float3 local = valley(eye, d, water, distance);
            float blend = max(smoothstep(3600., 16000., focus), smoothstep(6600., 8950., distance));
            end = mix(distance, end, blend);
            col = mix(local, col, blend);
        }
    }
#ifdef WORLD
    if (join < 1.) {
        float localEnd = 0.;
        float3 localColor = riverValley(eye, d, p.source.w, localEnd);
#ifdef MOTION
        if (p.source.w < 18.)
            localColor = opening(eye, d, p.source.w, localColor, localEnd);
#endif
        if (localEnd > 0.)
            col = mix(localColor, col, join);
        end = mix(localEnd, end, join);
    }
#endif
    if (end > 0.) {
        float3 projected =
            normalize(n * planet + sun * (2100. / max(.16, dot(n, sun)))) * (planet + 2100.);
        float shadow = cloud(tex, projected, end / 1008.);
#ifdef WORLD
        float3 up = normalize(o + end * d);
        float3 localProjected =
            normalize(up * planet + sun * (2100. / max(.16, dot(up, sun)))) * (planet + 2100.);
        float soft = cloud(tex, localProjected, max(135., end / 1008.));
        shadow = mix(.58 * soft, shadow, join);
#endif
        col *= 1. - .65 * shadow;
    }
    float2 air = shell(o, d, planet + 90000.);
    if (air.y > air.x) {
        float limit = end > 0. ? end : air.y;
        float2 interval = cloudInterval(o, d, limit);
        float start = interval.x, stop = interval.y;
        float3 light = 0.;
        float visibility = 1.;
        float depth = 0.;
        if (stop > start) {
            float stepM = (stop - start) / 48.;
            float footprint = max(32., start / 1008.);
            float3 ambient = clearSky(float3(0, 1, 0), sun);
            for (int i = 0; i < 48 && visibility > .008; ++i) {
                float s = start + (i + .5) * stepM;
                float3 pos = o + s * d;
                float densityHere = cloud(tex, pos, footprint);
                if (densityHere <= 0.)
                    continue;
                float mu = dot(normalize(pos), sun);
                float shade = 0.;
                for (int j = 1; j <= 5; ++j)
                    shade += cloud(tex, pos + sun * (85. * j * j), footprint + 30. * j) * (.35 * j);
                float alpha = 1. - exp(-densityHere * .009 * stepM);
                float h = saturate((length(pos) - planet - 1350.) / 2200.);
                float3 lit = beam(2200., mu) *
                                 (.006 + .19 * exp(-shade * 2.1 - .86 * densityHere)) *
                                 (.25 + .75 * smoothstep(-.08, .62, mu)) +
                             ambient * (.22 + 1.05 * h) * smoothstep(-.18, .35, mu);
                light += visibility * alpha * lit;
                depth += visibility * alpha * s;
                visibility *= 1. - alpha;
            }
        }
        // Place the integrated cloud at its opacity centroid, accounting
        // separately for air along the unobstructed part of the pixel.
        Air full = integrateAir(o + air.x * d, d, limit - air.x, sun);
        col = visibility * (col * full.transmission + full.light);
        if (visibility < 1.) {
            Air front = integrateAir(o + air.x * d, d, depth / (1. - visibility) - air.x, sun);
            col += front.transmission * light + (1. - visibility) * front.light;
        }
    }
    float3 c = col * float3(.91, 1., 1.14) * p.forward.w * (.87 - .65 * dot(uv, uv));
    c = c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14);
    c = pow(saturate(c), float3(1. / 2.2));
    return c;
}

kernel void picture(device uchar4* out [[buffer(0)]], constant Params& p [[buffer(1)]],
                    texture3d<float> tex [[texture(0)]], uint2 pixel [[thread_position_in_grid]]) {
    float2 uv = (float2(pixel) + .5 - float2(480, 201)) / 960.;
    float spread = smoothstep(50000., 450000., p.eye.w) / 960.;
#ifdef WORLD
    spread = max(spread, (1. - smoothstep(39., 42.333333, p.source.w)) / 960.);
#endif
    float3 c = sampleFlight(p, tex, uv + float2(.125, .375) * spread);
    if (spread > 0.) {
        c += sampleFlight(p, tex, uv + float2(-.125, -.375) * spread);
        c += sampleFlight(p, tex, uv + float2(-.375, .125) * spread);
        c += sampleFlight(p, tex, uv + float2(.375, -.125) * spread);
        c *= .25;
    }
    out[pixel.y * 960 + pixel.x] = uchar4(uchar3(255. * c + .5), 255);
}
