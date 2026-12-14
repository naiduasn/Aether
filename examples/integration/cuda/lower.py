"""Lower the generated Last Drop Metal source to C++ for msl.h. Narrow and checked.

The same lowered text compiles with nvcc (CUDA) and clang++ (local CPU smoke).
Anything outside the subset the three generated scenes use is rejected, so a
scene change that needs new Metal features fails here instead of silently
binding to a double-precision C function.
"""

import re
from hashlib import sha256

VERSION = "aether-msl-lower/1"
TOKEN = re.compile(
    r"""
    (?P<directive>^[ \t]*\#(?:[^\n\\]|\\.)*)        # whole preprocessor line
  | (?P<comment>//[^\n]*|/\*.*?\*/)
  | (?P<space>\s+)
  | (?P<number>0[xX][0-9a-fA-F]*\.?[0-9a-fA-F]*(?:[pP][-+]?\d+)?[uUlLfF]*
               |(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?[a-zA-Z]*)
  | (?P<name>[A-Za-z_]\w*)
  | (?P<punct>\[\[|\]\]|<<=|>>=|::|->|\+\+|--|&&|\|\||[-+*/%&|^!=<>]=|<<|>>|[{}()\[\];,.?:~<>=+\-*/%&|^!])
    """,
    re.X | re.M | re.S,
)
# Metal builtins that msl.h implements in FP32. Anything else called must be
# defined by the scene itself.
BUILTINS = set(
    """abs acos all any asin atan atan2 ceil clamp copysign cos cross distance distance_squared
    dot exp exp2 floor fmod fract length length_squared level log log2 max min mix
    mulhi normalize pow reflect refract round rsqrt saturate select sign sin smoothstep
    sqrt step tan transpose trunc sampler sample float2x2""".split()
)
TYPES = {f"{t}{n}" for t in ("float", "int", "uint", "uchar", "bool") for n in "234"} | {
    "float", "int", "uint", "uchar", "bool", "texture2d", "texture3d"
}
VECTORS = {t for t in TYPES if t[-1].isdigit()} | {"float2x2"}
KEYWORDS = set("if for while return sizeof switch defined operator".split())
FORBIDDEN = set(
    """half half2 half3 half4 double threadgroup atomic_uint atomic_int as_type fast precise
    discard_fragment simd_sum simd_shuffle threadgroup_barrier typedef static
    goto asm volatile new delete""".split()
)
ATTRIBUTES = {"buffer", "texture", "thread_position_in_grid"}
SWIZZLE = re.compile(r"^(?:[xyzw]{1,4}|[rgba]{1,4})$")
ASSIGN = {"=", "+=", "-=", "*=", "/="}


class LoweringError(ValueError):
    pass


def tokens(source):
    out, at = [], 0
    while at < len(source):
        m = TOKEN.match(source, at)
        if not m or m.end() == at:
            raise LoweringError(f"cannot lex at byte {at}: {source[at:at + 20]!r}")
        kind = m.lastgroup
        out.append((kind, m.group()))
        at = m.end()
    return out


def number(text):
    if text.lower().startswith("0x"):
        if "." in text or "p" in text.lower():
            if not text.lower().endswith("f"):
                raise LoweringError(f"unsuffixed hex float {text}")
        return text
    body = text.rstrip("uUlLfFhH")
    suffix = text[len(body):]
    if not re.fullmatch(r"(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", body):
        raise LoweringError(f"bad literal {text}")
    floating = "." in body or "e" in body.lower()
    if suffix.lower() == "h" or (floating and suffix.lower() not in ("", "f")):
        raise LoweringError(f"unsupported literal {text}")
    if not floating and suffix.lower() not in ("", "u", "l", "ul", "lu"):
        raise LoweringError(f"unsupported literal {text}")
    # Metal has no double: an unsuffixed literal is float. C++ would promote.
    return body + "f" if floating else text


def fields(code):
    """Struct member names."""
    names = set()
    for body in re.findall(r"\bstruct\s+\w+\s*\{([^}]*)\}", code):
        for decl in body.split(";"):
            names.update(re.findall(r"(\w+)\s*(?:\[[^\]]*\])?\s*(?=,|$)", decl.strip()))
    return names


def condition(text, macros):
    expr = re.sub(r"defined\s*\(\s*(\w+)\s*\)|defined\s+(\w+)",
                  lambda m: str(int((m.group(1) or m.group(2)) in macros)), text)
    expr = expr.replace("&&", " and ").replace("||", " or ").replace("!", " not ")
    if not re.fullmatch(r"[\s()01]*(?:(?:and|or|not)[\s()01]*)*", expr):
        raise LoweringError(f"unsupported condition {text}")
    return bool(eval(expr, {"__builtins__": {}}))  # only 0, 1, and, or, not, ()


