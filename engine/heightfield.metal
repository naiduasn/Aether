// Pole-relative metres. Field(xz, footprint) supplies a filtered elevation.
// The caller bounds the interval and supplies a slope-dependent step policy.
// A sampled march can miss narrow peaks. Refine the first bracket we find.
template <typename Field>
float traceHeight(Field surface, float3 eye, float3 ray, float limit, float cone, int steps) {
    float lo = 0., t = .001;
    for (int i = 0; i < steps; ++i) {
        float3 p = eye + t * ray;
        float width = max(.0005, cone * t);
        float gap = p.y - surface(p.xz, width);
        if (gap <= 0.) {
            for (int j = 0; j < 7; ++j) {
                float m = .5 * (lo + t);
                float3 q = eye + ray * m;
                if (q.y > surface(q.xz, max(.0005, cone * m)))
                    lo = m;
                else
                    t = m;
            }
            return t;
        }
        if (t >= limit)
            break;
        lo = t;
        t = min(limit, t + max(width, surface.stepSize(gap, p, t)));
    }
    return limit;
}

template <typename Field> float3 heightNormal(Field surface, float2 p, float width) {
    float2 e = float2(width, 0);
    return normalize(float3(surface(p - e, width) - surface(p + e, width), 2. * width,
                            surface(p - e.yx, width) - surface(p + e.yx, width)));
}
