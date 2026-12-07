import bpy
import bmesh
import math
import random
import time
from mathutils import Vector, Matrix, Euler, noise
from mathutils.bvhtree import BVHTree

# 21_detail_e1b.py - Pump & Smash: Ebene 1, Reihe y=-8: Eisgeist (x=20), Schattendrache (Boss, x=25), Schmiedegolem (Boss, x=30).
# Pipeline wie 20_detail_e1a.py (eigenstaendig, Helfer hineinkopiert). Je Monster alle Phasen
# (shape -> detail -> paint -> low -> bake -> final). Gebaut werden die Monster von scene["e1b_idx"] bis (exklusiv)
# scene["e1b_stop"] (Standard: eins); danach idx = stop. Index: 0 Eisgeist, 1 Schattendrache, 2 Schmiedegolem.
# scene["e1b_preview"] = 1 rendert zusaetzlich die Vorschau (alle drei nebeneinander, Troll-Kamera/Licht).
# Nichts ausserhalb COL_DetailTest wird veraendert.

TEX = 1024
LOW_TARGET = 12000
SC = bpy.context.scene
T0 = time.time()
bpy.ops.wm.save_mainfile()
_a = bpy.context.active_object
if _a is not None and _a.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")


# ---------------------------------------------------------------- helpers
def get_col():
    c = bpy.data.collections.get("COL_DetailTest")
    if c is None:
        c = bpy.data.collections.new("COL_DetailTest")
        bpy.data.collections["COL_PumpSmash"].children.link(c)
    return c


COL = get_col()


def OB(name):
    return bpy.data.objects[name]


def sel(ob):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def tris(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def new_obj(name, me, loc=(0.0, -8.0, 0.0)):
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    me.name = name
    ob = bpy.data.objects.new(name, me)
    COL.objects.link(ob)
    ob.location = loc
    return ob


def kill(name):
    ob = bpy.data.objects.get(name)
    if ob is not None:
        me = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)


def sstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def lerp3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def mul3(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def smooth_all(me):
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()


def ell(bm, c, r, rot=(0, 0, 0), seg=24):
    g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
    m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
    bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
    return g["verts"]


def box(bm, c, sz, rot=(0, 0, 0), bev=0.025):
    """Abgefaster Quader (Plattenpanzer). Gibt alle Vertices zurueck."""
    g = bmesh.ops.create_cube(bm, size=1.0)
    vs = g["verts"]
    fs0 = list({f for v in vs for f in v.link_faces})
    m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
    bmesh.ops.transform(bm, matrix=m, verts=vs)
    es = list({e for v in vs for e in v.link_edges})
    r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
    return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})


def tube(bm, pts, radii, nv=8):
    """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    t0 = (pts[1] - pts[0]).normalized()
    ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
    nrm = ref.cross(t0).normalized()
    rings, allv = [], []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        nrm = (nrm - t * nrm.dot(t)).normalized()
        bn = t.cross(nrm)
        r = radii[i]
        if r <= 1e-5:
            rings.append([bm.verts.new(p)])
        else:
            rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
        allv += rings[-1]
    fs = []
    for i in range(n - 1):
        a, b = rings[i], rings[i + 1]
        if len(a) == 1 and len(b) == 1:
            continue
        for j in range(nv):
            j2 = (j + 1) % nv
            try:
                if len(b) == 1:
                    fs.append(bm.faces.new((a[j], a[j2], b[0])))
                elif len(a) == 1:
                    fs.append(bm.faces.new((a[0], b[j2], b[j])))
                else:
                    fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
            except ValueError:
                pass
    for ring in (rings[0], rings[-1]):
        if len(ring) > 2:
            try:
                fs.append(bm.faces.new(ring))
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=fs)
    return allv


def prof(rs, t):
    if len(rs) == 1:
        return rs[0]
    x = t * (len(rs) - 1)
    i = min(int(x), len(rs) - 2)
    f = x - i
    f = f * f * (3 - 2 * f)
    return rs[i] * (1 - f) + rs[i + 1] * f


def seg(bm, p1, p2, rs, n=7, nv=12):
    a, b = Vector(p1), Vector(p2)
    return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)


def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
    a, b, c = Vector(p1), Vector(p2), Vector(p3)
    pts, rr = [], []
    for k in range(n):
        t = k / (n - 1.0)
        pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
        rr.append(prof(rs, t))
    return tube(bm, pts, rr, nv)


def surf(c, r, d):
    """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
    d = Vector(d).normalized()
    k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
    return Vector(c) + d / k


def band(bm, a, b, rs, t, hw, dr, nv=12):
    """Panzerring um ein seg() von a nach b bei Position t."""
    a, b = Vector(a), Vector(b)
    ax = (b - a).normalized()
    C = a + (b - a) * t
    r = prof(rs, t) + dr
    return seg(bm, C - ax * hw, C + ax * hw, [r, r], n=2, nv=nv)


def stud(bm, p, nrm, rr=0.05):
    p = Vector(p)
    nrm = Vector(nrm).normalized()
    return seg(bm, p - nrm * 0.012, p + nrm * 0.04, [rr, rr * 0.7], n=2, nv=6)


def make_put(bm, colored):
    cl = bm.verts.layers.float_color.get("Color") if colored else None
    gl = bm.verts.layers.float_color.get("Glow") if colored else None

    def put(vs, col, glow=(0.0, 0.0, 0.0)):
        if cl is None:
            return
        for v in vs:
            k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
            v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
            v[gl] = (glow[0], glow[1], glow[2], 1.0)

    return put


# ================================================================ EISGEIST (Frostwiedergaenger in zerfetzter Kapuzenrobe)
EG_HOOD = ((0.0, -0.12, 2.78), (0.52, 0.58, 0.62))
EG_SH = ((0.62, -0.05, 2.25), (0.45, 0.4, 0.32))