def live(toks):
    """Resolve #if/#ifdef/#ifndef/#elif/#else in source order. Keep #define.

    Accepted forms only: bare guards, empty #else/#endif, defined()-only
    conditions, and #define NAME [integer | identifier]. Comments on a
    directive line are dropped; any other trailing text is rejected.
    """
    out, macros, aliases, stack = [], set(), set(), []
    for kind, value in toks:
        active = all(s[0] for s in stack)
        if kind != "directive":
            if active:
                out.append((kind, value))
            continue
        line = re.sub(r"//[^\n]*|/\*.*?\*/", " ", value, flags=re.S)
        m = re.match(r"\s*#\s*(\w+)\s*(.*?)\s*$", line, re.S)
        if not m:
            raise LoweringError(f"bad directive {value.strip()}")
        word, rest = m.group(1), m.group(2)
        if word in ("ifdef", "ifndef") and not re.fullmatch(r"[A-Za-z_]\w*", rest):
            raise LoweringError(f"unsupported guard {value.strip()}")
        if word in ("else", "endif") and rest:
            raise LoweringError(f"trailing text {value.strip()}")
        if word in ("if", "ifdef", "ifndef"):
            if word == "if":
                taken = condition(rest, macros)
            else:
                taken = (rest in macros) == (word == "ifdef")
            stack.append([taken, taken])  # [this branch live, any branch taken]
        elif word in ("elif", "else"):
            if not stack:
                raise LoweringError("unbalanced conditional")
            top = stack[-1]
            taken = not top[1] and (word == "else" or condition(rest, macros))
            top[0], top[1] = taken, top[1] or taken
        elif word == "endif":
            if not stack:
                raise LoweringError("unbalanced conditional")
            stack.pop()
        elif not active:
            continue
        elif word == "define":
            d = re.fullmatch(r"([A-Za-z_]\w*)(?:\s+(\d+|[A-Za-z_]\w*))?", rest)
            if not d:
                raise LoweringError(f"unsupported macro {value.strip()}")
            macros.add(d.group(1))
            if d.group(2) and not d.group(2).isdigit():
                aliases.add(d.group(2))
            out.append((kind, "#define " + " ".join(g for g in d.groups() if g)))
        elif word == "error":
            raise LoweringError(f"scene #error {rest}")
        elif word == "include":
            if rest != "<metal_stdlib>":
                raise LoweringError(f"unsupported include {value.strip()}")
        else:
            raise LoweringError(f"unsupported directive {value.strip()}")
    if stack:
        raise LoweringError("unbalanced conditional")
    return out, aliases


