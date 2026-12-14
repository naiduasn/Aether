// Local millimetres. Solve |radial|² = A(z) on each linear station interval.
float surface(constant Bead& b, float3 o, float3 d, thread float3& normal) {
    float3 axis = float3(b.dx, b.dy, 0);
    o -= float3(b.x, b.y, 0);
    float z = dot(o, axis), v = dot(d, axis), step = b.h / sections;
    float3 r = o - z * axis, w = d - v * axis;
    float A = dot(w, w), B = dot(r, w), C = dot(r, r);
    float best = faraway;
    if (abs(v) > 1e-7 && -z / v > .0001 && length_squared(r - w * (z / v)) < b.a[0]) {
        best = -z / v;
        normal = -axis;
    }
    for (int i = 0; i < sections; i++) {
        float slope = (b.a[i + 1] - b.a[i]) / step;
        float h = B - .5 * slope * v, k = C - b.a[i] - slope * (z - i * step);
        float delta = h * h - A * k;
        if (delta < 0.)
            continue;
        float root = sqrt(delta);
        float q = -h - copysign(root, h);
        float2 roots = float2(q / max(A, 1e-12), k / q);
        for (int j = 0; j < 2; j++) {
            float t = roots[j], u = (z + t * v) / step - i;
            if (t > .0001 && t < best && u >= 0. && u <= 1.) {
                best = t;
                float left = i == 0 ? slope : (b.a[i + 1] - b.a[i - 1]) / (2. * step);
                float right = i == sections - 1 ? slope : (b.a[i + 2] - b.a[i]) / (2. * step);
                normal = normalize(r + w * t - .5 * mix(left, right, u) * axis);
            }
        }
    }
    return best;
}

float leafHit(float3 eye, float3 d) {
    if (abs(d.y) < 1e-6)
        return faraway;
    float t = (leafY - eye.y) / d.y;
    float2 p = eye.xz + t * d.xz;
    float width = 9. * sin(M_PI_F * saturate(-p.x / 47.));
    width *= .98 + .04 * noise(p * 2.) + .012 * noise(p * 13.);
    // Maintain support all the way from the blade into the rounded tip.
    if (p.x > -.36 && p.x < .18) {
        float end = max(p.x, 0.);
        width = max(width, sqrt(max(0., .18 * .18 - end * end)));
    }
    // A tapering petiole arcs back toward the shaded bank.
    float reach = max(0., -p.x - 42.);
    float stem = abs(p.y + .18 * reach + 17. * (1. - cos(.017 * reach)));
    return t > .00005 && (abs(p.y) < width || (p.x < -42. && p.x > -2300. &&
                                               stem < .43 + .45 * smoothstep(0., 175., reach)))
               ? t
               : faraway;
}

float3 blade(float2 p, float3 d, constant Bead& b, float time) {
    float y = abs(p.y);
    float field = relief(p * 1.6);
    float line = p.x - .84 * y - .042 * y * y + .42 * noise(p * .64) + .035 * noise(3. * p);
    float side = abs(fract(line * .33) - .5);
    float rib = exp(-y * 5.) + .58 * exp(-side * 25.) * exp(-.24 * y);
    float cells = relief(float2(line * 17., y * 7.));
    float2 cell = float2(line * 6., p.y * 7.) + .72 * noise(p * 6.);
    float threads = abs(fract(line * 2.4 + noise(cell * .37)) - .5);
    float mesh =
        exp(-threads * 24.) + .46 * exp(-24. * abs(fract(cell.y + .58 * noise(cell)) - .5));
    float rim = saturate(y / max(.01, 9. * sin(M_PI_F * saturate(-p.x / 47.))));
    float3 green = mix(float3(.007, .051, .015), float3(.21, .46, .027),
                       saturate(.64 * field + .48 * rim + .39 * cells - .23));
    green += float3(.44, .37, .085) * rib + float3(.055, .062, .013) * mesh;
    green *= .72 + .43 * cells + .17 * noise(p * 76.);
    float3 n = normalize(float3(.045 * cos(line * 2.07) + .11 * (cells - .5) + .055 * mesh, 1.,
                                .18 * (2. * smoothstep(-.06, .06, p.y) - 1.) * exp(-y * 5.)));
    float3 lit = illuminate(green, n, float3(0, 1, 0));
    lit = mix(lit, float3(.034, .069, .019), smoothstep(43., 58., -p.x));
    float2 offset = p - float2(b.x, 0);
    float shadow = exp(-length_squared(offset + sun.xz * 1.8) * .5);
    float rimLight = exp(-pow(abs(length(offset) - sqrt(b.a[0])) * 5., 2.));
    float wet = 1. - smoothstep(6.3, 7.4, time);
    return lit * (1. - wet * (.55 * shadow + .36 * rimLight)) +
           wet * float3(.38, .55, .135) * exp(-length_squared(offset + sun.xz * 1.1) * 3.);
}

