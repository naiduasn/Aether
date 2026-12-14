// The Metal Shading Language subset that lower.py emits. Host and device.
// FP32 throughout: every scalar helper calls the float C function, never the
// double overload. Build without fast math or FMA contraction (see build()).
#pragma once
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <type_traits>

// MSL_FN: builtins, host and device. MSL_SCENE: lowered scene functions, which
// read __device__ globals, so device-only under CUDA.
#ifdef __CUDACC__
#define MSL_SCENE __device__ inline
#define MSL_FN __host__ __device__ inline
#define MSL_CX __host__ __device__ constexpr
#define MSL_GLOBAL __device__
// __trap is device-only; MSL_TRAP also sits in __host__ __device__ builtins.
#ifdef __CUDA_ARCH__
#define MSL_TRAP() __trap()
#else
#define MSL_TRAP() abort()
#endif
#else
#define MSL_SCENE inline
#define MSL_FN inline
#define MSL_CX constexpr
#define MSL_GLOBAL static
#define MSL_TRAP() abort()
#endif
#define M_PI_F 3.14159265358979323846264338327950288f

namespace msl {
typedef unsigned int uint;
typedef unsigned char uchar;
using std::enable_if_t;
template <class S> constexpr bool scalar = std::is_arithmetic<S>::value;

template <class T, int N> struct vec;
#define MSL_COMMON(N)                                                                  \
    MSL_CX T& operator[](int i) { return i == 0 ? x : i == 1 ? y : at(i); }            \
    MSL_CX T operator[](int i) const { return i == 0 ? x : i == 1 ? y : at(i); }       \
    template <int... I> MSL_CX vec<T, sizeof...(I)> sw() const { return {(*this)[I]...}; } \
    template <int... I> MSL_CX ref_t<T, N, I...> ref() { return {*this}; }              \
    template <class U, enable_if_t<!std::is_same<U, T>::value, int> = 0>              \
    MSL_CX explicit vec(vec<U, N> v) : vec() {                                         \
        for (int i = 0; i < N; ++i) (*this)[i] = T(v[i]);                              \
    }

// Swizzle written as an lvalue, e.g. w.xz += d.
template <class T, int N, int... I> struct ref_t {
    vec<T, N>& v;
    typedef vec<T, sizeof...(I)> V;
    template <class F> MSL_CX ref_t& apply(V r, F f) {
        const int index[] = {I...};
        for (int k = 0; k < int(sizeof...(I)); ++k) v[index[k]] = f(v[index[k]], r[k]);
        return *this;
    }
    MSL_CX ref_t& operator=(V r) { return apply(r, [](T, T b) { return b; }); }
    MSL_CX ref_t& operator+=(V r) { return apply(r, [](T a, T b) { return a + b; }); }
    MSL_CX ref_t& operator-=(V r) { return apply(r, [](T a, T b) { return a - b; }); }
    MSL_CX ref_t& operator*=(V r) { return apply(r, [](T a, T b) { return a * b; }); }
    MSL_CX ref_t& operator/=(V r) { return apply(r, [](T a, T b) { return a / b; }); }
};

template <class T> struct vec<T, 2> {
    T x, y;
    MSL_CX T& at(int) { return y; }
    MSL_CX T at(int) const { return y; }
    MSL_CX vec() : x(), y() {}
    template <class S, enable_if_t<scalar<S>, int> = 0> MSL_CX vec(S s) : x(T(s)), y(T(s)) {}
    template <class A, class B, enable_if_t<scalar<A> && scalar<B>, int> = 0>
    MSL_CX vec(A a, B b) : x(T(a)), y(T(b)) {}
    MSL_COMMON(2)
};
template <class T> struct vec<T, 3> {
    T x, y, z;
    MSL_CX T& at(int) { return z; }
    MSL_CX T at(int) const { return z; }
    MSL_CX vec() : x(), y(), z() {}
    template <class S, enable_if_t<scalar<S>, int> = 0> MSL_CX vec(S s) : x(T(s)), y(T(s)), z(T(s)) {}
    template <class A, class B, class C, enable_if_t<scalar<A> && scalar<B> && scalar<C>, int> = 0>
    MSL_CX vec(A a, B b, C c) : x(T(a)), y(T(b)), z(T(c)) {}
    template <class S, enable_if_t<scalar<S>, int> = 0>
    MSL_CX vec(vec<T, 2> a, S c) : x(a.x), y(a.y), z(T(c)) {}
    template <class S, enable_if_t<scalar<S>, int> = 0>
    MSL_CX vec(S a, vec<T, 2> b) : x(T(a)), y(b.x), z(b.y) {}
    MSL_COMMON(3)
};
template <class T> struct vec<T, 4> {
    T x, y, z, w;
    MSL_CX T& at(int i) { return i == 2 ? z : w; }
    MSL_CX T at(int i) const { return i == 2 ? z : w; }
    MSL_CX vec() : x(), y(), z(), w() {}
    template <class S, enable_if_t<scalar<S>, int> = 0>
    MSL_CX vec(S s) : x(T(s)), y(T(s)), z(T(s)), w(T(s)) {}
    template <class A, class B, class C, class D,
              enable_if_t<scalar<A> && scalar<B> && scalar<C> && scalar<D>, int> = 0>
    MSL_CX vec(A a, B b, C c, D d) : x(T(a)), y(T(b)), z(T(c)), w(T(d)) {}
    template <class S, enable_if_t<scalar<S>, int> = 0>
    MSL_CX vec(vec<T, 3> a, S d) : x(a.x), y(a.y), z(a.z), w(T(d)) {}
    MSL_CX vec(vec<T, 2> a, vec<T, 2> b) : x(a.x), y(a.y), z(b.x), w(b.y) {}
    MSL_COMMON(4)
};

#define MSL_VECS(T, name) \
    typedef vec<T, 2> name##2; \
    typedef vec<T, 3> name##3; \
    typedef vec<T, 4> name##4;
MSL_VECS(float, float)
MSL_VECS(int, int)
MSL_VECS(uint, uint)
MSL_VECS(uchar, uchar)
MSL_VECS(bool, bool)

template <class A> struct traits { static constexpr int n = 0; typedef A type; };
template <class T, int N> struct traits<vec<T, N>> { static constexpr int n = N; typedef T type; };
template <class A> constexpr bool is_vec = traits<A>::n > 0;
// The vector type of a mixed vector/scalar call. Scalars broadcast.
template <class... A> struct pick;
template <class A> struct pick<A> { typedef A type; };
template <class A, class... R> struct pick<A, R...> {
    typedef std::conditional_t<is_vec<A>, A, typename pick<R...>::type> type;
};
template <class... A> using V_t = typename pick<A...>::type;
template <class... A> constexpr bool any_vec = (is_vec<A> || ...);

template <class V, class F, class... A> MSL_CX V each(F f, A... a) {
    V r;
    for (int i = 0; i < traits<V>::n; ++i) r[i] = f(V(a)[i]...);
    return r;
}

// Arithmetic. Scalars broadcast to the vector's element type, as in Metal.
#define MSL_BINARY(op)                                                               \
    template <class A, class B, enable_if_t<any_vec<A, B>, int> = 0>                  \
    MSL_CX V_t<A, B> operator op(A a, B b) {                                          \
        typedef typename traits<V_t<A, B>>::type T;                                    \
        return each<V_t<A, B>>([](T x, T y) { return T(x op y); }, a, b);             \
    }                                                                                  \
    template <class T, int N, class B> MSL_CX vec<T, N>& operator op##=(vec<T, N>& a, B b) { \
        return a = a op b;                                                             \
    }
