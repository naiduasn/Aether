// Geometry helper for director.cartoon_art. No image loaders, fonts or rasterizer.
use kurbo::{BezPath, PathEl};
use serde_json::{json, Map, Value};
use std::io::{self, Read};
use usvg::tiny_skia_path::{Path, PathSegment, Point, Transform};

// F0 uses even-odd polygons. Restrict imported nonzero fills to simple contours.
fn simple(points: &[[f64; 2]]) -> bool {
    let n = points.len();
    if !(3..=1024).contains(&n) {
        return false;
    }
    let cross = |a: [f64; 2], b: [f64; 2], c: [f64; 2]| {
        (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    };
    let mut area = 0.;
    for i in 0..n {
        let (a, b) = (points[i], points[(i + 1) % n]);
        area += a[0] * b[1] - a[1] * b[0];
        for j in i + 2..n {
            if i == 0 && j == n - 1 {
                continue;
            }
            let (c, d) = (points[j], points[(j + 1) % n]);
            if (0..2).all(|k| a[k].min(b[k]) <= c[k].max(d[k]) && c[k].min(d[k]) <= a[k].max(b[k]))
                && cross(a, b, c) * cross(a, b, d) <= 0.
                && cross(c, d, a) * cross(c, d, b) <= 0.
            {
                return false;
            }
        }
    }
    area.abs() > 1e-9
}

fn polygon(path: &Path, transform: Transform, budget: &mut usize) -> Result<Vec<[f64; 2]>, String> {
    let mut curve = BezPath::new();
    let mut valid = true;
    let mut point = |mut p: Point| {
        transform.map_point(&mut p);
        valid &= p.x.abs() <= 1e6 && p.y.abs() <= 1e6;
        (p.x as f64, p.y as f64)
    };
    for segment in path.segments() {
        match segment {
            PathSegment::MoveTo(p) if curve.is_empty() => curve.move_to(point(p)),
            PathSegment::MoveTo(_) => {
                return Err("compound contour (including a closed stroke)".into())
            }
            PathSegment::LineTo(p) => curve.line_to(point(p)),
            PathSegment::QuadTo(p, q) => curve.quad_to(point(p), point(q)),
            PathSegment::CubicTo(p, q, r) => curve.curve_to(point(p), point(q), point(r)),
            PathSegment::Close => curve.close_path(),
        }
    }
    if !valid {
        return Err("invalid or oversized transformed geometry".into());
    }
    let mut points = Vec::new();
    kurbo::flatten(curve, 0.05, |el| {
        if let PathEl::MoveTo(p) | PathEl::LineTo(p) = el {
            if *budget > 0 {
                *budget -= 1;
                points.push([p.x, p.y]);
            }
        }
    });
    if *budget == 0 {
        return Err("too many vertices".into());
    }
    points.dedup();
    if points.first() == points.last() {
        points.pop();
    }
    if !simple(&points) {
        return Err("degenerate, intersecting or oversized polygon".into());
    }
    Ok(points)
}

fn shape(
    path: &Path,
    transform: Transform,
    paint: &usvg::Paint,
    opacity: f32,
    budget: &mut usize,
) -> Result<Value, String> {
    let usvg::Paint::Color(c) = paint else {
        return Err("expected solid paint".into());
    };
    let alpha = (opacity * 255.).round() as u8;
    let mut fill = format!("#{:02x}{:02x}{:02x}", c.red, c.green, c.blue);
    if alpha != 255 {
        fill.push_str(&format!("{alpha:02x}"));
    }
    Ok(json!({"fill":fill,"poly":polygon(path,transform,budget)?}))
}

fn collect(
    group: &usvg::Group,
    out: &mut Map<String, Value>,
    budget: &mut usize,
) -> Result<(), String> {
    for node in group.children() {
        match node {
            usvg::Node::Group(g) => collect(g, out, budget)?,
            usvg::Node::Path(p) => {
                let id = p.id();
                let t = p.abs_transform();
                // Preflight makes hidden anchor circles visible solely to obtain this transform.
                if id.starts_with("pivot_") || id.starts_with("socket_") {
                    let bounds = p.data().bounds();
                    let mut center = Point::from_xy(
                        bounds.x() + bounds.width() * 0.5,
                        bounds.y() + bounds.height() * 0.5,
                    );
                    t.map_point(&mut center);
                    out.insert(id.to_owned(), json!([center.x, center.y]));
                    continue;
                }
                let mut shapes = vec![];
                if let Some(f) = p.fill() {
                    shapes.push(
                        shape(p.data(), t, f.paint(), f.opacity().get(), budget)
                            .map_err(|e| format!("{id}: {e}"))?,
                    );
                }
                if let Some(s) = p.stroke() {
                    let (sx, sy) = t.get_scale();
                    let scale = sx.max(sy);
                    if !(0.0..=1000.0).contains(&scale) {
                        return Err(format!("{id}: unsupported scale"));
                    }
                    // Normal SVG strokes expand in local units, before the viewport transform.
                    let outline = p
                        .data()
                        .stroke(&s.to_tiny_skia(), 4.0 * scale.max(1.))
                        .ok_or_else(|| format!("{id}: invalid stroke"))?;
                    shapes.push(
                        shape(&outline, t, s.paint(), s.opacity().get(), budget)
                            .map_err(|e| format!("{id}: {e}"))?,
                    );
                }
                if shapes.is_empty()
                    || id.is_empty()
                    || out.insert(id.to_owned(), json!(shapes)).is_some()
                {
                    return Err(format!("{id}: missing paint or invalid id"));
                }
            }
            _ => return Err("unsupported node".into()),
        }
    }
    Ok(())
}

fn main() -> Result<(), String> {
    let mut input = String::new();
    io::stdin()
        .take(2_097_153)
        .read_to_string(&mut input)
        .map_err(|e| e.to_string())?;
    if input.len() > 2_097_152 {
        return Err("oversized input".into());
    }
    let doc = usvg::roxmltree::Document::parse(&input).map_err(|e| e.to_string())?;
    // The SVG specification allows rendering valid path prefixes. A partial drawing is unsafe here.
    for el in doc.descendants().filter(|e| e.is_element()) {
        if let Some(data) = el.attribute("d") {
            for segment in svgtypes::PathParser::from(data) {
                segment.map_err(|e| format!("invalid path: {e}"))?;
            }
        }
        if let Some(data) = el.attribute("transform") {
            data.parse::<svgtypes::Transform>()
                .map_err(|e| format!("invalid transform: {e}"))?;
        }
    }
    let resolvers = usvg::Resolvers {
        image_href: usvg::ImageHrefResolver {
            resolve_data: Box::new(|_, _, _, _| None),
            resolve_string: Box::new(|_, _, _| None),
        },
    };
    let tree = usvg::Tree::from_xmltree(&doc, &Default::default(), &resolvers)
        .map_err(|e| e.to_string())?;
    let mut out = Map::new();
    collect(tree.root(), &mut out, &mut 65536)?;
    println!("{}", Value::Object(out));
    Ok(())
}
