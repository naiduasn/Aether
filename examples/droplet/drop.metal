#include <metal_stdlib>
using namespace metal;

struct Pass {
    uint width, height, frame, seed, first, count, spp, guides;
};

uint hash32(uint x) {
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    return x ^ (x >> 16);
}

float random01(uint key, uint dimension) {
    return float(hash32(key + dimension * 0x9e3779b9u) >> 8) * 0x1p-24f;
}

float2 disk(uint key, uint dimension) {
    float a = 2 * M_PI_F * random01(key, dimension);
    return sqrt(random01(key, dimension + 1)) * float2(cos(a), sin(a));
}

// Leaf-local coordinates. The camera basis below rolls the blade in the frame.
constant float3 center(0, .45, 0);
constant float3 sun = float3(-.65, .62, -.44) / 1.00024997;
constant float3 warmth(1, .78, .42);

float noise2(float2 p) {
    uint2 cell = as_type<uint2>(int2(floor(p)));
    uint k = cell.x + 701u*cell.y;
    float2 a = smoothstep(0.f, 1.f, fract(p));
    return mix(mix(random01(k,0), random01(k+1,0), a.x),
               mix(random01(k+701,0), random01(k+702,0), a.x), a.y);
}

float3 sky(float3 d, float disc = 1) {
    float mu = saturate(dot(d, sun));
    float3 sky = mix(float3(1.8, 1.35, .83), float3(.19, .51, .97), sqrt(saturate(d.y)));
    sky += warmth * (3 * powr(mu, 24.f) + disc * 115 * smoothstep(.9987f, .999f, mu));
    float2 uv = float2(d.x + .32*d.z,d.y);
    float grove = .6*noise2(uv*9) + .26*noise2(uv*27) + .14*noise2(uv*73);
    float edge = smoothstep(-.03f, .08f, d.y + .05f + .68f*(grove-.5f));
    float3 foliage = mix(float3(.003,.014,.021),float3(.033,.14,.086),grove*grove);
    foliage += warmth * 1.8 * smoothstep(.68f,.8f,grove);
    return mix(foliage, sky, edge);
}

float3 blade(float2 p) {
    float v = p.y - .38 + .15*sin(p.x*.64);
    float u = p.x - .63*abs(v) - .12*v*v + .016*sin(8*v + p.x) + .07*noise2(p*2) + .008*noise2(p*17);
    float rib = exp(-32*abs(v));
    float veins = exp(-38*abs(sin(4.4*u + .56*sin(3*u) + .25*sin(6*u))));
    float cells = noise2(p*97) + noise2(p*37) + noise2(p*12) - 1.5;
    float tissue = .13 + .42*noise2(p*1.5) + .09*sin(9*u) + .16*cells;
    float3 green = mix(float3(.004, .04, .017), float3(.086, .214, .021), tissue);
    return mix(max(green,float3(.002)), float3(.34, .42, .08), saturate(.92*rib + .43*veins));
}

struct Sample { float3 rgb, albedo, normal; };

// Outside a convex cap, an escaping ray can only see the leaf or environment.
Sample outside(float3 o, float3 d, float3 skylight) {
    if (d.y < 0) {
        float2 p = o.xz - d.xz * (o.y / d.y);
        float2 q = (p - float2(0, .38)) / float2(8, 2.55);
        if (dot(q,q) < 1) {
            float3 a = blade(p);
            float3 delta = center - float3(p.x, 0, p.y);
            float3 offset = delta - sun * max(0.f, dot(delta,sun));
            float shadow = smoothstep(.85f, 1.12f, length(offset));
            float contact = smoothstep(.82f, 1.19f, length(p));
            float3 light = .47*skylight + 3.6*sun.y*warmth*shadow;
            return {a * light * (.24 + .76*contact), a, float3(0,1,0)};
        }
    }
    return {sky(d), float3(0), float3(0)};
}

float fresnel(float ci, float ct, float eta) {
    float s = (eta*ci - ct) / (eta*ci + ct);
    float p = (ci - eta*ct) / (ci + eta*ct);
    return .5*(s*s + p*p);
}

Sample trace(float3 o, float3 d, uint key) {
    float2 h = disk(key, 4);
    float3 skylight = sky(float3(h.x, sqrt(saturate(1-dot(h,h))), h.y), 0);
    float3 oc = o - center;
    float b = dot(oc,d);
    float det = b*b - dot(oc,oc) + 1;
    float t = -b - sqrt(max(0.f, det));
    if (det <= 0 || t <= 0 || o.y + t*d.y <= 0) return outside(o,d,skylight);

    // Split Fresnel paths exactly. Continue the single internal branch.
    o += t*d;
    float3 n = normalize(o-center);
    float3 transmitted = refract(d,n,1/1.33f);
    float f = fresnel(saturate(-dot(n,d)), -dot(n,transmitted), 1/1.33f);
    Sample result = {f*outside(o,reflect(d,n),skylight).rgb, float3(1), n};
    float3 weight = float3(1-f);
    d = transmitted;
    for (uint bounce = 1; bounce < 4; ++bounce) {
        float chord = -2*dot(o-center,d);
        float distance = d.y < 0 ? min(chord, -o.y/d.y) : chord;
        weight *= exp(-float3(.15,.054,.024)*distance);
        if (distance < chord) {
            result.rgb += weight * blade(o.xz + distance*d.xz) * (.27*skylight + .15*warmth);
            break;
        }
        o += chord*d;
        n = normalize(center-o);
        transmitted = refract(d,n,1.33f);
        if (dot(transmitted,transmitted) > 0) {
            f = fresnel(saturate(-dot(n,d)), -dot(n,transmitted), 1.33f);
            result.rgb += weight*(1-f)*outside(o,transmitted,skylight).rgb;
            weight *= f;
        }
        d = reflect(d,n);
    }
    return result;
}

kernel void render(device packed_float3 *out [[buffer(0)]], constant Pass &p [[buffer(1)]],
                   uint2 pos [[thread_position_in_grid]]) {
    uint i = pos.y*p.width + pos.x;
    uint size = p.width*p.height;
    uint pixel = hash32(hash32(hash32(p.seed) + p.frame) + i);
    float3 forward = normalize(float3(0,-.39,-1));
    float3 right = normalize(float3(.98,-.2,.078));
    float3 up = cross(right,forward);
    float3 eye = float3(.36,.59,0) - 8*forward;
    float focus = mix(6.46f, 8.2f, smoothstep(0.f,47.f,float(p.frame)));
    float3 rgb = 0, albedo = 0, normal = 0;
    if (p.first) {
        rgb = out[i];
        if (p.guides) {
            albedo = out[i+size];
            normal = out[i+2*size];
        }
    }
    for (uint s = p.first; s < p.first+p.count; ++s) {
        uint key = hash32(pixel+s);
        float2 uv = (float2(pos)+float2(random01(key,0),random01(key,1))
                     -.5*float2(p.width,p.height))/float(p.width);
        float2 lens = .127*disk(key,2);
        float3 offset = right*lens.x + up*lens.y;
        float3 ray = forward + .86*(right*uv.x - up*uv.y);
        Sample hit = trace(eye+offset, normalize(ray*focus-offset), key);
        rgb += hit.rgb;
        albedo += hit.albedo;
        normal += hit.normal;
    }
    float scale = p.first+p.count == p.spp ? 1.f/p.spp : 1.f;
    out[i] = rgb*scale;
    if (p.guides) {
        out[i+size] = albedo*scale;
        out[i+2*size] = normal*scale;
    }
}