MSL_BINARY(+)
MSL_BINARY(-)
MSL_BINARY(*)
MSL_BINARY(/)
MSL_BINARY(%)
MSL_BINARY(^)
MSL_BINARY(&)
MSL_BINARY(|)
MSL_BINARY(<<)
MSL_BINARY(>>)
template <class T, int N> MSL_CX vec<T, N> operator-(vec<T, N> a) {
    return each<vec<T, N>>([](T x) { return T(-x); }, a);
}
template <class T, int N> MSL_CX vec<T, N> operator+(vec<T, N> a) { return a; }
#define MSL_COMPARE(op)                                                              \
    template <class A, class B, enable_if_t<any_vec<A, B>, int> = 0>                  \
    MSL_CX vec<bool, traits<V_t<A, B>>::n> operator op(A a, B b) {                    \
        typedef V_t<A, B> V;                                                           \
        vec<bool, traits<V>::n> r;                                                     \
        for (int i = 0; i < traits<V>::n; ++i) r[i] = V(a)[i] op V(b)[i];              \
        return r;                                                                      \
    }
MSL_COMPARE(<)
MSL_COMPARE(>)
MSL_COMPARE(<=)
MSL_COMPARE(>=)
MSL_COMPARE(==)
MSL_COMPARE(!=)
template <int N> MSL_CX bool all(vec<bool, N> v) {
    for (int i = 0; i < N; ++i)
        if (!v[i]) return false;
    return true;
}
template <int N> MSL_CX bool any(vec<bool, N> v) {
    for (int i = 0; i < N; ++i)
        if (v[i]) return true;
    return false;
}

