"""Window / crossing tests on projected polylines (pure python, no GUI)."""


def seg_hits_rect(a, b, r):
    """Liang-Barsky clip: does segment a-b touch rectangle r=(x0,y0,x1,y1)?"""
    x0, y0, x1, y1 = r
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                t0 = max(t0, t)
            else:
                if t < t0:
                    return False
                t1 = min(t1, t)
    return True


def inside(pt, r):
    return r[0] <= pt[0] <= r[2] and r[1] <= pt[1] <= r[3]


def polyline_in_window(poly, r):
    return all(inside(p, r) for p in poly)


def polyline_crosses(poly, r):
    if len(poly) == 1:
        return inside(poly[0], r)
    return any(seg_hits_rect(poly[i], poly[i + 1], r) for i in range(len(poly) - 1))


def select(polys_by_name, rect, crossing):
    """polys_by_name: name -> list of polylines. Window needs every polyline inside."""
    hit = []
    for name, polys in polys_by_name.items():
        if not polys:
            continue
        if crossing:
            ok = any(polyline_crosses(p, rect) for p in polys)
        else:
            ok = all(polyline_in_window(p, rect) for p in polys)
        if ok:
            hit.append(name)
    return hit


def norm_rect(p0, p1):
    return (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
