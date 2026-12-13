#include <metal_stdlib>
using namespace metal;
struct Params {
    float4 eye, forward, water, source;
};
constant float R = 6371000.;
#ifndef ATMOSPHERE
constant float3 sun = float3(-.68, .64, .36);
#endif
constant float3 mist = float3(.99, .79, .58);
constant float faraway = 1e10;

float hash(float2 p) {
    float3 v = fract(p.xyx * float3(.1031, .103, .0973));
    v += dot(v, v.yzx + 33.33);
    return fract((v.x + v.y) * v.z);
}
float noise(float2 p) {
    float2 i = floor(p), u = fract(p);
    u = u * u * (3. - 2. * u);
    return mix(mix(hash(i), hash(i + float2(1, 0)), u.x),
               mix(hash(i + float2(0, 1)), hash(i + 1.), u.x), u.y);
}
float relief(float2 p) {
    return .54 * noise(p) + .26 * noise(p * 2.13) + .14 * noise(p * 4.3) + .06 * noise(p * 8.8);
}
float3 clay(float3 paint, float3 n) {
    float l = dot(n, sun);
    return paint * (.59 + .46 * max(l, 0.)) + float3(.03, .052, .087) * (1. - l) +
           float3(.18, .105, .035) * smoothstep(.5, 1., l);
}
float sphere(float3 centre, float3 d, float r) {
    float z = dot(centre, d);
    float3 q = centre - d * z;
    float h = r * r - dot(q, q);
    return h > 0 && z > 0 ? z - sqrt(h) : faraway;
}
float channel(float2 p) { return abs(p.x - 2.6 * sin(p.y * .12) - .025 * p.y * sin(p.y * .006)); }
float ground(float2 p) {
    float x = max(0., channel(p) - 1.75 - .028 * abs(p.y));
    float hills = relief(p * .0028 + 12.);
    float ridge = smoothstep(5., 440., x);
    return x * (.15 + .42 * hills) / (1. + x * .00095) +
           ridge * (460. * hills + 120. * noise(p * .013)) - .045;
}
float3 valley(float3 eye, float3 d, float water, thread float& distance) {
    float s = water < .48 && abs(eye.x) < .5 ? faraway : .02, previous = 0.;
    // A height-field preview. Stay above the water plane.
    for (int i = 0; i < 86 && s <= min(9000., water); ++i) {
        float3 p = eye + s * d;
        float gap = p.y - ground(p.xz);
        if (gap < .0001) {
            for (int j = 0; j < 7; ++j) {
                float m = (previous + s) * .5;
                float3 q = eye + m * d;
                if (q.y < ground(q.xz))
                    s = m;
                else
                    previous = m;
            }
            p = eye + s * d;
            float e = max(.008, s * .001);
            float2 a = float2(e, 0);
            float3 n = normalize(float3(ground(p.xz - a) - ground(p.xz + a), 2. * e,
                                        ground(p.xz - a.yx) - ground(p.xz + a.yx)));
            float heath = relief(p.xz * .014);
            float3 grass = mix(float3(.065, .235, .22), float3(.63, .76, .32), heath);
            float3 rock = mix(float3(.26, .28, .35), float3(.96, .86, .69),
                              smoothstep(350., 520., p.y + heath * 110.));
            distance = s;
#ifdef ATMOSPHERE
            return illuminate(mix(grass, rock, smoothstep(100., 360., p.y)), n, float3(0, 1, 0));
#else
            return mix(clay(mix(grass, rock, smoothstep(100., 360., p.y)), n), mist,
                       1. - exp(-s * .00046));
#endif
        }
        previous = s;
        s += max(.009 + s * .012, min(max(.24, p.y * .46), gap * .53));
        if (s >= water && water < 9000. && ground((eye + d * water).xz) > 0.)
            s = water - .00001;
    }
    if (water > 9000.)
        return mist;
    float2 p = eye.xz + d.xz * water;
    float foam = noise(p * float2(5, 35) + .3 * noise(p * 32.));
    float bank = channel(p) / (1.75 + .028 * abs(p.y));
    float3 c = mix(float3(.035, .32, .385), float3(.23, .73, .69),
                   .5 * bank + .48 * mix(noise(p * 1.4), .5, smoothstep(80., 460., water)));
    c += .26 * smoothstep(.76, .98, foam) * (1. - smoothstep(9., 42., water));
    c *= 1. - .24 * smoothstep(.45, 1., bank);
#ifdef ATMOSPHERE
    return illuminate(c, float3(0, 1, 0), float3(0, 1, 0));
#else
    return mix(c, mist, .52 * pow(1. - abs(d.y), 4.) + .51 * smoothstep(40., 3200., water));
#endif
}