// Scalar math. Mixed integer/float arguments promote to float, never double.
template <class... A>
using S_t = std::conditional_t<(std::is_floating_point<A>::value || ...), float,
                               std::common_type_t<A...>>;
#define MSL_UNARY(name, expr)                                                         \
    MSL_FN float name(float x) { return expr; }                                       \
    template <class T, int N> MSL_FN vec<T, N> name(vec<T, N> v) {                    \
        return each<vec<T, N>>([](T x) { return name(x); }, v);                       \
    }
MSL_UNARY(exp, ::expf(x))
MSL_UNARY(exp2, ::exp2f(x))
MSL_UNARY(log, ::logf(x))
MSL_UNARY(log2, ::log2f(x))
MSL_UNARY(sqrt, ::sqrtf(x))
MSL_UNARY(rsqrt, 1.f / ::sqrtf(x))
MSL_UNARY(sin, ::sinf(x))
MSL_UNARY(cos, ::cosf(x))
MSL_UNARY(tan, ::tanf(x))
MSL_UNARY(asin, ::asinf(x))
MSL_UNARY(acos, ::acosf(x))
MSL_UNARY(atan, ::atanf(x))
MSL_UNARY(floor, ::floorf(x))
MSL_UNARY(ceil, ::ceilf(x))
MSL_UNARY(trunc, ::truncf(x))
MSL_UNARY(round, ::roundf(x))
// Metal: fract(x) = min(x - floor(x), 0x1.fffffep-1f).
MSL_UNARY(fract, ::fminf(x - ::floorf(x), 0x1.fffffep-1f))
MSL_UNARY(saturate, ::fminf(::fmaxf(x, 0.f), 1.f))
MSL_UNARY(sign, x > 0.f ? 1.f : x < 0.f ? -1.f : 0.f)
MSL_FN int abs(int x) { return x < 0 ? -x : x; }
MSL_FN float abs(float x) { return ::fabsf(x); }
template <class T, int N> MSL_FN vec<T, N> abs(vec<T, N> v) {
    return each<vec<T, N>>([](T x) { return abs(x); }, v);
}

#define MSL_BINARY_FN(name, expr)                                                     \
    template <class A, class B, enable_if_t<scalar<A> && scalar<B>, int> = 0>         \
    MSL_FN S_t<A, B> name(A a0, B b0) {                                               \
        typedef S_t<A, B> T;                                                           \
        T a = T(a0), b = T(b0);                                                        \
        return expr;                                                                   \
    }                                                                                  \
    template <class A, class B, enable_if_t<any_vec<A, B>, int> = 0>                  \
    MSL_FN V_t<A, B> name(A a, B b) {                                                 \
        typedef typename traits<V_t<A, B>>::type T;                                    \
        return each<V_t<A, B>>([](T x, T y) { return name(x, y); }, a, b);            \
    }
MSL_BINARY_FN(min, b < a ? b : a)
MSL_BINARY_FN(max, a < b ? b : a)
MSL_BINARY_FN(pow, T(::powf(a, b)))
MSL_BINARY_FN(atan2, T(::atan2f(a, b)))
MSL_BINARY_FN(fmod, T(::fmodf(a, b)))
MSL_BINARY_FN(copysign, T(::copysignf(a, b)))
MSL_BINARY_FN(step, b < a ? T(0) : T(1))

