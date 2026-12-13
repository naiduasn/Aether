float3 gold() { return float3(1., .39, .082); }
float3 ice() { return float3(.085, .65, 1.); }
float3 filmSun(float t) { return normalize(float3(.26, -.09 + .212 * ss(17., 27., t), 1)); }
float day(float t) { return .065 * ss(3., 16., t) + .935 * ss(19.9, 22.85, t); }
