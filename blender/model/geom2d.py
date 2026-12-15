"""Plane geometry of the house model (pure Python, no bpy): polygons of rooms and outlines.

Polygons are lists of ``(x, y)`` corners, counter-clockwise, closed implicitly (last -> first),
with straight edges. Used by polygon rooms (docs/FREE_FORM.md), their walls, the roof outline
and the edits that split / merge rooms.
"""

from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Point = Tuple[float, float]
EPS = 1e-6


def area(poly: Sequence[Point]) -> float:
    """Signed area (> 0 counter-clockwise)."""
    s = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def centroid(poly: Sequence[Point]) -> Point:
    a = area(poly)
    if abs(a) < 1e-12:
        xs, ys = zip(*poly)
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        k = x0 * y1 - x1 * y0
        cx += (x0 + x1) * k
        cy += (y0 + y1) * k
    return (cx / (6.0 * a), cy / (6.0 * a))


def bounds(poly: Sequence[Point]) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (min(xs), min(ys), max(xs), max(ys))


def ccw(poly: Sequence[Point]) -> List[Point]:
    pts = [(float(x), float(y)) for x, y in poly]
    return pts if area(pts) >= 0 else pts[::-1]


def cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def simplify(poly: Sequence[Point], eps: float = 1e-6) -> List[Point]:
    """Drop repeated points and the middle point of collinear runs."""
    pts = [(float(x), float(y)) for x, y in poly]
    changed = True
    while changed and len(pts) >= 3:
        changed = False
        out: List[Point] = []
        n = len(pts)
        for i in range(n):
            prev, cur, nxt = pts[i - 1], pts[i], pts[(i + 1) % n]
            if math.dist(prev, cur) <= eps:
                changed = True
                continue
            if abs(cross(prev, cur, nxt)) <= eps * max(1.0, math.dist(prev, nxt)) \
                    and (cur[0] - prev[0]) * (nxt[0] - cur[0]) + (cur[1] - prev[1]) * (nxt[1] - cur[1]) >= 0:
                changed = True
                continue
            out.append(cur)
        pts = out
    return pts


def is_rectangle(poly: Sequence[Point], eps: float = 1e-6) -> bool:
    """An axis-aligned rectangle (4 corners, every edge horizontal or vertical)."""
    if len(poly) != 4:
        return False
    for i in range(4):
        a, b = poly[i], poly[(i + 1) % 4]
        if abs(a[0] - b[0]) > eps and abs(a[1] - b[1]) > eps:
            return False
    return True


def rectangle(x0: float, y0: float, x1: float, y1: float) -> List[Point]:
    """The corners of a box, counter-clockwise from the south-west one."""
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _segments_cross(a: Point, b: Point, c: Point, d: Point, eps: float = 1e-9) -> bool:
    """Do segments ab and cd cross at a point inside both (not touching at the ends)?"""
    d1, d2 = cross(c, d, a), cross(c, d, b)
    d3, d4 = cross(a, b, c), cross(a, b, d)
    return ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and \
           ((d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps))


def self_intersects(poly: Sequence[Point]) -> bool:
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or j == (i + 1) % n:
                continue
            if _segments_cross(a, b, poly[j], poly[(j + 1) % n]):
                return True
    # a vertex lying on a non-adjacent edge (a pinch)
    for i in range(n):
        p = poly[i]
        for j in range(n):
            if j == i or (j + 1) % n == i:
                continue
            if on_segment(p, poly[j], poly[(j + 1) % n], 1e-7):
                return True
    return False


def on_segment(p: Point, a: Point, b: Point, eps: float = 1e-6) -> bool:
    length = math.dist(a, b)
    if length < 1e-12:
        return math.dist(p, a) <= eps
    if abs(cross(a, b, p)) / length > eps:
        return False
    t = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / (length * length)
    return -eps / length <= t <= 1 + eps / length


def contains(poly: Sequence[Point], p: Point, margin: float = 0.0) -> bool:
    """Is ``p`` strictly inside (or within ``margin`` of) the polygon?"""
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if xi > x:
                inside = not inside
    if inside or margin <= 0:
        return inside
    return distance_to_boundary(poly, p) < margin