def eg_body(bm):
    curve3(bm, (0, 0.4, 0.55), (0, 0.45, 1.5), (0, -0.12, 2.45), [1.05, 0.95, 0.78, 0.62], n=14, nv=22)
    ell(bm, (0, 0.4, 0.8), (1.1, 1.05, 0.4), seg=28)
    for sx in (-1, 1):
        ell(bm, (sx * 0.62, -0.05, 2.25), EG_SH[1], seg=16)
        seg(bm, (sx * 0.65, -0.05, 2.2), (sx * 0.95, -0.65, 1.65), [0.26, 0.23, 0.18], n=6, nv=10)
        seg(bm, (sx * 0.95, -0.65, 1.65), (sx * 0.85, -1.25, 1.42), [0.18, 0.2, 0.27], n=6, nv=10)
    ell(bm, EG_HOOD[0], EG_HOOD[1], seg=28)
    curve3(bm, (0, -0.1, 3.2), (0, 0.4, 3.5), (0, 0.95, 3.15), [0.35, 0.25, 0.0], n=8, nv=12)
    rnd = random.Random(7)
    for k in range(18):   # zerfetzter Saum
        a = k * math.pi * 2 / 18.0 + rnd.random() * 0.2
        ca, sa = math.cos(a), math.sin(a)
        zend = 0.0 if k % 3 == 0 else 0.1 + rnd.random() * 0.5
        curve3(bm, (ca * 0.8, 0.4 + sa * 0.8, 1.0), (ca * 1.12, 0.5 + sa * 1.12, 0.55), (ca * 1.22, 0.75 + sa * 1.22, zend), [0.25, 0.15, 0.0], n=7, nv=8)
    for x, ln in ((-0.5, 1.9), (0.0, 2.3), (0.5, 2.0), (0.9, 1.5), (-0.95, 1.4)):   # Schleppe hinten
        curve3(bm, (x * 0.7, 0.9, 0.95), (x * 1.0, 1.5, 0.5), (x * 1.3, ln, 0.03), [0.3, 0.17, 0.0], n=8, nv=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def eg_big(p, nr):
    if p.y < -0.45:
        e = (p.x / 0.33) ** 2 + ((p.z - 2.7) / 0.4) ** 2
        if e < 1.0:
            return -0.34 * (1.0 - sstep(0.3, 1.0, e))
    return 0.0


def eg_disp(p, nr, O):
    ang = math.atan2(p.y - 0.4, p.x)
    low = 1.0 - sstep(1.9, 2.6, p.z)
    fold = math.sin(ang * 10.0 + 3.0 * noise.noise(p * 1.4 + O[0]))
    d = 0.04 * fold * (0.35 + 0.65 * low)
    d += 0.02 * math.sin(ang * 23.0 + 5.0 * noise.noise(p * 2.0 + O[1])) * low
    d += 0.014 * noise.fractal(Vector((p.x * 5.0, p.y * 5.0, p.z * 2.2)) + O[2], 0.55, 2.2, 4)
    fz = clamp(clamp(nr.z * 1.3 + 0.2) * 0.85 + 0.6 * noise.fractal(p * 2.2 + O[3], 0.5, 2.0, 3) - 0.1)
    dd, pts = noise.voronoi(p * 8.0 + O[4])
    fr = max(0.0, 1.0 - (dd[1] - dd[0]) / 0.07)
    d += 0.016 * fr * fz + 0.014 * fz * (0.5 + 0.5 * noise.noise(p * 15.0 + O[5]))
    tear = sstep(0.5, 0.7, noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 3)) * (1.0 - sstep(0.7, 1.3, p.z))
    d -= 0.045 * tear
    hole = 0.0
    if p.y < -0.3:
        hole = 1.0 - sstep(0.3, 1.2, (p.x / 0.33) ** 2 + ((p.z - 2.7) / 0.4) ** 2)
    d += 0.003 * noise.noise(p * 45.0 + O[7])
    return d, (fz, fr * fz, 0.5 + 0.5 * fold, hole, 1.0 - sstep(0.5, 1.1, p.z), tear)


def eg_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 2.0 + O[6], 0.5, 2.0, 3)
    base = lerp3((0.012, 0.02, 0.034), (0.045, 0.065, 0.095), t)
    base = mul3(base, 0.6 + 0.4 * m[2])
    base = lerp3(base, (0.14, 0.2, 0.28), clamp((m[0] - 0.4) * 1.2) * 0.7)
    base = lerp3(base, (0.4, 0.52, 0.62), clamp(m[1] * 1.2) * 0.5)
    base = lerp3(base, (0.02, 0.04, 0.07), m[4] * 0.5)
    base = lerp3(base, (0.002, 0.003, 0.006), clamp(m[3] * 1.5))
    base = mul3(base, 1.0 - 0.6 * m[5])
    glow = mul3((0.06, 0.22, 0.4), 0.5 * m[4] * m[5] + 0.7 * m[1])
    return base, glow


def crystal(bm, put, p, d, ln, r, col, glow):
    d = Vector(d).normalized()
    p = Vector(p)
    put(tube(bm, [p, p + d * ln * 0.55, p + d * ln], [r, r * 0.8, 0.0], 5), col, glow)


def eg_details(bm, colored):
    put = make_put(bm, colored)
    BONE, ICE, ICEG = (0.11, 0.15, 0.19), (0.2, 0.36, 0.48), (0.05, 0.2, 0.36)
    EYE, EG, DARK = (0.4, 0.8, 1.0), (0.5, 0.95, 1.0), (0.002, 0.003, 0.005)
    rnd = random.Random(41)
    put(ell(bm, (0, -0.46, 2.7), (0.21, 0.2, 0.26), seg=16), BONE)
    put(ell(bm, (0, -0.5, 2.46), (0.14, 0.14, 0.07), seg=12), BONE)
    put(ell(bm, (0, -0.64, 2.64), (0.025, 0.02, 0.045), seg=8), DARK)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.14, -0.55, 2.6), (0.07, 0.07, 0.1), seg=10), BONE)
        put(ell(bm, (sx * 0.09, -0.63, 2.78), (0.07, 0.045, 0.07), seg=10), DARK)
        put(ell(bm, (sx * 0.09, -0.665, 2.78), (0.05, 0.045, 0.05), seg=8), EYE, EG)
    for k in range(8):   # Zaehne
        x = (k - 3.5) * 0.034
        y = -0.63 + x * x * 2.0
        put(tube(bm, [Vector((x, y, 2.59)), Vector((x, y - 0.005, 2.55)), Vector((x, y - 0.01, 2.52))], [0.016, 0.012, 0.0], 5), (0.28, 0.32, 0.36))
        put(tube(bm, [Vector((x + 0.017, y, 2.49)), Vector((x + 0.017, y - 0.005, 2.53)), Vector((x + 0.017, y - 0.01, 2.56))], [0.014, 0.011, 0.0], 5), (0.28, 0.32, 0.36))
    for sx in (-1, 1):   # Knochenhaende
        W0 = Vector((sx * 0.85, -1.25, 1.42))
        W = Vector((sx * 0.85, -1.5, 1.38))
        put(seg(bm, W0, W, [0.05, 0.04], n=3, nv=6), BONE)
        put(ell(bm, W + Vector((0, -0.08, -0.04)), (0.1, 0.13, 0.05), seg=10), BONE)
        for k in range(4):
            x = (k - 1.5) * 0.065
            b = W + Vector((x, -0.17, -0.04))
            put(curve3(bm, b, b + Vector((x * 0.7, -0.2, -0.04)), b + Vector((x * 1.1, -0.36, -0.2)), [0.026, 0.02, 0.0], n=5, nv=5), BONE)
        th = W + Vector((-sx * 0.1, -0.08, 0.0))
        put(curve3(bm, th, th + Vector((-sx * 0.1, -0.12, 0.02)), th + Vector((-sx * 0.12, -0.25, -0.1)), [0.03, 0.022, 0.0], n=4, nv=5), BONE)
        c0, rr = EG_SH
        c0 = Vector((sx * c0[0], c0[1], c0[2]))
        for dv, ln, r in (((sx * 0.5, 0.0, 1.0), 0.85, 0.11), ((sx * 1.0, 0.25, 0.75), 0.65, 0.09), ((sx * 0.2, 0.55, 1.0), 0.6, 0.085), ((sx * 1.0, -0.3, 0.55), 0.45, 0.07), ((sx * 0.7, 0.4, 0.9), 0.5, 0.06)):
            crystal(bm, put, surf(c0, rr, dv) - Vector(dv).normalized() * 0.06, dv, ln, r, ICE, ICEG)
        for dv, ln, r in (((sx * 1.0, -0.1, 0.5), 0.36, 0.05), ((sx * 0.7, -0.4, 0.7), 0.3, 0.045)):   # Brauenkristalle an der Kapuze
            crystal(bm, put, surf(EG_HOOD[0], EG_HOOD[1], dv) - Vector(dv).normalized() * 0.05, dv, ln, r, ICE, ICEG)
    hc, hr = EG_HOOD
    for k in range(5):   # Eiskrone
        a = k * 0.698 + 0.2
        dv = Vector((math.cos(a) * 0.8, math.sin(a) * 0.8, 0.9))
        crystal(bm, put, surf(hc, hr, dv) - dv.normalized() * 0.07, dv, 0.38 + 0.3 * rnd.random(), 0.065 + 0.03 * rnd.random(), ICE, ICEG)
    for (x, y, z), ln, r in (((0.0, 1.15, 1.45), 0.55, 0.1), ((0.0, 0.94, 1.9), 0.5, 0.09), ((0.0, 0.7, 2.3), 0.45, 0.08), ((0.55, 1.02, 1.55), 0.4, 0.07), ((-0.55, 1.02, 1.55), 0.42, 0.07)):
        dv = Vector((x * 0.8, 1.0, 0.7))
        crystal(bm, put, Vector((x, y, z)) - dv.normalized() * 0.12, dv, ln, r, ICE, ICEG)
    for k in range(7):   # schwebende Eissplitter
        a = rnd.random() * 6.28
        rr2 = 1.4 + rnd.random() * 0.6
        c = Vector((math.cos(a) * rr2 * 0.9, 0.3 + math.sin(a) * rr2 * 0.7, 0.6 + rnd.random() * 2.6))
        d = Vector((rnd.random() - 0.5, rnd.random() - 0.5, 1.0)).normalized()
        ln = 0.14 + rnd.random() * 0.14
        put(tube(bm, [c - d * ln, c, c + d * ln * 1.3], [0.0, 0.05 + 0.02 * rnd.random(), 0.0], 5), ICE, ICEG)


