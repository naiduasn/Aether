// World-space channels and mineral beds. Keep the original Cinema centreline.
float edge(float2 p) {
    float w = 1.75 + .028 * abs(p.y);
    float z = p.y;
    float bend = 2.6 * sin(z * .12) + .025 * z * sin(z * .006);
    bend += w * .63 * sin(.031 * z + noise(p * .011)) * smoothstep(38., 200., abs(z));
    return abs(p.x - bend) - w * (.87 + .62 * (noise(p * .033) - .5));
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
        h = max(h, .074 * min(x, 6.));
        if (width >= .36)
            return h + min(0., bank * .22) - .08;
        float b = noise(p * 2.6 + 7. + .42 * noise(p * 5.));
        float stones = .38 * smoothstep(.37, .9, b) + .06 * noise(p * 6.);
        return h + min(0., bank * .22) - .08 +
               stones * (1. - smoothstep(.1, 1.6, x)) * (1. - smoothstep(.06, .36, width));
    }
    float stepSize(float gap, float3 p, float t) const {
        // Slow the march near raised banks, leaving open water at full stride.
        float step = max(.013 + .005 * t, min(.52 * gap, .22 + .45 * p.y));
        float near = smoothstep(.5, 1.35, p.y) * (1. - smoothstep(1.7, 4.8, gap));
        return step * (1. - .73 * near);
    }
};

struct Tree {
    float3 normal;
    float species, height;
};

// Stay within the cell. A trunk reaches below the local soil, and overlapping
// ellipsoids share one stem. Test the actual near surface, including its underside.
void lobe(float3 eye, float3 ray, float3 centre, float3 axes, float species, float height,
          thread float& limit, thread Tree& tree) {
    float3 v = ray / axes;
    float3 rel = (centre - eye) / axes;
    float t = dot(v, rel) / dot(v, v);
    float3 q = t * v - rel;
    float disc = 1. - dot(q, q);
    if (disc <= 0. || t <= 0.)
        return;
    if (species >= 0.) {
        float3 pos = centre + q * axes;
        float2 uv = pos.xz + float2(.68, -.78) * pos.y;
        float clumps = noise(uv * 5.) + .44 * noise(uv * 12.);
        disc -= (.46 - .30 * clumps) * (1. - smoothstep(25., 125., t));
    }
    if (disc <= 0.)
        return;
    float hit = t - sqrt(disc / dot(v, v));
    if (hit > .001 && hit < limit) {
        tree = {normalize((v * hit - rel) / axes), species, height};
        limit = hit;
    }
}

// Traverse both stands in metre order. Rays can pass between or under crowns.
Tree forest(float3 eye, float3 ray, thread float& limit, float3 camera) {
    Tree tree = {float3(0), -1., 0.};
    if (eye.y > 235. && eye.y + min(340., limit) * ray.y > 235.)
        return tree;
    // The radial fade finishes before the traversal bound even on steep rays.
    if (length(eye - camera) > 344.)
        return tree;
    float start = ray.y < -.001 ? max(0., (eye.y - 235.) / (-ray.y)) : 0.;
    for (int layer = 0; layer < 2; ++layer) {
        float2x2 rotation = layer ? float2x2(.8, .6, -.6, .8) : float2x2(1.);
        float2 dir = rotation * ray.xz;
        float2 inv = 1. / max(abs(dir), float2(.000001));
        float2 signD = select(float2(-1), float2(1), dir >= 0.);
        float span = layer ? 2.7 : 3.8;
        float2 offset = layer ? float2(16.3, -14.) : float2(.37, 1.1);
        float2 origin = rotation * eye.xz + offset;
        float2 cell = floor((origin + start * dir) / span);
        float2 boundary = ((cell + .5 + .5 * signD) * span - origin) * signD * inv;
        float t = start;
        for (int i = 0; i < 190 && t < min(limit, 340.); ++i) {
            float2 seed = cell + layer * 74.;
            float2 shift = float2(hash(seed + 8.), hash(seed + 13.)) - .5;
            float2 xz = transpose(rotation) * ((cell + .5 + .20 * shift) * span - offset);
            float bank = edge(xz);
            float along = clamp(dot(xz - eye.xz, ray.xz) / max(.000001, dot(dir, dir)), t,
                                min(limit, min(boundary.x, boundary.y)));
            if (bank > 1.12 && length(eye.xz + ray.xz * along - xz) < .44 * span &&
                hash(seed + 1.) > .065) {
                float ground = Valley{}(xz, .02);
                float3 foot = float3(xz.x, ground, xz.y);
                float size = smoothstep(1.12, 2.75, bank) * (1. - smoothstep(110., 215., ground));
                size *= .44 + .56 * smoothstep(.12, .54, noise(xz * .117 + 3.));
                float h = span * (.61 + .88 * hash(seed + 5.)) * size;
                if (h > .015 && eye.y + ray.y * (ray.y < 0. ? min(boundary.x, boundary.y) : t) <
                                    ground + h + .5) {

                    float species = hash(seed + 9.);
                    float r = span * (.258 + .055 * species) * size;
                    float3 up = float3(0, h, 0);
                    float3 branch = float3(shift.y, 0, -shift.x) * r * .94;
                    lobe(eye, ray, foot + .23 * up - float3(0, .11, 0),
                         float3(.064 * r, .49 * h + .11, .064 * r), -2., 0., limit, tree);
                    lobe(eye, ray, foot + .70 * up, float3(.64 * r, .30 * h, .64 * r), species, 1.,
                         limit, tree);
                    lobe(eye, ray, foot + .53 * up + branch, float3(.62 * r, .23 * h, .58 * r),
                         species, .7, limit, tree);
                    lobe(eye, ray, foot + .47 * up - branch, float3(.59 * r, .20 * h, .58 * r),
                         species, .56, limit, tree);
                    float3 across = float3(branch.z, 0, -branch.x);
                    lobe(eye, ray, foot + .39 * up + across, float3(.59 * r, .2 * h, .51 * r),
                         species, .51, limit, tree);
                    lobe(eye, ray, foot + .58 * up - across, float3(.53 * r, .18 * h, .50 * r),
                         species, .74, limit, tree);
                    lobe(eye, ray, foot + .73 * up + branch * .92,
                         float3(.47 * r, .14 * h, .45 * r), species, .85, limit, tree);
                }
            }
            t = min(boundary.x, boundary.y);
            if (boundary.x < boundary.y) {
                cell.x += signD.x;
                boundary.x += span * inv.x;
            } else {
                cell.y += signD.y;
                boundary.y += span * inv.y;
            }
        }
    }
    return tree;
}