#define MSL_TERNARY_FN(name, expr)                                                    \
    template <class A, class B, class C, enable_if_t<scalar<A> && scalar<B> && scalar<C>, int> = 0> \
    MSL_FN S_t<A, B, C> name(A a0, B b0, C c0) {                                      \
        typedef S_t<A, B, C> T;                                                        \
        T a = T(a0), b = T(b0), c = T(c0);                                             \
        return expr;                                                                   \
    }                                                                                  \
    template <class A, class B, class C, enable_if_t<any_vec<A, B, C>, int> = 0>      \
    MSL_FN V_t<A, B, C> name(A a, B b, C c) {                                         \
        typedef typename traits<V_t<A, B, C>>::type T;                                 \
        return each<V_t<A, B, C>>([](T x, T y, T z) { return name(x, y, z); }, a, b, c); \
    }
MSL_TERNARY_FN(clamp, min(max(a, b), c))
// Exact at both endpoints, so mix(x, y, 1) == y. Production's World and
// Atmosphere witnesses agree bit for bit at join = 1 only with that property.
MSL_TERNARY_FN(mix, T(::fmaf(c, b, ::fmaf(-c, a, a))))
MSL_TERNARY_FN(smoothstep, (c = clamp((c - a) / (b - a), T(0), T(1)), c * c * (T(3) - T(2) * c)))

template <class A, class B, enable_if_t<scalar<A> && scalar<B>, int> = 0>
MSL_FN S_t<A, B> select(A a, B b, bool c) { return c ? S_t<A, B>(b) : S_t<A, B>(a); }
template <class A, class B, int N, enable_if_t<any_vec<A, B>, int> = 0>
MSL_FN V_t<A, B> select(A a0, B b0, vec<bool, N> c) {
    V_t<A, B> a(a0), b(b0), r;
    for (int i = 0; i < N; ++i) r[i] = c[i] ? b[i] : a[i];
    return r;
}

template <class T, int N> MSL_FN T dot(vec<T, N> a, vec<T, N> b) {
    T s = a[0] * b[0];
    for (int i = 1; i < N; ++i) s = s + a[i] * b[i];
    return s;
}
template <class T, int N> MSL_FN T length_squared(vec<T, N> a) { return dot(a, a); }
template <class T, int N> MSL_FN T length(vec<T, N> a) { return sqrt(dot(a, a)); }
template <class T, int N> MSL_FN T distance(vec<T, N> a, vec<T, N> b) { return length(a - b); }
template <class T, int N> MSL_FN T distance_squared(vec<T, N> a, vec<T, N> b) {
    return length_squared(a - b);
}
template <class T, int N> MSL_FN vec<T, N> normalize(vec<T, N> a) { return a / length(a); }
MSL_FN float3 cross(float3 a, float3 b) {
    return float3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
}
template <class T, int N> MSL_FN vec<T, N> reflect(vec<T, N> i, vec<T, N> n) {
    return i - 2.f * dot(n, i) * n;
}
template <class T, int N> MSL_FN vec<T, N> refract(vec<T, N> i, vec<T, N> n, float eta) {
    float d = dot(n, i), k = 1.f - eta * eta * (1.f - d * d);
    return k < 0.f ? vec<T, N>(0) : eta * i - (eta * d + sqrt(k)) * n;
}
MSL_FN uint mulhi(uint a, uint b) { return uint((uint64_t(a) * b) >> 32); }

// Column-major, as in Metal.
struct float2x2 {
    float2 c[2];
    MSL_CX explicit float2x2(float s) : c{float2(s, 0), float2(0, s)} {}
    MSL_CX float2x2(float a, float b, float d, float e) : c{float2(a, b), float2(d, e)} {}
};
MSL_FN float2 operator*(float2x2 m, float2 v) { return m.c[0] * v.x + m.c[1] * v.y; }
MSL_FN float2x2 transpose(float2x2 m) { return float2x2(m.c[0].x, m.c[1].x, m.c[0].y, m.c[1].y); }