# ================================================================ SCHATTENDRACHE (Boss, geduckter Drache mit Fluegeln)
DR_SPIKES = [((0.0, -1.0, 2.5), 0.28, 0.07), ((0.0, -1.45, 2.55), 0.3, 0.075), ((0.0, -1.9, 2.46), 0.26, 0.065), ((0.0, -0.4, 2.62), 0.45, 0.11),
             ((0.0, 0.2, 2.52), 0.48, 0.115), ((0.0, 0.8, 2.42), 0.45, 0.11), ((0.0, 1.4, 2.36), 0.42, 0.1), ((0.03, 2.0, 2.05), 0.36, 0.09),
             ((0.15, 2.6, 1.62), 0.3, 0.075), ((0.34, 3.2, 1.25), 0.24, 0.06)]


def dr_body(bm):
    ell(bm, (0, -0.35, 1.8), (0.85, 1.0, 0.8), seg=32)
    ell(bm, (0, 0.55, 1.7), (0.78, 0.95, 0.72), seg=28)
    ell(bm, (0, 1.4, 1.65), (0.8, 0.8, 0.72), seg=28)
    ell(bm, (0, -0.55, 1.3), (0.6, 0.7, 0.5))
    curve3(bm, (0, -0.85, 2.0), (0, -1.5, 2.25), (0, -2.05, 2.15), [0.52, 0.4, 0.33], n=10, nv=14)
    ell(bm, (0, -2.4, 2.0), (0.36, 0.52, 0.3), seg=24)
    ell(bm, (0, -2.95, 1.88), (0.24, 0.45, 0.17), seg=20)
    ell(bm, (0, -2.75, 1.5), (0.2, 0.5, 0.09), rot=(0.12, 0, 0), seg=16)
    ell(bm, (0, -2.3, 1.62), (0.3, 0.25, 0.2), seg=14)
    curve3(bm, (0, 1.8, 1.55), (0, 2.9, 1.35), (0.6, 3.6, 0.75), [0.55, 0.34, 0.17], n=10, nv=12)
    curve3(bm, (0.6, 3.6, 0.75), (1.1, 4.1, 0.3), (2.0, 3.9, 0.14), [0.17, 0.1, 0.06], n=10, nv=10)
    for sx in (-1, 1):
        ell(bm, (sx * 0.22, -2.55, 2.2), (0.14, 0.26, 0.1), rot=(0, 0, sx * 0.3), seg=12)
        ell(bm, (sx * 0.3, -2.3, 1.9), (0.14, 0.22, 0.16), seg=12)
        curve3(bm, (sx * 0.2, -2.25, 2.15), (sx * 0.42, -1.9, 2.85), (sx * 0.62, -1.2, 3.05), [0.1, 0.07, 0.0], n=10, nv=8)
        curve3(bm, (sx * 0.33, -2.35, 1.95), (sx * 0.7, -2.15, 2.05), (sx * 0.85, -1.75, 1.85), [0.07, 0.05, 0.0], n=8, nv=7)
        ell(bm, (sx * 0.55, 0.35, 2.4), (0.3, 0.5, 0.25), seg=12)
        ell(bm, (sx * 0.8, -0.5, 1.55), (0.42, 0.55, 0.62), seg=16)
        seg(bm, (sx * 0.85, -0.45, 1.5), (sx * 1.0, -0.1, 0.95), [0.36, 0.3, 0.24], n=6, nv=12)
        ell(bm, (sx * 1.0, -0.1, 0.95), (0.25, 0.25, 0.25), seg=12)
        seg(bm, (sx * 1.0, -0.1, 0.95), (sx * 1.0, -0.85, 0.35), [0.22, 0.18, 0.16], n=6, nv=10)
        ell(bm, (sx * 1.0, -1.2, 0.17), (0.3, 0.5, 0.17), seg=16)
        ell(bm, (sx * 0.9, 1.3, 1.35), (0.48, 0.65, 0.75), seg=16)
        seg(bm, (sx * 0.95, 1.5, 1.0), (sx * 1.05, 2.0, 0.6), [0.3, 0.22, 0.17], n=6, nv=10)
        seg(bm, (sx * 1.05, 2.0, 0.6), (sx * 1.0, 1.55, 0.2), [0.16, 0.14, 0.13], n=6, nv=10)
        ell(bm, (sx * 1.0, 1.25, 0.17), (0.3, 0.5, 0.17), seg=16)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def dr_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.26, -2.66, 2.12))).length
        if r < 0.13:
            f = 1.0 - r / 0.13
            d -= 0.05 * f * f
    return d


def dr_disp(p, nr, O):
    ax = abs(p.x)
    d = 0.012 * noise.fractal(p * 3.0 + O[0], 0.5, 2.0, 3)
    dd, pts = noise.voronoi(p * 11.0 + O[1])
    edge = max(0.0, 1.0 - (dd[1] - dd[0]) / 0.13)
    rr = dd[0] / 0.6
    bump = math.sqrt(1.0 - rr * rr) if rr < 1.0 else 0.0
    belly = sstep(-0.15, -0.55, nr.z) * (1.0 - sstep(0.55, 0.8, ax)) * sstep(-1.3, -0.9, p.y) * (1.0 - sstep(1.8, 2.2, p.y))
    gr = sstep(0.8, 1.0, abs((p.y * 3.6) % 1.0 - 0.5) * 2.0)
    d -= 0.022 * gr * belly
    d -= 0.012 * edge * (1.0 - 0.8 * belly)
    d += 0.007 * bump * (1.0 - belly)
    d += 0.02 * noise.fractal(p * 1.8 + O[2], 0.5, 2.0, 3)
    ridge = sstep(0.8, 1.0, nr.z) * (1.0 - sstep(0.05, 0.3, ax)) * (1.0 if p.z > 1.9 else 0.0)
    d += 0.03 * ridge
    horn = sstep(0.28, 0.4, ax) * sstep(2.15, 2.5, p.z) * (1.0 if p.y < -1.0 else 0.0)
    d += 0.01 * math.sin(p.y * 45.0 + p.x * 18.0) * horn
    crack = 1.0 - sstep(0.0, 0.03, abs(noise.noise(p * 3.6 + O[3])))
    zone = sstep(0.25, 0.55, noise.fractal(p * 1.3 + O[5], 0.5, 2.0, 2)) * (1.0 - horn)
    d -= 0.016 * crack * (0.4 + 0.6 * zone)
    d += 0.0025 * noise.noise(p * 42.0 + O[7])
    return d, (edge, belly, crack * zone * (1.0 - belly), horn, ridge, bump)