def distance_to_boundary(poly: Sequence[Point], p: Point) -> float:
    best = math.inf
    n = len(poly)
    for i in range(n):
        best = min(best, point_segment_distance(p, poly[i], poly[(i + 1) % n]))
    return best


def point_segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 < 1e-18:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


# ---------------------------------------------------------------------------
# triangles and overlaps
# ---------------------------------------------------------------------------


def triangulate(poly: Sequence[Point]) -> List[Tuple[Point, Point, Point]]:
    """Ear clipping of a simple counter-clockwise polygon."""
    pts = list(poly)
    idx = list(range(len(pts)))
    tris: List[Tuple[Point, Point, Point]] = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        n = len(idx)
        for k in range(n):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % n]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if cross(a, b, c) <= 1e-12:
                continue  # reflex or flat corner
            if any(_in_triangle(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((a, b, c))
            idx.pop(k)
            break
        else:  # degenerate: take any corner
            i0, i1, i2 = idx[-1], idx[0], idx[1]
            tris.append((pts[i0], pts[i1], pts[i2]))
            idx.pop(0)
    if len(idx) == 3:
        tris.append((pts[idx[0]], pts[idx[1]], pts[idx[2]]))
    return [t for t in tris if abs(cross(*t)) > 1e-12]


def _in_triangle(p: Point, a: Point, b: Point, c: Point) -> bool:
    return cross(a, b, p) > 1e-12 and cross(b, c, p) > 1e-12 and cross(c, a, p) > 1e-12


def _clip_convex(subject: List[Point], clip: Sequence[Point]) -> List[Point]:
    """Sutherland-Hodgman: ``subject`` clipped by the convex CCW polygon ``clip``."""
    out = list(subject)
    n = len(clip)
    for i in range(n):
        a, b = clip[i], clip[(i + 1) % n]
        if not out:
            break
        inp, out = out, []
        for j in range(len(inp)):
            p, q = inp[j - 1], inp[j]
            pin, qin = cross(a, b, p) >= -1e-12, cross(a, b, q) >= -1e-12
            if qin:
                if not pin:
                    out.append(_intersect(p, q, a, b))
                out.append(q)
            elif pin:
                out.append(_intersect(p, q, a, b))
    return out


def _intersect(p: Point, q: Point, a: Point, b: Point) -> Point:
    d1 = cross(a, b, p)
    d2 = cross(a, b, q)
    t = d1 / (d1 - d2) if abs(d1 - d2) > 1e-18 else 0.0
    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)


def overlap_area(a: Sequence[Point], b: Sequence[Point]) -> float:
    """Area of the intersection of two simple polygons (triangles x triangles)."""
    ba, bb = bounds(a), bounds(b)
    if min(ba[2], bb[2]) - max(ba[0], bb[0]) <= EPS or min(ba[3], bb[3]) - max(ba[1], bb[1]) <= EPS:
        return 0.0
    total = 0.0
    tb = triangulate(ccw(b))
    for ta in triangulate(ccw(a)):
        for t in tb:
            clipped = _clip_convex(list(ta), t)
            if len(clipped) >= 3:
                total += abs(area(clipped))
    return total


# ---------------------------------------------------------------------------
# union of rooms that share edges (outline, merge) and split by a chord
# ---------------------------------------------------------------------------


def _key(p: Point, nd: int = 5) -> Tuple[float, float]:
    return (round(p[0], nd), round(p[1], nd))


def outline(polys: Iterable[Sequence[Point]]) -> List[List[Point]]:
    """The boundary loops of the union of polygons that do not overlap (they may share edges).

    Every edge is split at the corners of the other polygons lying on it; an edge and its
    reverse cancel (a shared wall); the edges left are chained into loops. The outer loop is
    counter-clockwise, holes clockwise; loops are returned largest first.
    """
    polys = [ccw(p) for p in polys]
    corners = [q for p in polys for q in p]
    edges: Dict[Tuple[Tuple[float, float], Tuple[float, float]], int] = {}
    for p in polys:
        n = len(p)
        for i in range(n):
            a, b = p[i], p[(i + 1) % n]
            cuts = sorted({_param(a, b, c) for c in corners if on_segment(c, a, b, 1e-6)} | {0.0, 1.0})
            pts = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in cuts]
            for u, v in zip(pts, pts[1:]):
                ku, kv = _key(u), _key(v)
                if ku == kv:
                    continue
                if edges.get((kv, ku), 0) > 0:
                    edges[(kv, ku)] -= 1
                else:
                    edges[(ku, kv)] = edges.get((ku, kv), 0) + 1
    nxt: Dict[Tuple[float, float], List[Tuple[float, float]]] = {}
    for (u, v), count in edges.items():
        for _ in range(count):
            nxt.setdefault(u, []).append(v)
    loops: List[List[Point]] = []
    while any(nxt.values()):
        start = next(k for k, v in nxt.items() if v)
        loop = [start]
        cur = nxt[start].pop()
        guard = 0
        while cur != start and guard < 100000:
            guard += 1
            loop.append(cur)
            options = nxt.get(cur) or []
            if not options:
                break
            if len(options) > 1:  # two loops touch at a corner: take the sharpest left turn
                prev = loop[-2]
                options.sort(key=lambda w: _turn(prev, cur, w))
            cur = options.pop(0) if len(options) > 1 else options.pop()
        loop = simplify(loop)
        if len(loop) >= 3:
            loops.append(loop)
    loops.sort(key=lambda lp: -abs(area(lp)))
    return loops


