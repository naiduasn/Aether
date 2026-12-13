float3 stars(float2 uv, float scale, float prob) {
    float2 p = uv * scale, g = floor(p);
    float2 seed = hash2(g + 37.);
    float2 off = fract(p) - .16 - .68 * hash2(g);
    float r2 = dot(off, off);
    float k = pow(seed.y, 9.);
    return (seed.x < prob ? 1. : 0.) *
           mix(float3(.46, .67, 1.), float3(1., .8, .52), seed.x / prob) * (.06 + 1.26 * k) *
           (exp(-r2 / (.004 + .011 * k)) + .065 * k * exp(-r2 * 12.));
}
float3 planet(float2 uv, float3 bg, float t) {
    float2 p = rot(uv - float2(-.212, .23), -.32) / .232;
    float r = length(p);
    float z = sqrt(max(0., 1. - r * r));
    float3 n = float3(p, z);
    float3 sun = normalize(float3(1., -.55, -.42));
    float light = dot(n, sun);
    float tilt = .205;
    float ringR = length(float2(p.x, p.y / tilt));

    if (r < 1.13) {
        float limb = exp(-abs(1. - r) * 28.);
        float3 rim = float3(.42, .72, 1.) * pow(sat(light + .32), 2.) + .012;
        bg += rim * (.35 * limb + .10 * exp(-abs(1. - r) * 8.));
        if (r < 1.002) {
            float2 q = float2(atan2(p.x, z) + .005 * t, p.y * 6.);
            q.y += .18 * fb(q * 3.) + .055 * fb(q * 12., 4);
            float bands = fb(q * float2(2., 5.)) + noise(q * float2(5., 42.)) * .13;
            float3 surface =
                mix(float3(.19, .25, .39), float3(1.25, .65, .32), ss(.34, .78, bands));
            surface = mix(surface, float3(.93, .84, .72), ss(.58, .8, fb(q * float2(3., 13.), 4)));
            float3 disk =
                surface * (.017 + .92 * pow(sat(light + .09), .72)) + float3(.002, .007, .021);
            disk += float3(.075, .162, .25) * pow(1. - z, 2.) * (.2 + sat(light + .45));
            disk += rim * (.54 * limb + 1.8 * exp(-abs(1. - r) * 185.));
            bg = mix(bg, disk, ss(1.002, .998, r));
        }
    }
    if (ringR > 1.23 && ringR < 2.65 && (r > 1. || p.y < 0.)) {
        float band = .28 + .6 * noise(float2(ringR * 47., 2.)) + .21 * sin(210. * ringR) +
                     .19 * noise(float2(ringR * 218., 2.));
        band *= ss(1.25, 1.66, ringR) * ss(2.57, 2.18, ringR) *
                (1. - .95 * ss(.04, .021, abs(ringR - 2.12)));
        band += .25 * exp(-260. * abs(ringR - 2.46)) + .19 * exp(-320. * abs(ringR - 1.39));
        float3 ringPos = float3(p, -p.y / tilt);
        float shadow = length(cross(ringPos, sun));
        float f = dot(ringPos, sun) < 0. ? ss(.94, 1.12, shadow) : 1.;
        float3 rc = mix(float3(.042, .071, .114), float3(1., .67, .41), f * ss(-1.85, 2.15, p.x));
        bg = mix(bg, rc, sat(band) * .87);
    }
    return bg;
}
float3 sky(float3 d, float t) {
    float l = day(t);
    float2 uv = d.xy / max(.16, d.z);
    float3 sd = filmSun(t);
    float h = max(d.y, 0.);
    float2 sp = uv - sd.xy / sd.z;
    float sr = length(sp);
    float2 milky = rot(uv, .54) * float2(1.85, 4.2);
    float dust = fb(milky * 2. + 1.);
    float gas = pow(sat(1.3 * dust - .19), 2.) * exp(-abs(milky.y - 1. + dust) * 1.6);
    float3 night = mix(float3(.001, .003, .012), float3(.035, .114, .19), exp(-h * 6.));
    night += gas * mix(float3(.025, .12, .18), float3(.19, .106, .13), dust);
    float3 space = float3(.002, .009, .029) + float3(.014, .058, .11) * exp(-h * 3.7);
    float3 bg = mix(night, space, l);
    bg += (stars(uv, 65., .155) + stars(uv, 162., .085) * .41 + stars(uv, 32., .073) * 1.35) *
          ss(.02, .29, h) * (1. - .56 * l);
    if (l > .06)
        bg = mix(bg, planet(uv, bg, t), ss(.07, .68, l));
    // a shallow layer of high icy cirrus
    float2 cp = float2(uv.x * 2.1 + 1.5, uv.y * 7.5 + 4.3) + float2(t * .004, 0.);
    float wisps = fb(cp + float2(0., dust * .81), 6);
    float haze = exp(-h * 8.3);
    float3 sunset = mix(float3(.207, .083, .084), float3(1.37, .39, .087), exp(-abs(sp.x) * 2.6));
    bg +=
        l * (sunset * haze * (1. - .6 * ss(.04, .3, h)) + float3(.032, .033, .065) * exp(-h * 3.4));
    float clouds = ss(.46, .82, wisps) * ss(.52, .05, h);
    bg = mix(bg, mix(float3(.012, .027, .057), float3(.247, .109, .088) + sunset * .29, l),
             clouds * .69);
    float glow = .019 / (sr + .038) + .31 * exp(-sr * 8.) + .36 * exp(-sr * 26.);
    bg += l * float3(1., .49, .14) * glow;
    bg += l * float3(1., .78, .43) *
          (14. * ss(.026, .024, sr) + 3.6 * exp(-sr * 57.) +
           .09 * exp(-abs(sp.y) * 235. - abs(sp.x) * 4.));
    bg += float3(.09, .32, .55) * exp(-length(uv - float2(-.31, .19)) * 5.) * (1. - l);
    return bg;
}