def dr_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 2.5 + O[6], 0.5, 2.0, 3)
    base = lerp3((0.012, 0.01, 0.022), (0.045, 0.035, 0.07), t)
    base = mul3(base, 1.0 - 0.5 * m[0])
    base = lerp3(base, (0.08, 0.06, 0.11), clamp(m[5]) * 0.4)
    base = lerp3(base, (0.12, 0.09, 0.1), clamp(m[1]) * 0.7)
    base = lerp3(base, (0.14, 0.12, 0.11), m[3])
    base = lerp3(base, (0.06, 0.04, 0.08), m[4] * 0.6)
    base = lerp3(base, (0.12, 0.02, 0.28), clamp(m[2] * 1.4))
    glow = mul3((0.55, 0.12, 1.0), clamp(m[2]))
    return base, glow


def dr_wing(bm, put, sx):
    BONE, MEM, VEIN, VG = (0.085, 0.065, 0.075), (0.03, 0.02, 0.05), (0.3, 0.07, 0.55), (0.55, 0.14, 1.0)
    S = Vector((sx * 0.55, 0.35, 2.45))
    W = Vector((sx * 1.9, 0.5, 3.9))
    F = [Vector((sx * 3.5, 0.9, 4.6)), Vector((sx * 3.7, 1.9, 3.3)), Vector((sx * 3.0, 2.8, 2.0)), Vector((sx * 0.55, 1.7, 2.1))]
    put(curve3(bm, S, Vector((sx * 1.2, 0.1, 3.4)), W, [0.15, 0.11, 0.08], n=7, nv=8), BONE)
    put(ell(bm, W, (0.12, 0.12, 0.12), seg=10), BONE)
    put(tube(bm, [W, W + Vector((sx * 0.18, -0.2, 0.15)), W + Vector((sx * 0.3, -0.48, 0.08))], [0.075, 0.055, 0.0], 6), BONE)
    for f in F[:3]:
        put(curve3(bm, W, (W + f) * 0.5 + Vector((0, 0, 0.22)), f, [0.08, 0.055, 0.0], n=7, nv=6), BONE)
    for i in range(3):
        A, B = F[i], F[i + 1]
        grid = []
        for j in range(6):
            row = []
            for ii in range(5):
                u = ii / 4.0
                te = 1.0 - 0.2 * math.sin(math.pi * u)
                t = (0.14 + 0.86 * j / 5.0) * te
                P = W + ((A - W) * (1.0 - u) + (B - W) * u) * t
                P.z -= 0.16 * math.sin(math.pi * u) * t
                row.append(P)
            grid.append(row)
        for off, rev in ((0.014, sx > 0), (-0.014, sx < 0)):
            vs = [[bm.verts.new(P + Vector((0, 0, off))) for P in row] for row in grid]
            for j in range(5):
                for ii in range(4):
                    q = (vs[j][ii], vs[j][ii + 1], vs[j + 1][ii + 1], vs[j + 1][ii])
                    bm.faces.new(q[::-1] if rev else q)
            put([v for row in vs for v in row], MEM)
        mid = [grid[j][2] + Vector((0, 0, 0.03)) for j in range(6)]
        put(tube(bm, mid, [0.02, 0.016, 0.013, 0.01, 0.008, 0.0], 4), VEIN, VG)


def dr_details(bm, colored):
    put = make_put(bm, colored)
    TOOTH, CLAW, HORN = (0.24, 0.22, 0.2), (0.09, 0.07, 0.07), (0.075, 0.06, 0.065)
    EYE, EG, DARK = (0.5, 0.1, 0.9), (0.85, 0.3, 1.0), (0.002, 0.002, 0.004)
    rnd = random.Random(61)
    for sx in (-1, 1):
        c = Vector((sx * 0.26, -2.62, 2.12))
        put(ell(bm, c, (0.06, 0.075, 0.055), seg=12), EYE, EG)
        put(ell(bm, c + Vector((0, -0.045, 0)), (0.012, 0.03, 0.05), seg=8), DARK)
        for k in range(8):   # obere Zahnreihe
            y = -2.72 - 0.085 * k
            x = sx * 0.2 * math.sqrt(max(0.0, 1.0 - ((y + 2.95) / 0.45) ** 2)) * 0.8
            zb = 1.88 - 0.17 * math.sqrt(max(0.02, 1.0 - (x / 0.24) ** 2 - ((y + 2.95) / 0.45) ** 2)) + 0.03
            ln = (0.2 if k == 3 else 0.09 + 0.07 * rnd.random())
            p0 = Vector((x, y, zb))
            put(tube(bm, [p0, p0 + Vector((sx * 0.01, 0, -ln * 0.5)), p0 + Vector((sx * 0.02, -0.01, -ln))], [0.026, 0.019, 0.0], 5), TOOTH)
        for k in range(6):   # untere Zahnreihe
            y = -2.9 - 0.07 * k
            x = sx * 0.12
            zb = 1.5 + 0.09 * math.sqrt(max(0.05, 1.0 - (x / 0.2) ** 2 - ((y + 2.75) / 0.5) ** 2)) - 0.02
            p0 = Vector((x, y, zb))
            ln = 0.09 + 0.05 * rnd.random()
            put(tube(bm, [p0, p0 + Vector((0, 0, ln * 0.5)), p0 + Vector((-sx * 0.01, -0.01, ln))], [0.022, 0.016, 0.0], 5), TOOTH)
        put(curve3(bm, (sx * 0.14, -3.2, 1.55), (sx * 0.17, -3.3, 1.8), (sx * 0.14, -3.28, 2.05), [0.04, 0.03, 0.0], n=6, nv=6), TOOTH)   # Unterkiefer-Hauer
        for k in range(5):   # Nackenkrause
            ang = (k - 2) * 0.45
            dv = Vector((sx * abs(math.sin(ang)) * 0.9 + 0.01, 0.5, 0.4 + 0.4 * math.cos(ang)))
            crystal(bm, put, Vector((sx * 0.25, -1.85, 2.4)) - dv.normalized() * 0.05, dv, 0.35, 0.05, HORN, (0.0, 0.0, 0.0))
        for fy in (-1.2, 1.25):   # Krallen
            c = Vector((sx * 1.0, fy, 0.17))
            for dx in (-0.14, 0.0, 0.14):
                b = c + Vector((dx, -0.4, -0.04))
                put(tube(bm, [b, b + Vector((dx * 0.3, -0.2, 0.0)), b + Vector((dx * 0.5, -0.36, -0.1))], [0.055, 0.04, 0.0], 6), CLAW)
        for P, dv in ((Vector((sx * 1.0, -0.1, 0.95)), Vector((sx * 0.6, 0.7, 0.3))), (Vector((sx * 1.05, 2.0, 0.6)), Vector((sx * 0.4, 0.9, 0.5)))):
            crystal(bm, put, P, dv, 0.4, 0.07, HORN, (0.0, 0.0, 0.0))
        dr_wing(bm, put, sx)
    put(ell(bm, (0, -2.9, 1.66), (0.1, 0.3, 0.025), seg=10), (0.03, 0.01, 0.06), (0.3, 0.08, 0.6))
    for P, ln, r in DR_SPIKES:
        crystal(bm, put, Vector(P) - Vector((0, 0.04, 0.1)), (0, 0.35, 1.0), ln, r, HORN, (0.0, 0.0, 0.0))
    crystal(bm, put, Vector((2.0, 3.9, 0.15)), (1.0, 0.2, 0.4), 0.5, 0.07, HORN, (0.0, 0.0, 0.0))
    crystal(bm, put, Vector((1.9, 3.9, 0.15)), (0.5, 0.6, 0.3), 0.4, 0.06, HORN, (0.0, 0.0, 0.0))