float3 land(float3 p, float width, Tree tree, float3 camera) {
    Valley v;
    float3 n = heightNormal(v, p.xz, max(.008, width));
    float shade = 1.;
    float r = max(.075, width * 2.);
    for (int i = 0; i < 12; ++i, r *= 1.83) {
        float3 q = p + r * sun;
        shade = min(shade, smoothstep(-.11, .08, (q.y - v(q.xz, max(width, .025 * r))) / r));
    }
    float occluder = 12.;
    forest(p + .04 * sun, sun, occluder, camera);
    float fade = smoothstep(160., 330., length(p - camera));
    shade *= mix(.27, 1., max(fade, smoothstep(7., 12., occluder)));
    float meadow = relief(p.xz * .035 + 18.);
    float grain = mix(relief(p.xz * .63), .5, smoothstep(.19, 1.6, width));
    float moss = smoothstep(.18, .85, meadow + .43 * (grain - .5));
    float3 grass = mix(float3(.028, .095, .064), float3(.36, .46, .15), moss);
    float3 shale = mix(float3(.09, .08, .075), float3(.58, .46, .33), grain);
    float cover = smoothstep(.18, .94, p.y + .4 * grain) * smoothstep(.46, .91, n.y) *
                  (1. - smoothstep(190., 390., p.y + 135. * meadow));
    float3 paint = mix(shale, grass, cover);
    float bank = edge(p.xz);
    float trees = smoothstep(.7, 2., bank) * (1. - smoothstep(44., 145., p.y));
    paint = mix(paint, mix(float3(.056, .092, .041), float3(.15, .145, .072), grain), trees);
    // Resolve distant stands into the hillside material at the same rate
    // as the direct and shadow rays lose individual crowns.
    float3 canopy = mix(float3(.027, .068, .046), float3(.13, .168, .074), meadow);
    paint = mix(paint, canopy, fade * smoothstep(.8, 3., bank) * (1. - smoothstep(95., 230., p.y)));
    float2 grainUV = p.xz + p.y * float2(.54, .91);
    float bark = mix(relief(grainUV * 9.), .5, smoothstep(.012, .095, width));
    paint *= .23 + 1.48 * bark + .15 * mix(noise(grainUV * 1.4), .5, smoothstep(.1, .6, width));
    paint =
        mix(paint, float3(.89, .88, .85), smoothstep(415., 515., p.y + 120. * grain + 80. * n.y));
    paint *= (.44 + .56 * smoothstep(0., .13, p.y)) * (.66 + .68 * grain);
    float3 sky = clearSky(normalize(float3(0, .45, 1)), sun);
    float3 direct = beam(p.y, sun.y) / M_PI_F;
    float3 groundLight = paint * (sky * (.56 + .46 * n.y) + direct * shade * saturate(dot(n, sun)));
    if (tree.species == -1.)
        return groundLight;
    if (tree.species == -2.)
        return float3(.076, .043, .021) *
               (sky + .48 * direct * shade * saturate(dot(tree.normal, sun)));
    float top = tree.height;
    float needles = relief(p.xz * 7. + float2(-p.y * 2.7, p.y * 7.));
    float tiers = noise(p.xz * 3.8 + p.y * float2(2., 4.));
    float tuft = mix(.5, .58 * tiers + .42 * needles, 1. - smoothstep(.035, .26, width));
    float species = tree.species;
    float3 leaves = mix(float3(.038, .094, .064), float3(.132, .162, .065), species);
    leaves *= (.48 + .58 * top) * (.37 + 1.21 * smoothstep(.23, .78, tuft));
    float2 uv = p.xz * float2(2.5, 3.) + p.y * float2(1.2, 3.);
    float leaf = mix(noise(uv * 6. + noise(uv) * 3.), .5, smoothstep(.02, .086, width));
    leaves *= .36 + 1.26 * leaf;
    float3 canopyNormal = tree.normal;
    float3 diffuse = sky * (.89 + .34 * canopyNormal.y) +
                     direct * (.13 + .87 * shade) * (.19 + .69 * saturate(dot(canopyNormal, sun)));
    return leaves * diffuse;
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

float3 waveNormal(float2 flow, float2 q, float time, float width) {
    float2 slope = 0.;
    float frequency = 2.;
    for (int i = 0; i < 4; ++i) {
        float2 a = flow * float2(.63, 1.) * frequency + noise(q * 1.7) + i * .13 * time;
        slope +=
            float2(noise(a), noise(a + 17.)) * .18 * (1. - smoothstep(.16, .8, width * frequency)) -
            .09 * (1. - smoothstep(.16, .8, width * frequency));
        frequency *= 2.28;
    }
    return normalize(float3(slope.x, 1., slope.y));
}

float3 mirrorRay(float3 ray, float3 n) {
    // A back-facing wave facet is masked by its neighbours. Continue toward
    // the horizon with a smooth positive elevation instead of tracing below water.
    float3 reflected = reflect(ray, n);
    reflected.y = .5 * (reflected.y + sqrt(reflected.y * reflected.y + .0016));
    return normalize(reflected);
}

float3 stream(float3 p, float3 ray, float time, float width, float3 camera) {
    float2 q = p.xz;
    float light = waterLight(q, width);
    float3 deep = float3(.046, .33, .35) * (.59 + .66 * relief(q * .07)) * light;
    if (width >= .16)
        return deep + .25 * clearSky(normalize(float3(ray.x, -ray.y, ray.z)), sun);
    float2 flow = q + float2(0, .23 * time);
    float3 n = waveNormal(flow, q, time, width);
#ifdef MOTION
    n = ripple(n, q, time);
#endif
    float3 reflected = mirrorRay(ray, n);
    float3 sky = clearSky(normalize(float3(reflected.x, max(.025, reflected.y), reflected.z)), sun);
    float3 mirror = sky;
    if (width < .12) {
        float3 origin = float3(q.x, .003, q.y);
#ifndef REFLECTION_STEPS
#define REFLECTION_STEPS 120
#endif
        float hit = traceHeight(Valley{}, origin, reflected, 120., .006, REFLECTION_STEPS);
        Tree tree = forest(origin, reflected, hit, camera);
        if (hit < 120.)
            mirror = mix(land(origin + reflected * hit, .012 * hit, tree, camera), sky,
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
#ifdef MOTION
    current += waterGlint(reflected, q, time);
#endif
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
    distance = traceHeight(Valley{}, eye, d, limit, 1. / 1008., 680);
    float terrain = distance;
    Tree tree = forest(eye, d, distance, eye);
    float3 p = eye + d * distance;
    float3 color;
    if (distance < limit) {
        color = land(p, distance / 1008., tree, eye);
        if (tree.species != -1. && distance > 160.) {
            // Shade each hit in its own coordinates to keep the texture fixed.
            float fade = smoothstep(160., 330., distance);
            float3 q = eye + d * terrain;
            float3 behind = terrain < limit
                                ? land(q, terrain / 1008., Tree{float3(0), -1., 0.}, eye)
                            : water <= 9000. ? stream(q, d, time, terrain / 1008., eye)
                                             : clearSky(d, sun);
            color = mix(color, behind, fade);
            distance = mix(distance, terrain, fade);
        }
    } else if (water <= 9000.) {
        color = stream(p, d, time, distance / 1008., eye);
    } else {
        distance = 0.;
        return float3(0.);
    }
    return mix(color, float3(.28, .38, .53), .28 * (1. - exp(-distance * .00072)));
}
