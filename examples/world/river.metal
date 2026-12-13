// World-space channels and mineral beds. Keep the original Cinema centreline.
float edge(float2 p) {
    float w = 1.75 + .028 * abs(p.y);
    float z = p.y;
    float bend = 2.6 * sin(z * .12) + .025 * z * sin(z * .006);
    bend += w * .63 * sin(.031 * z + noise(p * .011)) * smoothstep(38., 200., abs(z));
    return abs(p.x - bend) - w * (.87 + .62 * (noise(p * .033) - .5));
}

// Clusters of tapered crowns on the upper banks.
float grove(float2 p, float width) {
    float detail = 1. - smoothstep(.012, .14, width);
    float2 a = p * .51 + .085 * detail * float2(noise(p * 3.), noise(p * 4. + 4.));
    float2 i = floor(a);
    float2 d = fract(a) - .3 - .4 * float2(hash(i), hash(i + 2.));
    float crown = max(0., 1. - length(d) * 2.34);
    crown *= 1. + detail * (.36 * (noise(p * 5.) - .5) + .13 * (noise(p * 14.) - .5));
    return (1. + 2.7 * hash(i + 8.)) * crown * (1. - smoothstep(.18, 1.25, width));
}

struct Valley {
    float operator()(float2 p, float width) const {
        float bank = edge(p);
        float x = max(0., bank);
        float hills = relief(p * .0028 + 12.);
        float h = x * (.12 + .38 * hills) / (1. + x * .00095) +
                  smoothstep(18., 560., x) * (430. * hills + 110. * noise(p * .013));
        float rough = mix(noise(p * .18) + .5 * noise(p * .49), .75, smoothstep(.4, 2., width));
        h += smoothstep(0., 6., x) * (rough - .6) * 4. * (1. - smoothstep(.45, 4., width));
        h += grove(p, width) * smoothstep(.6, 3.5, x) * smoothstep(.39, .94, rough) *
             (1. - smoothstep(100., 230., h));
        if (width >= .36)
            return h + min(0., bank * .22) - .08;
        float b = noise(p * 2.6 + 7. + .42 * noise(p * 5.));
        float stones = .38 * smoothstep(.37, .9, b) + .06 * noise(p * 6.);
        return h + min(0., bank * .22) - .08 +
               stones * (1. - smoothstep(.1, 1.6, x)) * (1. - smoothstep(.06, .36, width));
    }
    float stepSize(float gap, float3 p, float t) const {
        return max(.013 + .005 * t, min(.52 * gap, .22 + .45 * p.y));
    }
};

float3 land(float3 p, float width) {
    Valley v;
    float3 n = heightNormal(v, p.xz, max(.008, width));
    float shade = 1.;
    float r = max(.075, width * 2.);
    for (int i = 0; i < 12; ++i, r *= 1.83) {
        float3 q = p + r * sun;
        shade = min(shade, smoothstep(-.11, .08, (q.y - v(q.xz, max(width, .025 * r))) / r));
    }
    float meadow = relief(p.xz * .035 + 18.);
    float grain = mix(relief(p.xz * .63), .5, smoothstep(.19, 1.6, width));
    float moss = smoothstep(.18, .85, meadow + .43 * (grain - .5));
    float3 grass = mix(float3(.028, .095, .064), float3(.36, .46, .15), moss);
    float3 shale = mix(float3(.09, .08, .075), float3(.58, .46, .33), grain);
    float cover = smoothstep(.18, .94, p.y + .4 * grain) * smoothstep(.46, .91, n.y) *
                  (1. - smoothstep(190., 390., p.y + 135. * meadow));
    float3 paint = mix(shale, grass, cover);
    float trees = smoothstep(.7, 2., edge(p.xz)) * (1. - smoothstep(44., 145., p.y));
    float3 pine = mix(float3(.021, .077, .044), float3(.18, .29, .094), smoothstep(.28, .8, grain));
    paint = mix(paint, pine, trees);
    float2 grainUV = p.xz + p.y * float2(.54, .91);
    float bark = mix(relief(grainUV * 9.), .5, smoothstep(.012, .095, width));
    paint *= .23 + 1.48 * bark + .15 * mix(noise(grainUV * 1.4), .5, smoothstep(.1, .6, width));
    paint =
        mix(paint, float3(.89, .88, .85), smoothstep(415., 515., p.y + 120. * grain + 80. * n.y));
    paint *= (.44 + .56 * smoothstep(0., .13, p.y)) * (.66 + .68 * grain);
    float3 sky = clearSky(normalize(float3(0, .45, 1)), sun);
    return paint *
           (sky * (.56 + .46 * n.y) + beam(p.y, sun.y) * shade * saturate(dot(n, sun)) / M_PI_F);
}