float3 atlas(float3 n, float h, float3 d) {
    float2 p = n.xz * 4. + float2(.3, .18);
    float2 curl = float2(noise(p + 2.), noise(p + 9.)) - .5;
    p += .42 * curl;
    float f = relief(p * 1.8 + 4.) + .075 * relief(p * 29.);
    float3 sea = mix(float3(.024, .14, .31), float3(.086, .57, .64), smoothstep(.25, .54, f));
    float3 land = mix(float3(.13, .45, .31), float3(.87, .7, .38), smoothstep(.5, .78, f));
    float3 col = mix(sea, land, smoothstep(.53, .54, f));
#ifndef ATMOSPHERE
    float clouds = relief(p * float2(4., 7.) + 1.4 * curl);
    col = mix(col, float3(.98, .958, .86), smoothstep(.52, .73, clouds));
#endif
    // Progressively resolve the larger weather systems into the painted globe.
    float2 q = n.xz * 260.;
    float bands = relief(q + float2(0, noise(q * .46)));
    float3 shelf = mix(float3(.09, .34, .41), float3(.47, .65, .4), smoothstep(.35, .59, bands));
#ifndef ATMOSPHERE
    float wisps = relief(q * float2(1.7, 5.) + bands * 2.);
    shelf = mix(shelf, float3(.96, .905, .78), smoothstep(.52, .72, wisps));
#endif
    col = mix(shelf, col, smoothstep(60000., 490000., h));
#ifdef ATMOSPHERE
    return illuminate(col, n, n);
#else
    float edge = 1. - max(0., dot(n, -d));
    return clay(col, n) + float3(.24, .46, .56) * pow(edge, 2.6);
#endif
}

