"""Roofs over any plan (PR #22 review point 6, docs/FREE_FORM.md): pure Python, no bpy.

The roof of a house is computed once here and used by Blender (blender/geometry/roof.py), the
3D view of the web page (the MCP server sends the faces) and the physics envelope:

* the **outline** of the house: the union of the rooms of its largest floor (edge cancellation);
* its **straight skeleton** (:func:`skeleton`): the outline's edges move inwards at the same
  speed; where they meet are the hips, valleys and ridges of a roof whose planes all have the
  roof pitch (every face belongs to one edge of the outline);
* the roof ``type``: ``hip`` = the skeleton faces; ``gable`` = on a plain rectangle the gable roof
  of always (:attr:`RoofGeometry.legacy`: Blender keeps building it the old way), on any other
  plan the skeleton with the end triangle of every wing (an edge between two convex corners)
  turned into a vertical gable by running its ridge out to the wall; ``flat`` = one slab over
  the outline.

Heights: the skeleton time ``t`` (metres inwards from the wall line) gives ``z = eave + t * tan
(pitch)`` where ``eave`` is the top of the walls; the eaves are the outline pushed out by the
overhang (``t = -overhang``), so they hang ``overhang * tan(pitch)`` below the wall top, like the
old gable roof.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from . import geom2d

Point = Tuple[float, float]
P3 = Tuple[float, float, float]
TYPES = ("gable", "hip", "flat")
_EPS = 1e-7


# ---------------------------------------------------------------------------
# the straight skeleton (wavefront: edge events, split events, collapses)
# ---------------------------------------------------------------------------


@dataclass
class Skeleton:
    """Nodes ``(x, y, t)``; arcs ``(a, b, edges)`` (node ids, the outline edges whose faces they
    bound); ``faces[i]`` = node ids around the face of edge i, starting with the edge's start
    corner and its end corner; ``corners[i]`` = node id of corner i; ``speed[i]`` = the velocity of
    corner i (the outline pushed out by d moves corner i by -speed[i] * d)."""

    polygon: List[Point]
    nodes: List[P3] = field(default_factory=list)
    arcs: List[Tuple[int, int, FrozenSet[int]]] = field(default_factory=list)
    faces: List[List[int]] = field(default_factory=list)
    corners: List[int] = field(default_factory=list)
    speed: List[Point] = field(default_factory=list)


class _V:
    __slots__ = ("x", "y", "t", "vx", "vy", "ein", "eout", "node")

    def __init__(self, x, y, t, ein, eout, node, sk):
        self.x, self.y, self.t, self.ein, self.eout, self.node = x, y, t, ein, eout, node
        self.vx, self.vy = sk._velocity(ein, eout)

    def at(self, t):
        return (self.x + self.vx * (t - self.t), self.y + self.vy * (t - self.t))


class _Builder:
    def __init__(self, polygon: Sequence[Point]):
        self.poly = [tuple(map(float, p)) for p in polygon]
        n = len(self.poly)
        self.d, self.n = [], []
        for i in range(n):
            a, b = self.poly[i], self.poly[(i + 1) % n]
            length = math.dist(a, b)
            dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
            self.d.append((dx, dy))
            self.n.append((-dy, dx))  # inwards (the polygon is counter-clockwise)
        self.sk = Skeleton(polygon=list(self.poly))

    # -- nodes and arcs ------------------------------------------------------------------------
    def node(self, x, y, t) -> int:
        for i, (nx, ny, nt) in enumerate(self.sk.nodes):
            if abs(nx - x) < 1e-6 and abs(ny - y) < 1e-6 and abs(nt - t) < 1e-6:
                return i
        self.sk.nodes.append((x, y, t))
        return len(self.sk.nodes) - 1

    def arc(self, a, b, edges) -> None:
        if a != b:
            self.sk.arcs.append((a, b, frozenset(edges)))

    def _velocity(self, ein, eout):
        na, nb = self.n[ein], self.n[eout]
        det = na[0] * nb[1] - na[1] * nb[0]
        if abs(det) < 1e-9:
            if na[0] * nb[0] + na[1] * nb[1] > 0:  # collinear: straight on
                return na
            return (0.0, 0.0)  # antiparallel: a spike (removed by the cleanup)
        return ((nb[1] - na[1]) / det, (na[0] - nb[0]) / det)

    def vertex(self, x, y, t, ein, eout, node) -> _V:
        return _V(x, y, t, ein, eout, node, self)

    def spike(self, v: _V) -> bool:
        na, nb = self.n[v.ein], self.n[v.eout]
        return abs(na[0] * nb[1] - na[1] * nb[0]) < 1e-9 and na[0] * nb[0] + na[1] * nb[1] < 0

    def reflex(self, v: _V) -> bool:
        da, db = self.d[v.ein], self.d[v.eout]
        return da[0] * db[1] - da[1] * db[0] < -1e-9

    # -- the wavefront -------------------------------------------------------------------------
    def run(self) -> Skeleton:
        n = len(self.poly)
        lav = []
        for i in range(n):
            x, y = self.poly[i]
            node = self.node(x, y, 0.0)
            self.sk.corners.append(node)
            v = self.vertex(x, y, 0.0, (i - 1) % n, i, node)
            self.sk.speed.append((v.vx, v.vy))
            lav.append(v)
        lavs = [lav]
        now = 0.0
        for _ in range(20 * n + 50):
            lavs = [c for lav in lavs for c in self.cleanup(lav, now)]
            if not lavs:
                break
            event = self.next_event(lavs, now)
            if event is None:  # nothing left to happen: close what remains
                for lav in lavs:
                    self.finish(lav, now)
                lavs = []
                break
            now = max(now, event[0])
            lavs = self.apply(event, lavs)
        for lav in lavs:
            self.finish(lav, now)
        self.faces()
        return self.sk

    def next_event(self, lavs, now):
        best = None
        for li, lav in enumerate(lavs):
            m = len(lav)
            for k in range(m):
                u, w = lav[k], lav[(k + 1) % m]
                # edge event: u and w (the ends of edge u.eout) meet
                d = self.d[u.eout]
                pu, pw = u.at(now), w.at(now)
                length = (pw[0] - pu[0]) * d[0] + (pw[1] - pu[1]) * d[1]
                rate = (w.vx - u.vx) * d[0] + (w.vy - u.vy) * d[1]
                if rate < -1e-12:
                    t = now + max(0.0, length) / -rate
                    if best is None or t < best[0] - 1e-9:
                        best = (t, "edge", li, k)
            for k, r in enumerate(lav):
                if not self.reflex(r):
                    continue
                pr = r.at(now)
                for j in range(m):
                    s, s2 = lav[j], lav[(j + 1) % m]
                    e = s.eout
                    if s is r or s2 is r:
                        continue
                    ne = self.n[e]
                    ps = s.at(now)
                    dist = (pr[0] - ps[0]) * ne[0] + (pr[1] - ps[1]) * ne[1]
                    closing = 1.0 - (r.vx * ne[0] + r.vy * ne[1])
                    if dist < -1e-9 or closing <= 1e-12:
                        continue
                    tau = max(0.0, dist) / closing
                    t = now + tau
                    p = r.at(t)
                    a, b = s.at(t), s2.at(t)
                    de = self.d[e]
                    if (p[0] - a[0]) * de[0] + (p[1] - a[1]) * de[1] < -1e-7:
                        continue
                    if (p[0] - b[0]) * de[0] + (p[1] - b[1]) * de[1] > 1e-7:
                        continue
                    if best is None or t < best[0] - 1e-9:
                        best = (t, "split", li, k, j)
        return best

    def apply(self, event, lavs):
        t, kind, li = event[0], event[1], event[2]
        lav = lavs[li]
        rest = lavs[:li] + lavs[li + 1:]
        m = len(lav)
        if kind == "edge":
            k = event[3]
            u, w = lav[k], lav[(k + 1) % m]
            pu, pw = u.at(t), w.at(t)
            x, y = (pu[0] + pw[0]) / 2.0, (pu[1] + pw[1]) / 2.0
            node = self.node(x, y, t)
            self.arc(u.node, node, (u.ein, u.eout))
            self.arc(w.node, node, (w.ein, w.eout))
            merged = self.vertex(x, y, t, u.ein, w.eout, node)
            if (k + 1) % m == 0:
                new = [merged] + lav[1:k]
            else:
                new = lav[:k] + [merged] + lav[k + 2:]
            return rest + [new]
        k, j = event[3], event[4]
        r = lav[k]
        x, y = r.at(t)
        node = self.node(x, y, t)
        self.arc(r.node, node, (r.ein, r.eout))
        s = lav[j]
        e = s.eout
        a = self.vertex(x, y, t, r.ein, e, node)  # continues along e towards s2
        b = self.vertex(x, y, t, e, r.eout, node)  # comes from s along e
        # part A: a, s2 ... (the vertex before r); part B: b, (the vertex after r) ... s
        order = lav[k + 1:] + lav[:k]  # every vertex but r, starting after r
        js = order.index(s)
        part_b = [b] + order[:js + 1]
        part_a = [a] + order[js + 1:]
        return rest + [part_a, part_b]

    def cleanup(self, lav, now):
        """Merge vertices that met, take away spikes (a collapsed sliver), close collapsed loops."""
        changed = True
        while changed and len(lav) > 2:
            changed = False
            m = len(lav)
            for k in range(m):
                u, w = lav[k], lav[(k + 1) % m]
                pu, pw = u.at(now), w.at(now)
                if math.dist(pu, pw) < 1e-6:
                    x, y = (pu[0] + pw[0]) / 2, (pu[1] + pw[1]) / 2
                    node = self.node(x, y, now)
                    self.arc(u.node, node, (u.ein, u.eout))
                    self.arc(w.node, node, (w.ein, w.eout))
                    merged = self.vertex(x, y, now, u.ein, w.eout, node)
                    lav = ([merged] + lav[1:k]) if (k + 1) % m == 0 else (lav[:k] + [merged] + lav[k + 2:])
                    changed = True
                    break
            if changed:
                continue
            m = len(lav)
            for k in range(m):
                v = lav[k]
                if not self.spike(v):
                    continue
                prev, nxt = lav[k - 1], lav[(k + 1) % m]
                pv, pp, pn = v.at(now), prev.at(now), nxt.at(now)
                dp, dn = math.dist(pv, pp), math.dist(pv, pn)
                tip = self.node(pv[0], pv[1], now)
                self.arc(v.node, tip, (v.ein, v.eout))
                near, far = (prev, nxt) if dp <= dn else (nxt, prev)
                pnear = near.at(now)
                end = self.node(pnear[0], pnear[1], now)
                self.arc(tip, end, (v.ein, v.eout))  # the ridge of the sliver
                self.arc(near.node, end, (near.ein, near.eout))
                if near is prev:  # prev now runs on along v.eout
                    nv = self.vertex(pnear[0], pnear[1], now, prev.ein, v.eout, end)
                    i_prev = (k - 1) % m
                    lav = [x for i, x in enumerate(lav) if i not in (k,)]
                    lav[lav.index(prev)] = nv
                else:  # next now comes along v.ein
                    nv = self.vertex(pnear[0], pnear[1], now, v.ein, nxt.eout, end)
                    lav = [x for i, x in enumerate(lav) if i not in (k,)]
                    lav[lav.index(nxt)] = nv
                changed = True
                break
        if len(lav) <= 2 or abs(geom2d.area([v.at(now) for v in lav])) < 1e-9:
            self.finish(lav, now)
            return []
        return [lav]

    def finish(self, lav, now):
        ends = []
        for v in lav:
            x, y = v.at(now)
            node = self.node(x, y, now)
            self.arc(v.node, node, (v.ein, v.eout))
            ends.append(node)
        for k, v in enumerate(lav):
            if len(lav) > 1:
                self.arc(ends[k], ends[(k + 1) % len(lav)], (v.eout,))

    def faces(self):
        n = len(self.poly)
        for i in range(n):
            adj: Dict[int, List[int]] = {}
            for a, b, edges in self.sk.arcs:
                if i in edges:
                    adj.setdefault(a, []).append(b)
                    adj.setdefault(b, []).append(a)
            start, goal = self.sk.corners[(i + 1) % n], self.sk.corners[i]
            # the face boundary: from the end corner of the edge up and back to its start
            prev = {start: None}
            queue = [start]
            while queue and goal not in prev:
                cur = queue.pop(0)
                for nb in adj.get(cur, []):
                    if nb not in prev and not (cur == start and nb == goal and len(adj.get(start, [])) > 1):
                        prev[nb] = cur
                        queue.append(nb)
            path = []
            if goal in prev:
                cur = goal
                while cur is not None:
                    path.append(cur)
                    cur = prev[cur]
                path.reverse()  # start ... goal
            self.sk.faces.append([self.sk.corners[i]] + path[:-1] if path else
                                 [self.sk.corners[i], self.sk.corners[(i + 1) % n]])


def skeleton(polygon: Sequence[Point]) -> Skeleton:
    """The straight skeleton of a simple counter-clockwise polygon."""
    poly = geom2d.simplify(geom2d.ccw(polygon))
    return _Builder(poly).run()


# ---------------------------------------------------------------------------
# the roof of a house
# ---------------------------------------------------------------------------


@dataclass
class Face:
    kind: str  # slope | gable | flat
    points: List[P3]
    edge: int = -1  # the outline edge it belongs to

    def to_dict(self) -> Dict:
        return {"kind": self.kind, "edge": self.edge,
                "points": [[round(x, 4), round(y, 4), round(z, 4)] for x, y, z in self.points]}

    @property
    def normal(self) -> Tuple[float, float, float]:
        n = [0.0, 0.0, 0.0]
        pts = self.points
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            n[0] += (a[1] - b[1]) * (a[2] + b[2])
            n[1] += (a[2] - b[2]) * (a[0] + b[0])
            n[2] += (a[0] - b[0]) * (a[1] + b[1])
        length = math.sqrt(sum(c * c for c in n)) or 1.0
        return (n[0] / length, n[1] / length, n[2] / length)

    @property
    def area(self) -> float:
        nx, ny, nz = self.normal
        pts = self.points
        s = [0.0, 0.0, 0.0]
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            s[0] += a[1] * b[2] - a[2] * b[1]
            s[1] += a[2] * b[0] - a[0] * b[2]
            s[2] += a[0] * b[1] - a[1] * b[0]
        return abs(s[0] * nx + s[1] * ny + s[2] * nz) / 2.0


@dataclass
class RoofGeometry:
    type: str
    outline: List[Point]
    eave: float  # z of the top of the walls
    faces: List[Face] = field(default_factory=list)  # slopes (and the flat slab) + gables
    ridges: List[Tuple[P3, P3]] = field(default_factory=list)  # ridges, hips, valleys
    legacy: bool = False  # the gable roof of a rectangle: built by the old code
    top: float = 0.0  # highest z
    pitch: float = 0.0

    def to_dict(self) -> Dict:
        return {"type": self.type, "legacy": self.legacy, "eave": round(self.eave, 4),
                "pitch": round(self.pitch, 4),
                "top": round(self.top, 4),
                "outline": [[round(x, 4), round(y, 4)] for x, y in self.outline],
                "faces": [f.to_dict() for f in self.faces],
                "ridges": [[[round(c, 4) for c in a], [round(c, 4) for c in b]] for a, b in self.ridges]}

    @property
    def slopes(self) -> List[Face]:
        return [f for f in self.faces if f.kind in ("slope", "flat")]

    @property
    def gables(self) -> List[Face]:
        return [f for f in self.faces if f.kind == "gable"]


def outline(house) -> List[Point]:
    """The outer loop of the union of the rooms of the largest floor (counter-clockwise)."""
    floors = [f for f in house.floors if f.rooms]
    if not floors:
        return geom2d.rectangle(0.0, 0.0, float(house.width), float(house.depth))
    big = max(floors, key=lambda f: (f.area, -f.level))
    loops = geom2d.outline([r.points for r in big.rooms])
    outer = [lp for lp in loops if geom2d.area(lp) > 0]
    return geom2d.simplify(outer[0]) if outer else geom2d.rectangle(*big.bounds())


def is_legacy(house, poly: Optional[List[Point]] = None) -> bool:
    """The gable roof of always: type gable over an outline that is a plain rectangle."""
    poly = poly if poly is not None else outline(house)
    return house.roof.type == "gable" and geom2d.is_rectangle(poly)


def geometry(house, overhang: Optional[float] = None) -> RoofGeometry:
    """The roof of ``house`` (``overhang`` None = the roof's; 0 = cut at the wall line, for the
    physics)."""
    roof = house.roof
    poly = outline(house)
    eave = float(house.total_height)
    ov = float(roof.overhang) if overhang is None else float(overhang)
    tan = math.tan(math.radians(float(roof.pitch)))
    geo = RoofGeometry(type=roof.type, outline=poly, eave=eave, pitch=float(roof.pitch))
    if roof.type == "flat":
        sk = skeleton(poly)
        pts = [(x - vx * ov, y - vy * ov, eave) for (x, y), (vx, vy) in zip(sk.polygon, sk.speed)]
        geo.faces.append(Face("flat", pts))
        geo.top = eave + float(roof.thickness)
        return geo
    if is_legacy(house, poly):
        geo.legacy = True
        _legacy_gable(house, geo, ov, tan)
        return geo
    sk = skeleton(poly)
    pos = {i: (x, y, eave + t * tan) for i, (x, y, t) in enumerate(sk.nodes)}
    n = len(sk.polygon)
    eaves = {i: (sk.polygon[i][0] - sk.speed[i][0] * ov, sk.polygon[i][1] - sk.speed[i][1] * ov,
                 eave - ov * tan) for i in range(n)}
    corner_of = {sk.corners[i]: i for i in range(n)}
    gabled: Dict[int, int] = {}  # face edge -> its apex node turned into a gable
    if roof.type == "gable":
        gabled = _gable_ends(sk, pos, ov)
    for i, face in enumerate(sk.faces):
        if i in gabled:
            a, b = sk.polygon[i], sk.polygon[(i + 1) % n]
            apex = gabled[i]
            gx, gy, gz = pos[("wall", apex)]
            geo.faces.append(Face("gable", [(a[0], a[1], eave), (b[0], b[1], eave), (gx, gy, gz)], i))
            continue
        pts = []
        for node in face:
            if node in corner_of:
                pts.append(eaves[corner_of[node]])
            else:
                pts.append(pos[node])
        geo.faces.append(Face("slope", _dedupe(pts), i))
    seen = set()
    for a, b, edges in sk.arcs:
        if a in corner_of or b in corner_of or a == b:
            continue
        key = (min(a, b), max(a, b))
        if key in seen:
            continue
        seen.add(key)
        geo.ridges.append((pos[a], pos[b]))
    geo.faces = [f for f in geo.faces if len(f.points) >= 3]
    geo.top = max(p[2] for f in geo.faces for p in f.points) + float(roof.thickness)
    return geo


def _dedupe(pts: List[P3]) -> List[P3]:
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 1e-6:
            out.append(p)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= 1e-6:
        out.pop()
    return out


def _gable_ends(sk: Skeleton, pos: Dict, ov: float) -> Dict[int, int]:
    """The faces that become gables: a triangle (edge + one apex) between two convex corners whose
    apex is the end of one ridge. The apex moves along the ridge to above the wall (``pos[("wall",
    apex)]``, the top of the gable) and on by the overhang (``pos[apex]``, the end of the rake)."""
    n = len(sk.polygon)
    degree: Dict[int, List[int]] = {}
    for a, b, _ in sk.arcs:
        degree.setdefault(a, []).append(b)
        degree.setdefault(b, []).append(a)
    corners = set(sk.corners)
    out = {}
    for i, face in enumerate(sk.faces):
        if len(face) != 3:
            continue
        apex = face[2]
        a, b = sk.polygon[i], sk.polygon[(i + 1) % n]
        pa, pb, pn = sk.polygon[i - 1], sk.polygon[(i + 2) % n], None
        if geom2d.cross(pa, a, b) <= 0 or geom2d.cross(a, b, pb) <= 0:
            continue  # a reflex corner: not the end of a wing
        others = [x for x in set(degree.get(apex, [])) if x not in corners]
        if len(others) != 1 or apex in out.values():
            continue
        ridge = others[0]
        ax, ay, az = pos[apex]
        rx, ry, rz = pos[ridge]
        dx, dy = ax - rx, ay - ry
        # where the ridge line meets the wall line a-b
        ex, ey = b[0] - a[0], b[1] - a[1]
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        s = ((a[0] - rx) * ey - (a[1] - ry) * ex) / den
        gx, gy = rx + dx * s, ry + dy * s
        u = ((gx - a[0]) * ex + (gy - a[1]) * ey) / (ex * ex + ey * ey)
        if not 0.02 < u < 0.98 or s < 1.0 - 1e-9:
            continue
        gz = rz + (az - rz) * s
        length = math.hypot(dx, dy) or 1.0
        reach = ov / max(1e-9, abs((dx * -ey + dy * ex) / (length * math.hypot(ex, ey))))
        pos[("wall", apex)] = (gx, gy, gz)
        pos[apex] = (gx + dx / length * reach, gy + dy / length * reach,
                     gz + (az - rz) / length * reach)
        out[i] = apex
    return out


def _legacy_gable(house, geo: RoofGeometry, ov: float, tan: float) -> None:
    """The faces of the old gable roof over the rectangle (blender/model/house.py Roof), so the web
    view and the studies read every roof the same way; Blender keeps its own builder."""
    roof = house.roof
    x0, y0, x1, y1 = geom2d.bounds(geo.outline)
    width, depth = x1 - x0, y1 - y0
    axis = roof.resolved_ridge_axis(width, depth)
    span = depth if axis == "x" else width
    eave = geo.eave
    ridge = eave + span / 2.0 * tan
    low = eave - ov * tan
    if axis == "x":
        cm = (y0 + y1) / 2.0
        a0, a1 = x0 - ov, x1 + ov
        geo.faces.append(Face("slope", [(a0, y0 - ov, low), (a1, y0 - ov, low), (a1, cm, ridge), (a0, cm, ridge)], 0))
        geo.faces.append(Face("slope", [(a1, y1 + ov, low), (a0, y1 + ov, low), (a0, cm, ridge), (a1, cm, ridge)], 2))
        geo.faces.append(Face("gable", [(x1, y0, eave), (x1, y1, eave), (x1, cm, ridge)], 1))
        geo.faces.append(Face("gable", [(x0, y1, eave), (x0, y0, eave), (x0, cm, ridge)], 3))
        geo.ridges.append(((a0, cm, ridge), (a1, cm, ridge)))
    else:
        cm = (x0 + x1) / 2.0
        a0, a1 = y0 - ov, y1 + ov
        geo.faces.append(Face("slope", [(x1 + ov, a0, low), (x1 + ov, a1, low), (cm, a1, ridge), (cm, a0, ridge)], 1))
        geo.faces.append(Face("slope", [(x0 - ov, a1, low), (x0 - ov, a0, low), (cm, a0, ridge), (cm, a1, ridge)], 3))
        geo.faces.append(Face("gable", [(x0, y0, eave), (x1, y0, eave), (cm, y0, ridge)], 0))
        geo.faces.append(Face("gable", [(x1, y1, eave), (x0, y1, eave), (cm, y1, ridge)], 2))
        geo.ridges.append(((cm, a0, ridge), (cm, a1, ridge)))
    geo.top = ridge + float(roof.thickness)