# ================================================================ SCHMIEDEGOLEM (Boss, gusseiserner Koloss mit Esse)
def gl_body(bm):
    for sx in (-1, 1):
        ell(bm, (sx * 0.7, 0.0, 1.3), (0.55, 0.6, 0.7), seg=20)
        seg(bm, (sx * 0.75, -0.1, 1.3), (sx * 0.8, -0.2, 0.35), [0.5, 0.5, 0.42], n=6, nv=14)
        ell(bm, (sx * 0.8, -0.45, 0.2), (0.55, 0.8, 0.2), seg=18)
        ell(bm, (sx * 1.55, 0.0, 3.35), (0.7, 0.7, 0.6), seg=20)
        seg(bm, (sx * 1.7, 0.0, 3.2), (sx * 1.95, -0.35, 2.1), [0.42, 0.38, 0.34], n=6, nv=14)
        ell(bm, (sx * 1.95, -0.35, 2.05), (0.38, 0.38, 0.38), seg=14)
        seg(bm, (sx * 1.95, -0.35, 2.05), (sx * 1.9, -0.85, 1.0), [0.4, 0.5, 0.55], n=6, nv=14)
        ell(bm, (sx * 1.9, -0.95, 0.6), (0.62, 0.62, 0.58), seg=20)
    ell(bm, (0, 0.1, 1.75), (1.0, 0.7, 0.5), seg=24)
    ell(bm, (0, 0.0, 2.4), (1.05, 0.8, 0.7), seg=28)
    ell(bm, (0, -0.2, 3.0), (1.45, 0.95, 0.85), seg=32)
    ell(bm, (0, 0.5, 3.2), (1.2, 0.8, 0.8), seg=28)
    ell(bm, (0, -0.55, 3.75), (0.45, 0.45, 0.4), seg=20)
    ell(bm, (0, -0.8, 3.5), (0.3, 0.3, 0.18), seg=14)
    ell(bm, (0, -0.8, 3.9), (0.46, 0.2, 0.1), seg=14)
    ell(bm, (0, -0.4, 3.45), (0.3, 0.3, 0.3), seg=12)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def gl_big(p, nr):
    if p.y < -0.5:
        e = (p.x / 0.55) ** 2 + ((p.z - 3.0) / 0.5) ** 2
        if e < 1.0:
            return -0.28 * (1.0 - sstep(0.55, 1.0, e))
    return 0.0


def gl_disp(p, nr, O):
    d = 0.01 * noise.fractal(p * 2.5 + O[0], 0.5, 2.0, 3)
    dd, pts = noise.voronoi(p * 17.0 + O[1])
    pit = 0.0
    if dd[0] < 0.2 and noise.noise(pts[0] * 5.0) > -0.2:
        pit = 1.0 - dd[0] / 0.2
        d -= 0.009 * pit
    dd2, pts2 = noise.voronoi(p * 3.2 + O[2])
    dent = 0.0
    if dd2[0] < 0.3:
        dent = (1.0 - dd2[0] / 0.3) ** 2
        d -= 0.03 * dent * (0.5 + 0.5 * abs(noise.noise(pts2[0] * 3.0)))
    dd3, pts3 = noise.voronoi(p * 2.2 + O[3])
    seam = max(0.0, 1.0 - (dd3[1] - dd3[0]) / 0.09)
    d -= 0.03 * seam
    rust = sstep(0.3, 0.6, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3))
    sc = 1.0 - sstep(0.0, 0.025, abs(noise.noise(Vector((p.x * 30.0, p.y * 3.0, p.z * 30.0)) + O[5])))
    d -= 0.005 * sc
    gz = sstep(0.45, 0.62, noise.fractal(p * 1.6 + O[6], 0.5, 2.0, 2))
    d += 0.003 * noise.noise(p * 38.0 + O[7])
    return d, (pit, dent, seam, rust, sc, clamp(seam * gz))


def gl_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 3)
    base = lerp3((0.02, 0.018, 0.017), (0.06, 0.052, 0.048), t)
    base = mul3(base, 1.0 - 0.4 * m[0])
    base = lerp3(base, (0.1, 0.09, 0.085), clamp(m[1]) * 0.4)
    base = lerp3(base, (0.12, 0.045, 0.018), m[3] * 0.55)
    base = lerp3(base, (0.01, 0.009, 0.008), clamp(m[2] * 1.2))
    base = lerp3(base, (0.09, 0.08, 0.075), m[4] * 0.5)
    base = lerp3(base, (0.5, 0.1, 0.01), clamp(m[5] * 1.4))
    return base, mul3((1.0, 0.27, 0.03), m[5])


def gl_details(bm, colored):
    put = make_put(bm, colored)
    PLATE, DARKI, SPK = (0.075, 0.065, 0.058), (0.03, 0.026, 0.024), (0.06, 0.052, 0.048)
    HOT, HG = (0.65, 0.15, 0.01), (1.0, 0.3, 0.03)
    EYEC, EYG = (0.8, 0.4, 0.06), (1.0, 0.5, 0.12)
    Z = (0, 0, 1)
    for sx in (-1, 1):
        for (x, z, sz, ry) in ((1.7, 3.98, (1.0, 0.9, 0.14), 0.28), (1.95, 3.72, (0.9, 0.85, 0.13), 0.5), (2.12, 3.46, (0.75, 0.8, 0.12), 0.72)):
            put(box(bm, (sx * x, 0.0, z), sz, (0, sx * ry, 0), 0.03), PLATE)
        for k in range(3):   # Dornen auf der Schulter
            x = 1.45 + 0.28 * k
            zb = 4.04 - (x - 1.7) * 0.28
            crystal(bm, put, Vector((sx * x, (k - 1) * 0.25, zb)), (sx * 0.35, 0.0, 1.0), 0.55 - 0.1 * k, 0.11 - 0.015 * k, SPK, (0.0, 0.0, 0.0))
        for k in range(4):
            x = 1.35 + 0.3 * k
            put(stud(bm, (sx * x, -0.33, 4.0 - (x - 1.7) * 0.28 + 0.065), Z), DARKI)
        for a, b, rs, ts in (((sx * 1.95, -0.35, 2.05), (sx * 1.9, -0.85, 1.0), [0.4, 0.5, 0.55], (0.2, 0.6)), ((sx * 1.7, 0.0, 3.2), (sx * 1.95, -0.35, 2.1), [0.42, 0.38, 0.34], (0.55,)), ((sx * 0.75, -0.1, 1.3), (sx * 0.8, -0.2, 0.35), [0.5, 0.5, 0.42], (0.3, 0.75))):
            for t in ts:
                put(band(bm, a, b, rs, t, 0.07, 0.05), PLATE)
        put(box(bm, (sx * 1.9, -0.95, 1.18), (0.95, 0.95, 0.16), (0, 0, 0), 0.04), PLATE)
        for k in range(4):   # Faustdornen
            x = sx * 1.9 + (k - 1.5) * 0.25
            crystal(bm, put, Vector((x, -1.45, 0.78)), (0.0, -1.0, -0.05), 0.32, 0.08, SPK, (0.0, 0.0, 0.0))
        put(box(bm, (sx * 0.8, -1.15, 0.2), (0.8, 0.4, 0.3), (0, 0, 0), 0.04), PLATE)
        put(box(bm, (sx * 0.75, -0.55, 1.1), (0.7, 0.25, 0.5), (0.25, 0, 0), 0.035), PLATE)
        put(box(bm, (sx * 0.17, -0.97, 3.78), (0.2, 0.06, 0.05), (0, 0, -sx * 0.25), 0.012), EYEC, EYG)
        curve = [Vector((sx * 0.3, -0.5, 3.95)), Vector((sx * 0.55, -0.55, 4.35)), Vector((sx * 0.6, -0.9, 4.65))]
        put(tube(bm, curve, [0.1, 0.08, 0.0], 7), SPK)
        base = Vector((sx * 0.7, 0.75, 3.6))
        put(seg(bm, base, base + Vector((sx * 0.02, 0.1, 0.95)), [0.2, 0.22], n=3, nv=10), DARKI)
        put(seg(bm, base + Vector((sx * 0.02, 0.1, 0.85)), base + Vector((sx * 0.02, 0.11, 0.99)), [0.27, 0.27], n=2, nv=10), PLATE)
        put(ell(bm, base + Vector((sx * 0.02, 0.1, 1.0)), (0.17, 0.17, 0.05), seg=10), HOT, HG)
    for (x, y, z, sz) in ((0, -1.02, 3.5, (1.15, 0.14, 0.14)), (0, -1.02, 2.5, (1.15, 0.14, 0.14)), (-0.57, -1.02, 3.0, (0.14, 0.14, 1.04)), (0.57, -1.02, 3.0, (0.14, 0.14, 1.04))):
        put(box(bm, (x, y, z), sz, (0, 0, 0), 0.03), PLATE)
    put(box(bm, (0, -0.88, 3.0), (1.0, 0.06, 0.86), (0, 0, 0), 0.02), (0.45, 0.09, 0.005), (0.85, 0.18, 0.01))
    for k in range(5):   # Essen-Gitterstaebe
        put(box(bm, (-0.4 + 0.2 * k, -1.0, 3.0), (0.06, 0.06, 0.9), (0, 0, 0), 0.015), DARKI)
    put(box(bm, (0, -0.74, 2.25), (1.3, 0.22, 0.3), (0, 0, 0), 0.03), PLATE)
    put(box(bm, (0, -0.87, 2.25), (0.3, 0.1, 0.26), (0, 0, 0), 0.025), DARKI)
    for x in (-0.5, 0.5, -0.25, 0.25):
        put(stud(bm, (x, -0.86, 2.25), (0, -1, 0)), DARKI)
    put(box(bm, (0, -0.9, 3.9), (0.7, 0.2, 0.1), (0, 0, 0), 0.025), PLATE)
    put(box(bm, (0, -0.5, 4.1), (0.7, 0.7, 0.12), (0, 0, 0), 0.03), PLATE)
    for k in range(5):   # Gittergebiss
        put(box(bm, (-0.2 + 0.1 * k, -1.1, 3.52), (0.06, 0.05, 0.12), (0, 0, 0), 0.012), PLATE)
    put(box(bm, (0, 0.45, 4.0), (0.8, 0.6, 0.1), (0, 0, 0), 0.03), PLATE)