#ifndef ATMOSPHERE
kernel void picture(device uchar4* out [[buffer(0)]], constant Params& p [[buffer(1)]],
                    device const float4* objects [[buffer(2)]],
                    device const uint* offsets [[buffer(3)]],
                    device const uint* items [[buffer(4)]],
                    uint2 pixel [[thread_position_in_grid]]) {
    float2 uv = (float2(pixel) + .5 - float2(480, 201)) / 960.;
    float3 f = p.forward.xyz, x = normalize(float3(f.z, 0, -f.x));
    float3 d = normalize(p.water.w * f + uv.x * x - uv.y * cross(f, x));
    float3 eye = p.eye.xyz - p.water.xyz;
    float t = p.source.w, focus = p.eye.w;
    float space = smoothstep(7500., 280000., focus);
    float3 sky = mix(mist, float3(.22, .55, .69), smoothstep(-.04, .32, d.y));
    float3 stars = float3(.022, .044, .108) + .09 * noise(d.xz * 4.) +
                   .55 * smoothstep(.998, 1., noise(d.xz * 900.));
    float3 col = mix(sky, stars, space);
    float distance = faraway;
    float3 centre = -eye - float3(0, R, 0);
    float limb = length(cross(centre, d)) / R;
    if (space > 0.)
        col += space * float3(.15, .41, .56) * exp(-35. * abs(limb - 1.));
    float water = d.y < 0 ? -eye.y / d.y : faraway;
    if (focus < 16000.) {
        distance = water;
        float3 valleyColor = valley(eye, d, water, distance);
        if (distance < faraway)
            col = mix(valleyColor, sky, smoothstep(2600., 9200., distance));
    }
    if (focus > 3600. && limb < 1. && dot(centre, d) > 0.) {
        float s = dot(centre, d) - R * sqrt(1. - limb * limb);
        float3 n = normalize(s * d - centre);
        col = mix(col, atlas(n, focus, d), smoothstep(3600., 16000., focus));
        if (focus >= 16000.)
            distance = s;
    }
    uint tile = pixel.y / 16 * 60 + pixel.x / 16;
    float nearest = distance, kind = 0., occlusion = 0.;
    float3 normal = 0.;
    for (uint j = offsets[tile]; j < offsets[tile + 1]; ++j) {
        uint k = 2 * items[j];
        float4 o = objects[k];
        float3 c = o.xyz - p.eye.xyz;
        float id = objects[k + 1].w;
        float3 scale = id >= 3.   ? float3(1, 1.36, 1)
                       : id >= 2. ? float3(2.9, 1, 2.9)
                                  : float3(1, 1.28, 1);
        if (id < 3. && distance < 400.) {
            float3 diff = (d * distance - c) / o.w;
            float reach = id < 2. ? 1.5 : .63;
            float shadow = 1. - smoothstep(.26 * reach, reach, length(diff.xz));
            occlusion = max(occlusion, shadow * (1. - smoothstep(.9, 1.28, abs(diff.y))));
        }
        float3 ray = d * scale;
        float s = sphere(c * scale, normalize(ray), o.w) / length(ray);
        if (s > 0 && s < nearest) {
            nearest = s;
            normal = normalize((d * s - c) * scale * scale);
            kind = id;
        }
    }
    col *= 1. - .46 * occlusion;
    if (kind > 0) {
        float3 paint = kind >= 3. ? float3(.99, .964, .89)
                       : kind >= 2.
                           ? mix(float3(.044, .235, .21), float3(.245, .485, .236), fract(kind))
                           : mix(float3(.22, .21, .24), float3(.73, .47, .32), fract(kind));
        float3 shaded = clay(paint, normal);
        float fade = kind >= 3.
                         ? smoothstep(12000., 48000., focus)
                         : smoothstep(kind >= 2. ? 260. : 28., kind >= 2. ? 620. : 65., nearest);
        if (kind < 3.) {
            shaded += .16 * smoothstep(.06, .8, normal.y);
            shaded = mix(shaded, mist, .45 * smoothstep(5., 95., nearest));
            shaded *= .79 + .21 * smoothstep(-.35, .5, normal.y);
        } else
            shaded = mix(shaded, float3(.43, .56, .76), .42 * smoothstep(.05, .72, -normal.y));
        col = mix(shaded, col, fade);
    }
    if (focus < 20.) {
        float s = (.055 - eye.y) / d.y;
        float2 q = eye.xz + d.xz * s;
        float width = .009 * sin(3.14159 * saturate(-q.x / .047));
        // Petiole trailing back to the left bank.
        float stem = abs(q.y - .12 * min(0., q.x + .042));
        if (s > 0 && s < nearest && q.x < -.042 && q.x > -2.3 && stem < .00085)
            col = mix(float3(.34, .49, .123) * (1. - .32 * stem / .00085), col,
                      smoothstep(.75, 3., focus));
        if (s > 0 && s < nearest && abs(q.y) < width) {
            float vein = abs(fract((q.x - .71 * abs(q.y)) * 420.) - .5);
            float3 base = mix(float3(.145, .36, .078), float3(.69, .84, .22), abs(q.y) / width);
            base += .085 * (1. - smoothstep(0., .09, vein)) +
                    .17 * (1. - smoothstep(.00004, .00021, abs(q.y)));
            col = mix(base * (1. - .55 * (1. - smoothstep(8., 9., t)) *
                                       exp(-length((q - float2(p.source.x - p.water.x + .0004, 0)) /
                                                   .0016))),
                      col, smoothstep(.75, 3., focus));
            nearest = s;
        }
        float3 c = p.source.xyz - p.eye.xyz;
        float drop = sphere(c, d, .00135 * (1. - smoothstep(10.94, 11.12, t)));
        if (drop < nearest && t < 11.12) {
            float3 n = normalize(d * drop - c);
            float rim = pow(1. - max(0., dot(n, -d)), 2.);
            col = clay(float3(.065, .47, .59), n) + rim * float3(.44, .71, .67) +
                  .75 * pow(max(0., dot(n, normalize(sun - d))), 74.);
        }
        if (t > 11. && t < 19. && water < nearest + .001) {
            float r = length(eye.xz + d.xz * water - float2(.002, 0));
            col += .38 * smoothstep(11., 11.14, t) * exp(-(t - 11.) * .85) *
                   pow(.5 + .5 * cos(370. * (r - .086 * (t - 11.))), 6.) *
                   (1. - smoothstep(.0, .07, abs(r - .086 * (t - 11.)))) *
                   (1. - smoothstep(.0, .012, r - .086 * (t - 11.)));
        }
    }
    col *= p.forward.w * (1.015 - .43 * dot(uv, uv));
    out[pixel.y * 960 + pixel.x] = uchar4(uchar3(saturate(col) * 255.), 255);
}
#endif