// Textures. Only the sampler Flight declares is implemented; anything else traps.
enum class coord { normalized, pixel };
enum class address { repeat, clamp_to_edge, clamp_to_zero, mirrored_repeat };
enum class filter { nearest, linear };
enum class mip_filter { none, nearest, linear };
struct sampler {
    coord c;
    address a;
    filter f;
    mip_filter m;
    MSL_CX sampler(coord c, address a, filter f, mip_filter m) : c(c), a(a), f(f), m(m) {}
};
struct level {
    float lod;
    MSL_CX explicit level(float l) : lod(l) {}
};
template <class T> struct texture2d {};

// Weights are rounded to 1/256: 8 fractional bits, as D3D11 requires of
// hardware filtering. Apple's exact weight precision is not published.
MSL_FN float weight(float f) { return ::floorf(f * 256.f + .5f) * (1.f / 256.f); }

// R8Unorm cube with a full box-filtered mip chain (see mips()).
template <class T> struct texture3d {
    const uchar* data;
    int size, levels;
    uint offset[16];
    MSL_FN float texel(int l, int x, int y, int z) const {
        int n = size >> l;
        return float(data[offset[l] + (uint(z) * n + uint(y)) * n + uint(x)]) * (1.f / 255.f);
    }
    // Wrap in normalized space first, then linear interpolation x, y, z.
    MSL_FN float trilinear(int l, float3 p) const {
        int n = size >> l, i[3], j[3];
        float f[3];
        for (int k = 0; k < 3; ++k) {
            float u = p[k] - ::floorf(p[k]);
            float t = u * float(n) - .5f, base = ::floorf(t);
            f[k] = weight(t - base);
            int b = int(base) % n;
            i[k] = b < 0 ? b + n : b;
            j[k] = i[k] + 1 == n ? 0 : i[k] + 1;
        }
        float c00 = mix(texel(l, i[0], i[1], i[2]), texel(l, j[0], i[1], i[2]), f[0]);
        float c10 = mix(texel(l, i[0], j[1], i[2]), texel(l, j[0], j[1], i[2]), f[0]);
        float c01 = mix(texel(l, i[0], i[1], j[2]), texel(l, j[0], i[1], j[2]), f[0]);
        float c11 = mix(texel(l, i[0], j[1], j[2]), texel(l, j[0], j[1], j[2]), f[0]);
        return mix(mix(c00, c10, f[1]), mix(c01, c11, f[1]), f[2]);
    }
    MSL_FN float4 sample(sampler s, float3 p, level lod) const {
        if (s.c != coord::normalized || s.a != address::repeat || s.f != filter::linear ||
            s.m != mip_filter::linear)
            MSL_TRAP();
        // Clamp to [0, levels - 1]; NaN selects the base level.
        float l = lod.lod > 0.f ? ::fminf(lod.lod, float(levels - 1)) : 0.f;
        int l0 = int(::floorf(l));
        float t = weight(l - float(l0));
        float v = trilinear(l0, p);
        if (t > 0.f && l0 + 1 < levels)
            v = mix(v, trilinear(l0 + 1, p), t);
        return float4(v, 0, 0, 1);
    }
};

// Host-side mip chain: each level averages 2x2x2 parents, rounding half up.
// Returns the total bytes written; offsets are filled for every level.
inline size_t mips(uchar* data, int size, uint* offset, int* levels) {
    size_t at = 0;
    int l = 0;
    for (int n = size; n >= 1; n >>= 1, ++l) {
        offset[l] = uint(at);
        if (n != size) {
            const uchar* parent = data + offset[l - 1];
            int p = n * 2;
            for (int z = 0; z < n; ++z)
                for (int y = 0; y < n; ++y)
                    for (int x = 0; x < n; ++x) {
                        uint sum = 4;
                        for (int k = 0; k < 8; ++k)
                            sum += parent[((2 * z + (k >> 2)) * p + 2 * y + (k >> 1 & 1)) * p +
                                          2 * x + (k & 1)];
                        data[at + (size_t(z) * n + y) * n + x] = uchar(sum >> 3);
                    }
        }
        at += size_t(n) * n * n;
    }
    *levels = l;
    return at;
}
}  // namespace msl
