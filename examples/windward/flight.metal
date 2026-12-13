float3 localDir(float3 d, float3 right, float3 up, float3 fwd) {
    return float3(dot(d, right), dot(d, up), dot(d, fwd));
}
struct Bird {
    float4 pos;
    float4 pose;
};
float4 fleet(float3 origin, float3 d, float t, constant Bird* birds) {
    float4 closest = float4(0, 0, 0, 1.e6);

    for (int i = 0; i < 112; i++) {
        float4 bird = birds[i].pos;
        float3 delta = origin - bird.xyz;
        float near = -dot(delta, d);
        if (near < .65 || near > closest.w + 2.)
            continue;
        float3 p = delta + near * d;
        if (dot(p, p) > sq(1.76 * bird.w))
            continue;
        int idx = i;
        float4 b = birds[idx].pos;
        float4 a = birds[idx].pose;
        float3 f = normalize(float3(a.y, a.z, 1.));
        float3 x = normalize(cross(float3(0, 1, 0), f));
        x = x * cos(a.x) + cross(f, x) * sin(a.x);
        float3 y = cross(f, x);
        float4 result = paper(localDir((origin - b.xyz) / b.w, x, y, f), localDir(d, x, y, f),
                              localDir(filmSun(t), x, y, f), 1., t + idx);
        result.w *= b.w;
        float3 dye = mix(float3(.19, .056, .021), float3(.91, .74, .574), ss(.06, .68, a.w));
        if (idx % 7 == 3)
            dye = float3(.13, .29, .48);
        result.xyz = mix(result.xyz * dye, float3(.433, .161, .073), ss(14., 171., result.w) * .84);
        if (result.w < closest.w && result.w < 200.)
            closest = result;
    }
    return closest;
}

struct SceneData {
    Bird birds[112];
};

float3 shade(float2 uv, float t, constant SceneData& data) {
    float3 hero = track(t);
    float3 fw = normalize(track(t + .02) - track(t - .02));
    float bank = rollAt(t);
    float3 right = normalize(cross(float3(0, 1, 0), fw));
    float3 up = cross(fw, right);
    right = right * cos(bank) + up * sin(bank);
    up = cross(fw, right);
    float open = ss(.0, 6.7, t), climb = ss(14., 19.5, t), launch = ss(21., 30., t),
          end = ss(29., 36., t);
    float dist = 2.39 + 4.07 * open + 2. * ss(7., 12., t) + 1.9 * climb - 3. * ss(19.5, 23.4, t) +
                 3.6 * launch + 4.6 * end;
    float yaw = 1.04 * (1. - open) + .16 * sin(.72 * t) * open * (1. - climb) +
                .135 * sin(.52 * t + 1.) * launch * (1. - end);
    float elev = .54 - .32 * open + .048 * sin(1.5 * t) * open * (1. - launch) - .08 * climb +
                 .006 * launch - .15 * end;
    float chase = .88 * open * (1. - climb) + .38 * launch * (1. - end);
    float3 back =
        normalize(float3(sin(yaw) - fw.x * chase, sin(elev) - fw.y * .57 * open, -cos(yaw)));
    float3 cam = hero + dist * back;
    float3 look = normalize(-back);
    float3 cr = normalize(cross(float3(0, 1, 0), look)), cu = cross(look, cr);
    float tilt = (.49 * bank * open + .055 * sin(t * .67)) * (1. - end);
    cr = cr * cos(tilt) + cu * sin(tilt);
    cu = cross(look, cr);
    float focal = .87 - .225 * open + .051 * launch - .12 * end;
    float2 center = float2(-.044 * (1. - open) + .093 * open * sin(.89 * t) * (1. - climb) -
                               .056 * launch * (1. - end),
                           .061 - .15 * open - .012 * launch + .018 * end);
    float3 d = normalize(look * focal + cr * (uv.x - center.x) + cu * (uv.y - center.y));
    float4 plane = paper(localDir(cam - hero, right, up, fw), localDir(d, right, up, fw),
                         localDir(filmSun(t), right, up, fw), day(t), t);
    if (t > 22.7) {
        float4 b = fleet(cam - hero, d, t, data.birds);
        if (b.w < plane.w)
            plane = b;
    }
    float depth = plane.w;
    float3 col;
    if (plane.w < 1.e4) {
        col = plane.xyz * (1. - .42 * day(t)) * (1. - .24 * ss(14., 18., t) * ss(21., 20., t));
        col += gold() * .18 * ss(16., 19.4, t) * ss(21.7, 20.4, t);
    } else
        col = world(cam, d, t, hero, depth);
    if (t < 21.7)
        col += embers(cam, d, t, depth);
    return col;
}