def _turn(a: Point, b: Point, c: Point) -> float:
    """Angle of the turn a->b->c, smallest for the sharpest right turn (keeps loops apart)."""
    t1 = math.atan2(b[1] - a[1], b[0] - a[0])
    t2 = math.atan2(c[1] - b[1], c[0] - b[0])
    d = (t2 - t1 + math.pi) % (2 * math.pi) - math.pi
    return d


def _param(a: Point, b: Point, c: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    return max(0.0, min(1.0, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy) / l2)) if l2 > 0 else 0.0


def split(poly: Sequence[Point], a: Point, b: Point) -> Optional[Tuple[List[Point], List[Point]]]:
    """Cut a simple polygon along the straight line through ``a`` and ``b``.

    The line must cross the polygon exactly twice (a chord: a convex room, or a cut that goes
    straight through a non-convex one). Returns the two parts (counter-clockwise), the left
    part of a -> b first, or None.
    """
    poly = ccw(poly)
    n = len(poly)
    hits = []  # (edge index, point, t along the line)
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return None
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        d1, d2 = cross(a, b, p) / length, cross(a, b, q) / length
        if abs(d1) < 1e-7 and abs(d2) < 1e-7:
            return None  # along an edge: not a cut
        if abs(d1) < 1e-7:
            hit = p
        elif (d1 > 0) != (d2 > 0) and abs(d2) >= 1e-7:
            t = d1 / (d1 - d2)
            hit = (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
        else:
            continue
        s = ((hit[0] - a[0]) * dx + (hit[1] - a[1]) * dy) / length
        hits.append((i, hit, s))
    # a corner on the line is found twice (end of one edge, start of the next): keep one
    uniq = []
    for h in hits:
        if not any(math.dist(h[1], u[1]) < 1e-7 for u in uniq):
            uniq.append(h)
    if len(uniq) != 2:
        return None
    (i, p1, _), (j, p2, _) = sorted(uniq, key=lambda h: h[0])

    def walk(start_edge, start_pt, end_edge, end_pt):
        out = [start_pt]
        k = (start_edge + 1) % n
        while True:
            out.append(poly[k])
            if k == end_edge:
                break
            k = (k + 1) % n
        out.append(end_pt)
        return simplify(out)

    first = walk(i, p1, j, p2)
    second = walk(j, p2, i, p1)
    if len(first) < 3 or len(second) < 3 or abs(area(first)) < 1e-9 or abs(area(second)) < 1e-9:
        return None
    first, second = ccw(first), ccw(second)
    # the part on the left of a -> b first
    if cross(a, b, centroid(first)) < 0:
        first, second = second, first
    return first, second