# ================================================================ Konfiguration
MS = {
    "eisgeist": dict(name="Eisgeist", x=20.0, body=eg_body, big=eg_big, disp=eg_disp, col=eg_col, details=eg_details, rough=0.45, ems=2.8, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.0, 0.0, 0.0), edge_k=0.0, ao=0.7, sym=False),
    "schattendrache": dict(name="Schattendrache", x=25.0, body=dr_body, big=dr_big, disp=dr_disp, col=dr_col, details=dr_details, rough=0.4, ems=3.0, vox=(0.0095, 0.011, 0.013, 0.013), edge=(0.0, 0.0, 0.0), edge_k=0.0, ao=0.75, sym=False),
    "schmiedegolem": dict(name="Schmiedegolem", x=30.0, body=gl_body, big=gl_big, disp=gl_disp, col=gl_col, details=gl_details, rough=0.5, ems=3.0, vox=(0.0095, 0.011, 0.013, 0.013), edge=(0.2, 0.18, 0.15), edge_k=0.6, ao=0.75, sym=True),
}
ORDER = ["eisgeist", "schattendrache", "schmiedegolem"]
IDX = int(SC.get("e1b_idx", 0))
STOP = min(int(SC.get("e1b_stop", IDX + 1)), len(ORDER))   # bis (exklusiv) welchem Index in diesem Lauf gebaut wird
KEY, S, LOW_NAME, LOC = None, None, None, None
OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
        Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]


def clean_all():
    for ob in list(COL.objects):
        if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
            continue
        me = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    for m in list(bpy.data.materials):
        if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
            bpy.data.materials.remove(m)
    for im in list(bpy.data.images):
        if im.name.startswith(("DT_", "T_" + S["name"])):
            bpy.data.images.remove(im)


# ---------------------------------------------------------------- Phase 1: shape
def apply_big(ob):
    fn = S["big"]
    if fn is None:
        return
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.normal_update()
    for v in bm.verts:
        dv = fn(v.co, v.normal)
        if dv != 0.0:
            v.co = v.co + v.normal * dv
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def phase_shape():
    clean_all()
    bm = bmesh.new()
    S["body"](bm)
    me = bpy.data.meshes.new("DT_Block")
    bm.to_mesh(me)
    bm.free()
    area = sum(p.area for p in me.polygons)
    used = None
    for vx in S["vox"][:3]:
        ob = new_obj("DT_High0", me.copy(), LOC)
        sel(ob)
        md = ob.modifiers.new("DT_rm", "REMESH")
        md.mode = "VOXEL"
        md.voxel_size = vx
        md.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=md.name)
        if tris(ob) <= 1000000:
            used = vx
            break
    md = ob.modifiers.new("DT_sm", "SMOOTH")
    md.factor = 0.6
    md.iterations = 14
    bpy.ops.object.modifier_apply(modifier=md.name)
    smooth_all(ob.data)
    apply_big(ob)
    hi_tris = tris(ob)
    bo = new_obj("DT_Body", me, LOC)
    sel(bo)
    md = bo.modifiers.new("DT_rm", "REMESH")
    md.mode = "VOXEL"
    md.voxel_size = S["vox"][3]
    md.adaptivity = 0.0
    bpy.ops.object.modifier_apply(modifier=md.name)
    md = bo.modifiers.new("DT_sm", "SMOOTH")
    md.factor = 0.6
    md.iterations = 8
    bpy.ops.object.modifier_apply(modifier=md.name)
    smooth_all(bo.data)
    apply_big(bo)
    zs = [v.co.z for v in bo.data.vertices]
    return {"blockout_area": round(area, 2), "voxel_high": used, "tris_high0": hi_tris, "tris_body": tris(bo), "zmin": round(min(zs), 3), "zmax": round(max(zs), 3), "dims": [round(x, 2) for x in bo.dimensions]}


# ---------------------------------------------------------------- Phase 2: detail (Displacement)
def phase_detail():
    ob = OB("DT_High0")
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    n = len(bm.verts)
    A = [[0.0] * n for _ in range(6)]
    fn = S["disp"]
    for v in bm.verts:
        d, m = fn(v.co.copy(), v.normal.copy(), OFFS)
        v.co = v.co + v.normal * d
        for k in range(6):
            A[k][v.index] = m[k]
    bm.to_mesh(me)
    bm.free()
    for k in range(6):
        at = me.attributes.new("m%d" % k, "FLOAT", "POINT")
        at.data.foreach_set("value", A[k])
    me.update()
    return {"verts": n, "mask_means": [round(sum(a) / n, 3) for a in A]}