// Defocused distant radiance for the two dielectric interfaces.
float3 surround(float3 o, float3 d, constant Bead& b, float time) {
    float t = leafHit(o, d);
    if (t < faraway)
        return blade(o.xz + t * d.xz, d, b, time);
    float3 sky = clearSky(normalize(float3(d.x, max(.06, d.y), d.z)), sun);
    float trees = relief(d.xz * 7. + d.y * 2.);
    float3 canopy = mix(float3(.009, .032, .024), float3(.23, .31, .068), trees * trees);
    float3 low = mix(float3(.012, .06, .074), float3(.24, .39, .32), relief(d.xz * 4.));
    return mix(mix(low, canopy, smoothstep(-.34, -.12, d.y)), sky,
               smoothstep(.06, .51, d.y + .24 * (trees - .5))) +
           beam(0., sun.y) * 4. * pow(saturate(dot(d, sun)), 700.);
}

float3 opening(float3 eye, float3 d, float time, float3 behind, thread float& depth) {
    float3 o = eye * 1000.;
    constant Bead& b = shapes[min(lastDrop, int(time * 24.))];
    float t = leafHit(o, d);
    if (t < depth * 1000.) {
        float3 leaf = blade(o.xz + t * d.xz, d, b, time);
        behind = mix(leaf, behind, smoothstep(15., 18., time));
        depth = mix(t * .001, depth, smoothstep(15., 18., time));
    } else {
        float3 pool = mix(float3(.006, .026, .048), float3(.17, .33, .29),
                          relief((o.xz + d.xz * depth * 1000.) * .031));
        behind = mix(pool, behind, smoothstep(7., 10.55, time));
    }
    if (time * 24. >= lastDrop + 1)
        return behind;
    float3 mid = float3(b.x, b.y, 0) + .5 * b.h * float3(b.dx, b.dy, 0);
    if (length(cross(mid - o, d)) > b.h)
        return behind;
    float3 n = 0.;
    // Rebase before forming the quadratic. At 100 mm a float discriminant
    // otherwise moves the entry enough to self-intersect on the next ray.
    float shift = max(0., dot(mid - o, d) - b.h);
    float3 nearEye = o + shift * d;
    float hit = surface(b, nearEye, d, n);
    if (shift + hit >= depth * 1000.)
        return behind;
    depth = (shift + hit) * .001;
    float3 p = nearEye + hit * d;
    float3 reflected = reflect(d, n);
    float3 mirror = surround(p, reflected, b, time);
    // Broad opening in the canopy, above the backlit edge.
    mirror += float3(1.85, 2.16, 2.48) * smoothstep(.24, .62, reflected.y) *
              (1. - smoothstep(.72, .91, reflected.y)) * (.35 + .65 * noise(reflected.xz * 5.));
    float fresnel = .0204 + .9796 * pow(1. - saturate(dot(-d, n)), 5.);
#ifdef CONTROL
    float3 ray = time < 1. ? d : refract(d, n, 1. / 1.333);
#else
    float3 ray = refract(d, n, 1. / 1.333);
#endif
    // Fill unresolved paths after the internal reflection budget with
    // diffuse stream light rather than a dark cap on the neck.
    float3 pass = float3(.085, .205, .198);
    for (int i = 0; i < 3; i++) {
        float3 exitN = 0.;
        float dist = surface(b, p, ray, exitN);
        if (dist == faraway)
            break;
        p += dist * ray;
        if (exitN.y < -.9999 && abs(p.y - leafY) < .001) {
            pass = blade(p.xz, ray, b, time) * .62;
            break;
        }
#ifdef CONTROL
        float3 outRay = time < 1. ? ray : refract(ray, -exitN, 1.333);
#else
        float3 outRay = refract(ray, -exitN, 1.333);
#endif
        if (dot(outRay, outRay) > .5) {
            float3 environment = surround(p, outRay, b, time);
            float grazing = pow(1. - saturate(dot(outRay, exitN)), 5.);
            pass = mix(environment, pass, grazing);
            break;
        }
        ray = reflect(ray, exitN);
    }
    float sheen = pow(saturate(dot(reflected, sun)), 170.);
    return mix(pass, mirror, fresnel) + float3(1., .82, .55) * (.88 * sheen);
}