def lower(metal):
    if isinstance(metal, bytes):
        metal = metal.decode()
    toks, aliases = live([t for t in tokens(metal) if t[0] != "comment"])
    code = " ".join(v for k, v in toks if k not in ("directive",))
    # A struct field spelled like a swizzle stays a field access; using it on
    # a vector then fails to compile instead of guessing.
    members = fields(code)
    sig = [i for i, (k, _) in enumerate(toks) if k not in ("space", "directive")]
    nxt = {a: b for a, b in zip(sig, sig[1:])}
    rank = {a: n for n, a in enumerate(sig)}

    def after(i):
        return toks[nxt[i]][1] if i in nxt else None

    # Callable names: scene functions, structs, macros and any name that also
    # appears outside call position (parameters such as a functor). A C math
    # function msl.h lacks only ever appears called, so it is rejected.
    called = {
        toks[i][1]
        for n, i in enumerate(sig)
        if toks[i][0] == "name" and after(i) == "(" and (n == 0 or toks[sig[n - 1]][1] != ".")
    }
    values = {toks[i][1] for i in sig if toks[i][0] == "name" and after(i) != "("}
    defined = set(re.findall(r"\bstruct\s+(\w+)", code)) | values
    for k, v in toks:
        if k == "directive":
            m = re.match(r"\s*#\s*define\s+(\w+)", v)
            if m:
                defined.add(m.group(1))

    def declares_function(i):
        # From a declaration start, a "(" before ";", "{" or "=" means a function.
        while i is not None:
            v = toks[i][1]
            if v in (";", "{", "="):
                return False
            if v == "(":
                return True
            i = nxt.get(i)
        return False

    # File-scope vector constants become device accessors returning the same
    # FP32 expression: nvcc rejects __device__ globals with nonempty
    # constructors. A local, parameter or field reusing the name is rejected.
    vectors = {}
    for n, i in enumerate(sig[:-3]):
        if toks[i][1] == "constant" and toks[sig[n + 1]][1] in VECTORS:
            name = toks[sig[n + 2]][1]
            if toks[sig[n + 3]][1] != "=" or toks[sig[n + 2]][0] != "name":
                raise LoweringError(f"unsupported vector constant {name}")
            vectors[name] = (i, f"msl_constant_{name}")
    for name, (decl, accessor) in vectors.items():
        if accessor in values | called:
            raise LoweringError(f"name collides with {accessor}")
        for n, i in enumerate(sig):
            if toks[i][1] == name and i != nxt[nxt[decl]]:
                before = toks[sig[n - 1]]
                typed = before[0] == "name" and before[1] not in KEYWORDS | {"else"}
                if typed or before[1] in ("&", "."):
                    raise LoweringError(f"{name} is redeclared or used as a field")

    out, scopes, start, parens, closing = [], [], True, 0, False
    i = 0
    while i < len(toks):
        kind, value = toks[i]
        depth = len(scopes)
        declaring = start and (not scopes or scopes[-1] == "struct")
        if kind == "name" and after(i) == "(" and (not scopes or scopes[-1] == "struct"):
            defined.add(value)
        if kind == "directive":  # only live, canonical #define lines remain
            out.append(value + "\n")
            i += 1
            continue
        if kind == "space":
            out.append(value)
            i += 1
            continue
        if kind == "number":
            value = number(value)
        elif kind == "name":
            if value in FORBIDDEN or value.startswith(("simd_", "quad_", "atomic")):
                raise LoweringError(f"unsupported Metal feature {value}")
            prev = out_last(out)
            if value == "using":
                stop = nxt[nxt[i]]
                if (depth, after(i), toks[stop][1], after(stop)) != (0, "namespace", "metal", ";"):
                    raise LoweringError("unexpected using")
                i = nxt[stop] + 1
                continue
            if value == "template":
                # Only "template <typename Name>" ahead of a file-scope function.
                j = nxt[i]
                seq = [toks[j][1]]
                for _ in range(3):
                    j = nxt[j]
                    seq.append(toks[j][1])
                if depth or not start or seq[0] != "<" or seq[1] != "typename" or seq[3] != ">":
                    raise LoweringError("unsupported template")
                out.append("template <typename " + seq[2] + ">")
                i = j + 1
                continue
            if prev == ".":
                if SWIZZLE.match(value) and value not in members:
                    lanes = ["xyzw".index(c) if c in "xyzw" else "rgba".index(c) for c in value]
                    if len(lanes) == 1:
                        value = "xyzw"[lanes[0]]
                    else:
                        method = "ref" if after(i) in ASSIGN else "sw"
                        value = f"{method}<{','.join(map(str, lanes))}>()"
            elif value == "constant" and i in {d for d, _ in vectors.values()}:
                kind_, name = after(i), toks[nxt[nxt[i]]][1]
                out.append(f"MSL_SCENE {kind_} {vectors[name][1]}() {{ return")
                i = nxt[nxt[nxt[i]]] + 1  # past "constant TYPE NAME ="
                start, closing = False, True
                continue
            elif value == "constant":
                value = "MSL_GLOBAL const" if depth == 0 and not parens else "const"
            elif value in vectors and prev != "." and i > vectors[value][0]:
                value = vectors[value][1] + "()"
            elif value in ("device", "thread"):
                if after(i) not in TYPES | defined | {"const"}:
                    raise LoweringError(f"unexpected {value} qualifier")
                value = ""
            elif value == "kernel":
                if depth:
                    raise LoweringError("nested kernel")
                value = "MSL_SCENE"
            elif declaring and value not in ("struct", "constexpr") and declares_function(i):
                value = "MSL_SCENE " + value
            start = False
        elif kind == "punct":
            if value == "[[":
                j = nxt[i]
                if toks[j][1] not in ATTRIBUTES:
                    raise LoweringError(f"unsupported attribute {toks[j][1]}")
                while toks[j][1] != "]]":
                    j += 1
                i = j + 1
                continue
            parens += (value == "(") - (value == ")")
            if closing and not parens and value == ",":
                raise LoweringError("one vector constant per declaration")
            if closing and not parens and value == ";":
                value, closing = "; }", False
            if value == "{":
                n = rank[i]
                struct = n >= 2 and toks[sig[n - 2]][1] == "struct"
                scopes.append("struct" if struct else "block")
            elif value == "}":
                if not scopes:
                    raise LoweringError("unbalanced braces")
                scopes.pop()
            start = value in (";", "}", "; }") or (value == "{" and scopes[-1] == "struct")
        out.append(value)
        i += 1
    if scopes:
        raise LoweringError("unbalanced braces")
    missing = aliases - defined - TYPES - BUILTINS
    if missing:
        raise LoweringError(f"macro aliases undefined names {sorted(missing)}")
    unknown = called - BUILTINS - TYPES - KEYWORDS - ATTRIBUTES - defined
    if unknown:
        raise LoweringError(f"unknown functions {sorted(unknown)}")
    body = "".join(out)
    return (
        f"// {VERSION} from Metal sha256 {sha256(metal.encode()).hexdigest()}\n"
        '#include "msl.h"\nnamespace msl {\n' + body + "\n}  // namespace msl\n"
    )


def out_last(out):
    for v in reversed(out):
        if v.strip():
            return v.strip().split()[-1] if not v.startswith("#") else None
    return None