# ---------------------------------------------------------------- Phase 3: paint (Vertexfarben) + Details
def phase_paint():
    ob = OB("DT_High0")
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    n = len(bm.verts)
    M = []
    for k in range(6):
        arr = [0.0] * n
        me.attributes["m%d" % k].data.foreach_get("value", arr)
        M.append(arr)
    cl = bm.verts.layers.float_color.new("Color")
    gl = bm.verts.layers.float_color.new("Glow")
    bvh = BVHTree.FromBMesh(bm)
    NR = 7
    dirs = []
    for i in range(NR):
        z = math.sqrt((i + 0.5) / NR)
        ph = i * 2.399963
        s = math.sqrt(max(0.0, 1 - z * z))
        dirs.append((s * math.cos(ph), s * math.sin(ph), z))
    fn = S["col"]
    ak = S["ao"]
    EDGE, EK = S["edge"], S["edge_k"]
    for v in bm.verts:
        i = v.index
        p = v.co
        nr = v.normal
        up0 = Vector((0, 0, 1)) if abs(nr.z) < 0.9 else Vector((0, 1, 0))
        t = up0.cross(nr).normalized()
        bn = nr.cross(t)
        o = p + nr * 0.012
        occ = 0
        for dx, dy, dz in dirs:
            if bvh.ray_cast(o, t * dx + bn * dy + nr * dz, 0.42)[0] is not None:
                occ += 1
        ao = 1.0 - occ / float(NR)
        cav = 0.0
        le = v.link_edges
        if le:
            avg = Vector((0, 0, 0))
            ml = 0.0
            for e in le:
                avg += e.other_vert(v).co
                ml += e.calc_length()
            avg /= len(le)
            ml /= len(le)
            cav = clamp((avg - p).dot(nr) / max(ml, 1e-5) * 3.5, -1.0, 1.0)
        m = [M[k][i] for k in range(6)]
        base, glow = fn(p, nr, m, ao, cav, OFFS)
        if EK > 0.0:
            wr = clamp(max(cav, 0.0) * 1.3) * EK * (0.4 + 0.6 * (noise.noise(p * 17.0 + OFFS[1]) * 0.5 + 0.5))
            base = lerp3(base, EDGE, wr)
        aoc = (1.0 - ak) + ak * (ao ** 1.3)
        base = mul3(base, aoc)
        v[cl] = (clamp(base[0]), clamp(base[1]), clamp(base[2]), 1.0)
        v[gl] = (clamp(glow[0]), clamp(glow[1]), clamp(glow[2]), 1.0)
    S["details"](bm, True)
    bm.to_mesh(me)
    bm.free()
    for k in list(me.attributes.keys()):
        if len(k) == 2 and k.startswith("m") and k[1].isdigit():
            me.attributes.remove(me.attributes[k])
    me.color_attributes.active_color = me.color_attributes["Color"]
    smooth_all(me)
    ob.name = "DT_High"
    me.name = "DT_High"
    return {"tris_high": tris(ob)}


# ---------------------------------------------------------------- Phase 4: low (Spielmodell) + UV
def phase_low():
    kill(LOW_NAME)
    bo = OB("DT_Body")
    det = bmesh.new()
    S["details"](det, False)
    det_me = bpy.data.meshes.new("DT_det")
    det.to_mesh(det_me)
    det.free()
    det_tris = sum(len(p.vertices) - 2 for p in det_me.polygons)
    bpy.data.meshes.remove(det_me)
    body_tris = tris(bo)
    low = new_obj(LOW_NAME, bo.data.copy(), LOC)
    sel(low)
    md = low.modifiers.new("DT_dec", "DECIMATE")
    md.decimate_type = "COLLAPSE"
    md.ratio = max(0.005, (LOW_TARGET - det_tris) / float(body_tris))
    md.use_collapse_triangulate = True
    md.use_symmetry = bool(S.get("sym", True))
    md.symmetry_axis = "X"
    bpy.ops.object.modifier_apply(modifier=md.name)
    bm = bmesh.new()
    bm.from_mesh(low.data)
    S["details"](bm, False)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
    bm.to_mesh(low.data)
    bm.free()
    low.data.validate()
    smooth_all(low.data)
    sel(low)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.006, area_weight=0.5)
    bpy.ops.uv.pack_islands(rotate=True, margin=0.005)
    bpy.ops.object.mode_set(mode="OBJECT")
    me = low.data
    uvl = me.uv_layers.active
    ua = 0.0
    for p in me.polygons:
        pts = [uvl.data[li].uv for li in p.loop_indices]
        for q in range(1, len(pts) - 1):
            a, b, c = pts[0], pts[q], pts[q + 1]
            ua += abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) * 0.5
    zs = [v.co.z for v in me.vertices]
    return {"tris_low": tris(low), "det_tris": det_tris, "uv_area_used": round(ua, 3), "zmin": round(min(zs), 3), "dims": [round(x, 2) for x in low.dimensions]}


# ---------------------------------------------------------------- Phase 5: bake
def new_img(name, col, cs):
    old = bpy.data.images.get(name)
    if old is not None:
        bpy.data.images.remove(old)
    im = bpy.data.images.new(name, TEX, TEX, alpha=False)
    im.generated_color = col
    im.colorspace_settings.name = cs
    return im


def phase_bake():
    low = OB(LOW_NAME)
    high = OB("DT_High")
    hm = bpy.data.materials.new("MAT_DT_HighBake")
    hm.use_nodes = True
    nt = hm.node_tree
    nt.nodes.clear()
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Color"
    em = nt.nodes.new("ShaderNodeEmission")
    outn = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(vc.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])
    high.data.materials.clear()
    high.data.materials.append(hm)
    lm = bpy.data.materials.new("MAT_DT_LowBake")
    lm.use_nodes = True
    low.data.materials.clear()
    low.data.materials.append(lm)
    lt = lm.node_tree
    tgt = lt.nodes.new("ShaderNodeTexImage")
    tgt.name = "BAKE_T"
    nm = S["name"]
    im_n1 = new_img("DT_N1", (0.5, 0.5, 1.0, 1.0), "Non-Color")
    im_c = new_img("T_" + nm + "_BaseColor", (0.02, 0.02, 0.02, 1.0), "sRGB")
    im_g = new_img("T_" + nm + "_Emissive", (0.0, 0.0, 0.0, 1.0), "sRGB")
    im_n2 = new_img("T_" + nm + "_Normal", (0.5, 0.5, 1.0, 1.0), "Non-Color")
    old_engine = SC.render.engine
    SC.render.engine = "CYCLES"
    old_samples = SC.cycles.samples
    SC.cycles.samples = 8
    SC.cycles.device = "CPU"
    bk = SC.render.bake
    old_bk = (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space)
    times = {}

    def run(kind, img, selected):
        t = time.time()
        tgt.image = img
        lt.nodes.active = tgt
        bk.use_selected_to_active = selected
        bpy.ops.object.select_all(action="DESELECT")
        if selected:
            high.select_set(True)
        low.select_set(True)
        bpy.context.view_layer.objects.active = low
        bpy.ops.object.bake(type=kind)
        times[img.name] = round(time.time() - t, 1)

    try:
        bk.target = "IMAGE_TEXTURES"
        bk.use_clear = True
        bk.margin = 6
        bk.cage_extrusion = 0.08
        bk.max_ray_distance = 0.18
        bk.normal_space = "TANGENT"
        run("NORMAL", im_n1, True)
        run("EMIT", im_c, True)
        vc.layer_name = "Glow"
        run("EMIT", im_g, True)
        for nd in [x for x in lt.nodes if x.type == "BSDF_PRINCIPLED"]:
            lt.nodes.remove(nd)
        pb = lt.nodes.new("ShaderNodeBsdfPrincipled")
        lo = next(nd for nd in lt.nodes if nd.type == "OUTPUT_MATERIAL")
        lt.links.new(pb.outputs["BSDF"], lo.inputs["Surface"])
        nmn = lt.nodes.new("ShaderNodeNormalMap")
        nmn.uv_map = low.data.uv_layers.active.name
        imn = lt.nodes.new("ShaderNodeTexImage")
        imn.image = im_n1
        lt.links.new(imn.outputs["Color"], nmn.inputs["Color"])
        tc = lt.nodes.new("ShaderNodeTexCoord")
        n_fine = lt.nodes.new("ShaderNodeTexNoise")
        n_fine.inputs["Scale"].default_value = 140.0
        n_fine.inputs["Detail"].default_value = 8.0
        n_fine.inputs["Roughness"].default_value = 0.62
        n_mid = lt.nodes.new("ShaderNodeTexNoise")
        n_mid.inputs["Scale"].default_value = 38.0
        n_mid.inputs["Detail"].default_value = 5.0
        for nn in (n_fine, n_mid):
            lt.links.new(tc.outputs["Object"], nn.inputs["Vector"])
        h1 = lt.nodes.new("ShaderNodeMath")
        h1.operation = "MULTIPLY_ADD"
        h1.inputs[1].default_value = 0.6
        lt.links.new(n_fine.outputs["Fac"], h1.inputs[0])
        lt.links.new(n_mid.outputs["Fac"], h1.inputs[2])
        bmp = lt.nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = 0.9
        bmp.inputs["Distance"].default_value = 0.004
        lt.links.new(h1.outputs["Value"], bmp.inputs["Height"])
        lt.links.new(nmn.outputs["Normal"], bmp.inputs["Normal"])
        lt.links.new(bmp.outputs["Normal"], pb.inputs["Normal"])
        run("NORMAL", im_n2, False)
    finally:
        SC.render.engine = old_engine
        SC.cycles.samples = old_samples
        (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space) = old_bk
    return {"bake_s": times, "engine_back": SC.render.engine}