// Rounded river gravel. Nearest jittered cell supplies the stone's colour and relief.
float3 gravel(float2 p, float width) {
    float2 cell = floor(p), delta = 0.;
    float best = 3., id = 0.;
    for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x) {
            float2 i = cell + float2(x, y);
            float a = hash(i);
            float2 d = p - i - .15 - .7 * float2(a, hash(i + 47.));
            float k = dot(d, d) / (.52 + .65 * hash(i + 32.));
            if (k < best) {
                best = k;
                id = a;
                delta = d;
            }
        }
    float3 stone = mix(float3(.09, .115, .12), float3(.88, .60, .33), id);
    float3 n = normalize(float3(delta.x, .32, delta.y));
    stone *= (.26 + .92 * saturate(dot(n, sun))) * (1. - .82 * smoothstep(.09, .26, best));
    return mix(stone, float3(.20, .165, .11), smoothstep(.12, .85, width));
}

float bed(float2 p) {
    return .07 + (.38 + .001 * abs(p.y)) * smoothstep(0., 1.7, -edge(p)) *
                     (.22 + .98 * noise(p * .63 + 2.));
}

float waterLight(float2 q, float width) {
    Valley v;
    float shade = 1.;
    float r = max(.055, width);
    for (int j = 0; j < 14; ++j, r *= 1.7) {
        float h = v(q + sun.xz * r, max(width, .04 * r));
        shade = min(shade, smoothstep(-.15, .15, sun.y - h / r));
    }
    return .47 + .53 * shade;
}

float3 stream(float3 p, float3 ray, float time, float width) {
    float2 q = p.xz;
    float light = waterLight(q, width);
    float3 deep = float3(.046, .33, .35) * (.59 + .66 * relief(q * .07)) * light;
    if (width >= .16)
        return deep + .25 * clearSky(normalize(float3(ray.x, -ray.y, ray.z)), sun);
    float2 flow = q + float2(0, .23 * time);
    float2 slope = 0.;
    float frequency = 2.;
    for (int i = 0; i < 4; ++i) {
        float2 a = flow * float2(.63, 1.) * frequency + noise(q * 1.7) + i * .13 * time;
        slope +=
            float2(noise(a), noise(a + 17.)) * .18 * (1. - smoothstep(.16, .8, width * frequency)) -
            .09 * (1. - smoothstep(.16, .8, width * frequency));
        frequency *= 2.28;
    }
    float3 n = normalize(float3(slope.x, 1., slope.y));
    float3 reflected = reflect(ray, n);
    float3 sky = clearSky(normalize(float3(reflected.x, max(.025, reflected.y), reflected.z)), sun);
    float3 mirror = sky;
    if (width < .12) {
        float hit = traceHeight(Valley{}, p + float3(0, .003, 0), reflected, 120., .006, 72);
        if (hit < 120.)
            mirror = mix(land(p + reflected * hit, .012 * hit), sky,
                         max(smoothstep(55., 120., hit), smoothstep(.035, .12, width)));
    }
    float fresnel = .0204 + .9796 * pow(1. - saturate(dot(-ray, n)), 5.);
    float3 through = refract(ray, n, 1. / 1.333);
#ifdef STRAIGHT
    through = ray;
#endif
    float path = bed(q) / max(.04, -through.y);
    for (int i = 0; i < 3; ++i)
        path = bed(q + through.xz * path) / max(.04, -through.y);
    float2 floorPos = q + through.xz * path;
    float3 trans = exp(-float3(4.8, 1.65, 1.05) * path);
#ifdef CLEAR
    trans = 1.;
#endif
    float3 bottom = gravel(floorPos * 20., width * 20.) * beam(0., sun.y) / M_PI_F;
    bottom *= .18 + .68 * noise(floorPos * 2.) + .23 * noise(floorPos * 13.);
    float3 body = mix(float3(.008, .153, .175), bottom, trans) * light;
    float3 current = mix(body, mirror, fresnel);
    // Streaks of aerated water at the downstream lip of a boulder.
    float wake = Valley{}(q + float2(0, .12), width);
    float foam = noise(flow * float2(41., 15.) + 1.5 * noise(flow * 27.));
    current += light * smoothstep(-.06, .05, wake) * smoothstep(.52, .89, foam) *
               (1. - smoothstep(.006, .026, width));
    deep += sky * .25;
    return mix(current, deep, smoothstep(.016, .16, width));
}

float3 riverValley(float3 eye, float3 d, float time, thread float& distance) {
    float water = d.y < 0. ? -eye.y / d.y : faraway;
    float limit = min(9000., water);
    distance = traceHeight(Valley{}, eye, d, limit, 1. / 1008., 400);
    float3 p = eye + d * distance;
    if (distance < limit)
        return mix(land(p, distance / 1008.), float3(.28, .38, .53),
                   .28 * (1. - exp(-distance * .00072)));
    if (water <= 9000.)
        return mix(stream(p, d, time, distance / 1008.), float3(.28, .38, .53),
                   .28 * (1. - exp(-distance * .00072)));
    distance = 0.;
    return float3(0.);
}
