float3 track(float t) {
    float x =
        (1. - ss(13., 18., t)) * (7.8 * sin(t * 1.047 - 1.99) + 2. * sin(.44 * t)) * ss(1., 6., t) +
        6. * sin(t * .62) * ss(21., 27., t);
    float y = 1.35 + .38 * sin(t * 1.89) + .58 * ss(1., 5., t) + 2.6 * ss(6., 8.5, t) -
              2.75 * ss(8.7, 11.5, t) + 14.3 * ss(12.5, 19.6, t) + 33. * ss(21., 34., t);
    return float3(x, y, 23. * (t - 20.) + 1.1 * sq(max(9. - t, 0.)));
}
float rollAt(float t) {
    return .115 * sin(1.84 * t) + .036 * sin(t * 3.1) +
           .55 * sin(1.047 * t - 1.99) * ss(1., 6., t) * (1. - ss(13., 18., t)) +
           .24 * sin(t * .62) * ss(21., 26., t);
}
float wave(float2 p, float t, int n) {
    float2 dir = float2(.73, .68);
    float k = 1.88, a = .119, y = 0.;
    for (int i = 0; i < n; i++) {
        float arg = k * dot(dir, p) + t * (1.34 + .79 * i);
        float s = sin(arg);
        y += a * (s + .32 * s * s);
        p += dir * (a * cos(arg) * .54);
        dir = float2(.32 * dir.x - .947 * dir.y, .947 * dir.x + .32 * dir.y);
        a *= .51;
        k *= 1.86;
    }
    return y;
}
float3 towers(float3 o, float3 d, float t, float depthIn, float3 bg, thread float& depth);
float3 gate(float3 o, float3 d, float t, float3 bg, thread float& depth);
float3 sea(float3 o, float3 d, float t, float3 hero, float l, thread float& depth) {
    float u = -o.y / d.y;
    for (int i = 0; i < 4; i++) {
        float2 q = o.xz + u * d.xz;
        u = (wave(q, t, 5) - o.y) / d.y;
    }
    depth = u;
    float3 p = o + u * d;
    float e = .008 + min(u * .00063, .25);
    float y = wave(p.xz, t, 8);
    float3 n = normalize(
        float3(y - wave(p.xz + float2(e, 0), t, 8), e * 1.65, y - wave(p.xz + float2(0, e), t, 8)));
    float3 r = reflect(d, n);
    float fres = .044 + .956 * pow(sat(1. + dot(n, d)), 4.);
    float3 sun = filmSun(t);
    float a = length(r - sun);
    float moon = length(r - normalize(float3(-.38, .24, 1.)));
    float sh = exp(-length((p.xz - hero.xz) * float2(.72, .99)) * 1.45);
    float3 under = mix(float3(.001, .006, .014), float3(.006, .023, .042), l);
    float3 c = mix(under,
                   mix(float3(.023, .075, .136), float3(.25, .127, .098), l) *
                       (.2 + .8 * exp(-max(0., r.y) * 4.)),
                   fres);
    c += l * (.08 + .92 * fres) * float3(1., .5, .171) *
         (.17 / (.015 + sq(a) * 7.) + 7. * exp(-sq(a) * 265.));
    c += (1. - l) * float3(.21, .68, 1.) * (fres + .16) *
         (.012 / (.012 + sq(moon) * 3.) + .93 * exp(-sq(moon) * 292.));
    float2 pos = p.xz * .93 + float2(0, t * .29);
    float foam = fb(pos * 1.9, 3) + y * .68;
    float points = pow(sat(noise(pos * 9.)), 14.);
    c += ice() * (.035 * ss(.39, .79, foam) + (.29 + 2. * points) * ss(.69, .96, foam)) *
         (1. - .88 * l) * ss(84., 18., u);
    float gateLight = ss(14., 19., t) * ss(23., 20., t);
    c += gateLight * gold() * (.1 + fres) * exp(-abs(r.x) * 5.) * (.5 + 2. * ss(.51, .83, foam));
    if (o.z < 15. && r.z > .09 && r.y > .01 && u < 185.) {
        float mirrorDist = 1.e5;
        float3 reflected = towers(p, r, t, mirrorDist, float3(0), mirrorDist);
        reflected = gate(p, r, t, reflected, mirrorDist);
        if (mirrorDist < 270.)
            c = mix(c, reflected * (.24 + .38 * fres),
                    (.46 + .37 * fres) * ss(185., 98., u) * ss(270., 160., mirrorDist));
    }
    c *= 1. - sh * .89;
    float mist = 1. - exp(-.0037 * u);
    return mix(c, mix(float3(.023, .077, .126), float3(.44, .185, .087), l), mist);
}
float3 peaks(float3 o, float3 d, float t, float l, float3 bg, thread float& depth) {
    for (int i = 0; i < 5; i++) {
        float z = float(i) * 135. + 235. + max(0., o.z - 200.) * .0;
        if (z < o.z + 4.)
            continue;
        float u = (z - o.z) / d.z;
        if (u > depth || u < 0.)
            continue;
        float3 p = o + u * d;
        float2 q = float2(p.x * .012, 2.75 * i + 3.);
        float H = 1. + (6. + 67. * ss(41., 245., abs(p.x - .115 * z))) * (.24 + ridge(q, 8) * 1.52);
        H *= 1. + .085 * i;
        if (p.y < H) {
            float2 rock = float2(q.x, p.y * .009);
            float vein = ridge(rock * 5. + i, 6);
            float snow = ss(.56, .9, p.y / H + vein * .41 - .26);
            float side = ss(.26, .63, vein);
            float3 m = mix(float3(.006, .012, .033), float3(.038, .029, .057), l) * (.38 + side);
            m +=
                snow * side * (.6 + l) * mix(float3(.024, .063, .084), float3(.198, .088, .046), l);
            float mist = 1. - exp(-u * .00194 - pow(max(0., 1. - p.y / H), 3.) * .71);
            float3 haze =
                mix(float3(.029, .098, .168),
                    float3(.215, .083, .066) + gold() * .165 * exp(-abs(d.x - .24) * 4.), l);
            depth = u;
            return mix(m, haze, mist);
        }
    }
    return bg;
}
float3 towers(float3 o, float3 d, float t, float depthIn, float3 bg, thread float& depth) {
    if (o.z > 28.)
        return bg;
    float3 col = bg;
    float l = day(t);
    for (int i = 0; i < 22; i++) {
        float idx = float(i / 2);
        float side = i % 2 == 0 ? 1. : -1.;
        float z = -355. + idx * 36. + side * 8.;
        float2 rand = hash2(float2(i, 27.));
        float w = 3. + rand.x * 5.;
        float x = side * (21. + rand.y * 22. + w);
        float height = 16. + rand.y * 68.;
        if (i == 4 || i == 9 || i == 12) {
            float tm = i == 4 ? 8. : i == 9 ? 11. : 14.;
            float3 path = track(tm);
            w = 4.1;
            x = path.x + side * (w + 6.9);
            z = path.z - 6.;
            height = 42. + rand.y * 28.;
        }
        if (i >= 18) {
            z = i < 20 ? -32. : 2.;
            x = side * (i < 20 ? 31. : 27.);
            height = i < 20 ? 42. : 66.;
            w = 4.3;
        }
        if (z < o.z - 15. || z > o.z + depth + 14.)
            continue;
        float3 box = float3(w, height * .5, w * .76);
        float3 origin = o - float3(x, height * .5, z);
        float2 v = rot(origin.xz, .18 * side);
        origin.xz = v;
        float3 ray = d;
        ray.xz = rot(d.xz, .18 * side);
        float3 near = (-sign(ray) * box - origin) / ray;
        float3 far = (sign(ray) * box - origin) / ray;
        float u = max(max(near.x, near.y), near.z);
        if (u < .01 || u > depth || u > min(min(far.x, far.y), far.z))
            continue;
        float3 pos = origin + u * ray;
        bool outer = near.x > near.z;
        float2 uv = float2(outer ? pos.z : pos.x, pos.y + height * .5);
        float edge = (outer ? box.z : box.x) - abs(uv.x);
        float co = (outer ? box.z : box.x);
        float rim = min(edge, height - uv.y);
        float h = uv.y / height;
        float gr = fb(uv * float2(2., .34), 5);
        float bands = abs(fract(uv.y / 6.) - .5);
        float slot = abs(fract(uv.x * .92 + .5) - .5);
        float line = ss(.04, .008, slot) + ss(.016, .003, bands);
        float3 stone = float3(.016, .032, .055) * (.24 + .89 * gr) * (outer ? 1.38 : .56);
        stone *= 1. - .52 * sat(line);
        stone += float3(.046, .102, .14) * ss(.24, .03, rim) * (.55 + gr);
        stone += float3(.022, .075, .099) * ss(.25, 0., abs(edge - .52));
        float lighting = ss(82., 32., abs(z - o.z));
        float strip = ss(.085, .017, abs(edge - .41)) * ss(.11, .14, h) * ss(.985, .964, h);
        float symbol = length(float2(uv.x, uv.y - height * .81));
        strip += ss(.092, .009, abs(symbol - co * .49)) +
                 ss(.065, .02, abs(uv.x)) * ss(.813, .8, h) * ss(.3, .64, h);
        float windows = ss(.23, .12, slot) * ss(.18, .11, abs(fract(uv.y * 1.45) - .5)) *
                        step(.81, hash(floor(uv * float2(.92, 1.45)) + i));
        float3 light = mix(ice(), gold(), ss(9., 17., t));
        stone += light * (strip * (.34 + lighting * 1.45) + .27 * windows +
                          .034 * exp(-abs(edge - .41) * 3.));
        stone += ice() * .12 * exp(-uv.y * .41) * (.23 + gr);
        float3 fog = mix(float3(.022, .079, .14), float3(.55, .213, .088), l);
        col = mix(stone, fog, 1. - exp(-u * .0085));
        depth = u;
    }
    return col;
}
float3 gate(float3 o, float3 d, float t, float3 bg, thread float& depth) {
    if (o.z > 24. || d.z < .02)
        return bg;
    float3 col = bg;
    float power = ss(13., 19.35, t);
    float3 hue = mix(ice(), float3(1., .47, .106), ss(16., 19.4, t));
    for (int j = 6; j >= 0; j--) {
        float index = float(j);
        float z = (index - 3.) * 6.7;
        float3 ro = o - float3(0, 16., z);
        float r0 = 10.3 + abs(index - 3.) * .92;
        float r1 = r0 + (j == 3 ? 7. : j % 2 == 0 ? 1.38 : 2.33);
        float thick = (j == 3 ? 2.85 : .68);
        float u = (-thick - ro.z) / d.z;
        if (u > depth || ro.z > thick)
            continue;
        float2 p = ro.xy + d.xy * u;
        float r = length(p);
        bool inside = false;
        if (r < r0 || u < 0.) {
            float a = dot(d.xy, d.xy), b = dot(ro.xy, d.xy);
            float disc = b * b - a * (dot(ro.xy, ro.xy) - r0 * r0);
            if (disc < 0.)
                continue;
            float v = (-b + sqrt(disc)) / max(.000001, a);
            if (v < 0. || v > depth || ro.z + v * d.z > thick)
                continue;
            u = v;
            p = ro.xy + d.xy * u;
            r = r0;
            inside = true;
        }
        if (r > r1)
            continue;
        float theta =
            atan2(p.y, p.x) / TAU + .5 + (j % 2 == 0 ? 1. : -1.) * t * (.008 + .003 * index);
        float angle = abs(fract(theta * 24.) - .5);
        float small = abs(fract(theta * 144.) - .5);
        float rad = inside ? (ro.z + u * d.z + thick) : (r - r0);
        float edge = inside ? min(rad, 2. * thick - rad) : min(rad, r1 - r);
        float plate = .35 + .52 * hash(float2(floor(theta * 48.), floor(rad * 2.)));
        float3 metal = float3(.023, .046, .078) * plate;
        metal += hue * .124 * exp(-edge * 4.);
        metal *= .34 + .66 * ss(.014, .031, angle);
        float line = ss(.13, .026, abs(rad - .18)) + .61 * ss(.074, .017, abs(edge - .45));
        line += .68 * ss(.13, .046, small) * ss(.71, .56, edge) * ss(.15, .29, edge);
        line += ss(.026, .01, angle) * .56;
        if (inside)
            line += ss(.35, .17, abs(rad - thick)) * (.34 + pow(sin(12. * theta * TAU), 4.));
        float pulses = ss(.75, 1., sin(theta * TAU * 6. - 3. * t + index));
        float3 lit = metal + hue * ((.41 + power * 3.8) * line * (.72 + .52 * pulses) +
                                    power * .125 * exp(-edge * 2.));
        float fog = exp(-u * .0074);
        col = mix(float3(.016, .063, .109), lit, fog);
        depth = u;
    }
    float tunnel = ss(-112., -18., o.z) * ss(28., 18., o.z);
    float2 lens = (o.xy - float2(0, 16.)) + d.xy / d.z * max(9., -o.z);
    float radial = length(lens);
    float caustic = pow(.5 + .5 * sin(atan2(lens.y, lens.x) * 56. + t), 8.);
    col += hue * tunnel * (.019 + .114 * caustic) * ss(1., 11., radial);
    return col;
}
float3 world(float3 cam, float3 d, float t, float3 hero, thread float& dist) {
    float depth = 1.e5, l = day(t);
    float3 col = d.y < -.0001 ? sea(cam, d, t, hero, l, depth) : sky(d, t);
    if (d.y < -.000099 && d.y > -.088)
        col = mix(col, sky(float3(d.x, max(.0, d.y), d.z), t), ss(-.088, .0, d.y));
    if (d.z > .05)
        col = peaks(cam, d, t, l, col, depth);
    col = towers(cam, d, t, depth, col, depth);
    col = gate(cam, d, t, col, depth);
    col = vapor(cam, d, col, t, depth);
    dist = depth;
    return col;
}