# ---------------------------------------------------------------- Phase 6: final (Material, aufraeumen, Export)
def phase_final():
    low = OB(LOW_NAME)
    nm = S["name"]
    im_c = bpy.data.images["T_" + nm + "_BaseColor"]
    im_g = bpy.data.images["T_" + nm + "_Emissive"]
    im_n = bpy.data.images["T_" + nm + "_Normal"]
    low.data.materials.clear()
    m = bpy.data.materials.new("MAT_DT_" + nm)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    pb = nt.nodes.new("ShaderNodeBsdfPrincipled")
    outn = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(pb.outputs["BSDF"], outn.inputs["Surface"])
    pb.inputs["Roughness"].default_value = S["rough"]
    pb.inputs["Metallic"].default_value = 0.0
    for im, k in ((im_c, "c"), (im_g, "g"), (im_n, "n")):
        nd = nt.nodes.new("ShaderNodeTexImage")
        nd.name = "TEX_" + k
        nd.image = im
    nmn = nt.nodes.new("ShaderNodeNormalMap")
    nmn.uv_map = low.data.uv_layers.active.name
    nt.links.new(nt.nodes["TEX_c"].outputs["Color"], pb.inputs["Base Color"])
    nt.links.new(nt.nodes["TEX_g"].outputs["Color"], pb.inputs["Emission Color"])
    pb.inputs["Emission Strength"].default_value = S["ems"]
    nt.links.new(nt.nodes["TEX_n"].outputs["Color"], nmn.inputs["Color"])
    nt.links.new(nmn.outputs["Normal"], pb.inputs["Normal"])
    low.data.materials.append(m)
    for im in (im_c, im_g, im_n):
        im.pack()
    for k in ("DT_High", "DT_High0", "DT_Body"):
        kill(k)
    for mn in ("MAT_DT_HighBake", "MAT_DT_LowBake"):
        mm = bpy.data.materials.get(mn)
        if mm is not None:
            bpy.data.materials.remove(mm)
    n1 = bpy.data.images.get("DT_N1")
    if n1 is not None:
        bpy.data.images.remove(n1)
    zmin = min(v.co.z for v in low.data.vertices)
    low.location = (0.0, 0.0, -zmin)
    sel(low)
    if KEY == "eisgeist":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\eisgeist.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=72)
    elif KEY == "schattendrache":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\schattendrache.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    else:
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\schmiedegolem.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    low.location = LOC
    return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}


# ---------------------------------------------------------------- Phase 7: Vorschau (alle drei nebeneinander, Troll-Kamera/Licht)
def phase_preview():
    cam_prev = SC.camera
    res = (SC.render.resolution_x, SC.render.resolution_y, SC.render.resolution_percentage)
    excl = {}
    lcs = {}

    def walk(lc):
        lcs[lc.name] = lc
        for ch in lc.children:
            walk(ch)

    walk(bpy.context.view_layer.layer_collection)
    for nm, lc in lcs.items():
        if nm.startswith("COL_") and nm not in ("COL_PumpSmash", "COL_DetailTest"):
            excl[nm] = lc.exclude
            lc.exclude = True
    tmp = []
    cx = 25.0
    cd = bpy.data.cameras.new("DT_tmp_cam")
    cd.lens = 40.0
    co = bpy.data.objects.new("DT_tmp_cam", cd)
    COL.objects.link(co)
    co.location = (cx, -27.0, 6.6)
    co.rotation_euler = (Vector((cx, -8.0, 2.0)) - Vector(co.location)).to_track_quat("-Z", "Y").to_euler()
    tmp.append(co)
    for nm, off, en, col, sz in (("key", (-6.0, -7.0, 7.0), 1900.0, (1.0, 0.82, 0.62), 5.0), ("rim", (7.5, 7.0, 4.5), 1500.0, (0.45, 0.6, 1.0), 5.0), ("fill", (3.0, -9.5, -4.0), 260.0, (0.7, 0.75, 1.0), 5.0)):
        loc = Vector((cx + off[0], -8.0 + off[1], 1.2 + off[2]))
        ld = bpy.data.lights.new("DT_tmp_" + nm, "AREA")
        ld.energy = en
        ld.color = col
        ld.size = sz
        lo = bpy.data.objects.new("DT_tmp_" + nm, ld)
        COL.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((cx, -8.0, 1.5)) - loc).to_track_quat("-Z", "Y").to_euler()
        tmp.append(lo)
    try:
        SC.camera = co
        SC.render.resolution_x = 2000
        SC.render.resolution_y = 800
        SC.render.resolution_percentage = 100
        bpy.ops.render.render()
        bpy.data.images["Render Result"].save_render(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\blender\\renders\\detail_e1b.png")
    finally:
        SC.camera = cam_prev
        SC.render.resolution_x, SC.render.resolution_y, SC.render.resolution_percentage = res
        for nm, ex in excl.items():
            lcs[nm].exclude = ex
        for o in tmp:
            dat = o.data
            oname = o.name
            bpy.data.objects.remove(o, do_unlink=True)
            if dat is not None and dat.users == 0 and oname.startswith("DT_tmp_") and not isinstance(dat, bpy.types.Mesh):
                if isinstance(dat, bpy.types.Camera):
                    bpy.data.cameras.remove(dat)
                else:
                    bpy.data.lights.remove(dat)
    return {"render": "blender/renders/detail_e1b.png", "camera_back": SC.camera.name if SC.camera else None, "res_back": [SC.render.resolution_x, SC.render.resolution_y]}


# ---------------------------------------------------------------- Ablauf: ein Monster pro Lauf
infos = {}
while IDX < STOP:
    KEY = ORDER[IDX]
    S = MS[KEY]
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -8.0, 0.0)
    inf = {}
    for nm_, fn_ in (("shape", phase_shape), ("detail", phase_detail), ("paint", phase_paint), ("low", phase_low), ("bake", phase_bake), ("final", phase_final)):
        inf[nm_] = fn_()
        inf[nm_ + "_t"] = round(time.time() - T0, 1)
    infos[KEY] = inf
    IDX += 1
    SC["e1b_idx"] = IDX
if int(SC.get("e1b_preview", 0)) == 1:
    infos["preview"] = phase_preview()
    SC["e1b_preview"] = 0
result = {"next_idx": IDX, "seconds": round(time.time() - T0, 1), "info": infos if infos else "nichts zu tun; scene['e1b_idx'] / ['e1b_stop'] / ['e1b_preview'] setzen"}