// Seed each mote in a fixed world-space cell. Individual shutter samples
// keep the streak length tied to camera speed and distance.
float3 embers(float3 o, float3 d, float t, float depth) {
    float3 light = 0.;
    float intensity = ss(0., 3., t) * ss(21.7, 20.32, t);
    float gate = ss(14., 19.5, t);
    for (int i = 1; i <= 11; i++) {
        float k = floor(o.z / 3.2) + float(i);
        float dst = (k * 3.2 - o.z) / max(.18, d.z);
        if (dst > depth || dst < .12)
            continue;
        float2 p = (o.xy + dst * d.xy) / 2. + float2(.19 * sin(.71 * t + k), -.15 * t);
        float2 cell = floor(p);
        float2 seed = hash2(cell + k * 3.);
        if (seed.y > .19 + .24 * gate)
            continue;
        float2 point = fract(p) - .12 - .76 * hash2(cell + k * 7.8);
        float a = length(point) * 2.;
        float rad = .008 + .016 * seed.x + .0013 * dst + .034 * ss(4., .18, dst);
        float mask = exp(-sq(a / rad) * 2.) + .112 * exp(-sq(a / (3.3 * rad)));
        float3 hue = mix(ice(), gold(), ss(.38, .77, seed.x + gate * .63));
        light += hue * mask * ss(32., 4., dst) * ss(.2, 3.4, dst) * (.42 + 2.35 * gate);
    }
    return light * intensity;
}
