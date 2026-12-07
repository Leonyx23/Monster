import bpy
import bmesh
import math
import random
import time
from mathutils import Vector, Matrix, Euler, noise
from mathutils.bvhtree import BVHTree

# 20_detail_e1a.py - Pump & Smash: Ebene 1, Reihe y=-8: Schleim, Pilzgolem, Glutkaefer, Moorkroete im Detail-Stil.
# Pipeline wie 19_detail_steintroll.py (eigenstaendig, Helfer hineinkopiert). Je Monster alle Phasen
# (shape -> detail -> paint -> low -> bake -> final). Gebaut werden die Monster von scene["e1a_idx"] bis (exklusiv)
# scene["e1a_stop"] (Standard: eins); danach idx = stop. Index: 0 Schleim, 1 Pilzgolem, 2 Glutkaefer, 3 Moorkroete.
# Nichts ausserhalb COL_DetailTest wird veraendert.
# Export-Pfade stehen als String-Konstanten direkt am Export-Aufruf (je Monster eine Verzweigung).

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


def rot_to(dv):
    dv = Vector(dv).normalized()
    return tuple(dv.to_track_quat("Z", "X" if abs(dv.y) > 0.7 else "Y").to_euler())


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


# ================================================================ SCHLEIM (Moorschlamm-Klumpen)
SL_FRONT = ((0.0, -0.55, 0.95), (0.95, 0.7, 0.55))


def sl_fy(x, z):
    a = (x / 0.95) ** 2 + ((z - 0.95) / 0.55) ** 2
    return -0.55 - 0.7 * math.sqrt(max(0.0, 1.0 - a))


def sl_body(bm):
    ell(bm, (0, 0.0, 0.62), (1.55, 1.35, 0.62), seg=32)
    ell(bm, (0.1, 0.15, 1.05), (1.1, 1.0, 0.7), seg=28)
    ell(bm, (-0.6, 0.5, 1.3), (0.75, 0.6, 0.5))
    ell(bm, (0.75, 0.55, 1.1), (0.65, 0.55, 0.5))
    ell(bm, (0, -0.55, 0.95), (0.95, 0.7, 0.55), seg=28)
    ell(bm, (0, 0, 0.15), (1.95, 1.7, 0.2), seg=32)
    rnd = random.Random(5)
    for k in range(9):   # Pseudopodien am Boden
        a = k * 0.7 + rnd.random() * 0.3
        ell(bm, (math.cos(a) * 1.6, math.sin(a) * 1.4, 0.17), (0.6, 0.3, 0.14), rot=(0, 0, a))
    for (x, y, z) in ((0.75, -0.95, 0.95), (-0.9, -0.7, 0.8), (1.2, 0.1, 0.85), (-1.1, 0.6, 0.8), (0.2, -1.1, 0.5)):   # Tropfnasen
        seg(bm, (x, y, z), (x * 1.04, y * 1.04, 0.25), [0.17, 0.08, 0.05], n=6, nv=10)
        ell(bm, (x * 1.04, y * 1.04, 0.25), (0.075, 0.075, 0.09), seg=12)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def sl_big(p, nr):
    if p.y < -0.45:
        e = (p.x / 0.82) ** 2 + ((p.z - 0.8) / 0.3) ** 2
        if e < 1.7:
            m = 1.0 - sstep(0.55, 1.0, e)
            lip = sstep(0.9, 1.1, e) * (1.0 - sstep(1.1, 1.7, e))
            return -0.34 * m + 0.05 * lip
    return 0.0


def sl_disp(p, nr, O):
    d = 0.03 * noise.fractal(p * 2.2 + O[0], 0.5, 2.0, 3)
    dd, pts = noise.voronoi(p * 6.5 + O[1])
    pick = noise.noise(pts[0] * 5.0 + O[2])
    bub = 0.0
    if pick > 0.0:
        rr = dd[0] / (0.20 + 0.18 * pick)
        if rr < 1.0:
            bub = math.sqrt(1.0 - rr * rr)
            d += (0.012 + 0.035 * pick) * bub
    st = noise.noise(Vector((p.x * 14.0 + p.y * 5.0, p.y * 14.0 - p.x * 5.0, p.z * 1.5)) + O[3])
    d += 0.012 * st
    d += 0.008 * math.sin(p.z * 36.0 + noise.noise(p * 3.0 + O[4]) * 4.0)
    d += 0.003 * noise.noise(p * 45.0 + O[5])
    mouth = lip = 0.0
    if p.y < -0.45:
        e = (p.x / 0.82) ** 2 + ((p.z - 0.8) / 0.3) ** 2
        mouth = 1.0 - sstep(0.55, 1.0, e)
        lip = sstep(0.9, 1.1, e) * (1.0 - sstep(1.1, 1.7, e))
    return d, (mouth, bub, sstep(0.15, 0.7, st), lip, 0.0, 0.0)


def sl_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 2.0 + O[6], 0.5, 2.0, 3)
    base = lerp3((0.008, 0.02, 0.012), (0.034, 0.07, 0.02), t)
    up = clamp(nr.z)
    base = lerp3(base, (0.09, 0.16, 0.025), m[2] * 0.5 * (0.4 + 0.6 * up))
    base = lerp3(base, (0.05, 0.12, 0.05), m[1] * 0.55)
    base = lerp3(base, (0.14, 0.2, 0.02), 0.22 * up * clamp(noise.noise(p * 6.0 + O[7]) * 1.5))
    base = lerp3(base, (0.09, 0.12, 0.03), m[3] * 0.6)
    base = lerp3(base, (0.004, 0.006, 0.003), clamp(m[0] * 1.6))
    return base, (0.0, 0.0, 0.0)


def sl_skull(bm, put, c, s, rz):
    BONE, DARK = (0.12, 0.11, 0.07), (0.004, 0.004, 0.003)
    vs = []
    v1 = ell(bm, (0, 0, 0), (0.3, 0.36, 0.28), seg=16)
    put(v1, BONE)
    v2 = ell(bm, (0, -0.27, -0.13), (0.19, 0.17, 0.13), seg=12)
    put(v2, BONE)
    v3 = ell(bm, (0, -0.2, -0.26), (0.15, 0.17, 0.07), seg=12)
    put(v3, BONE)
    vs += v1 + v2 + v3
    for sx in (-1, 1):
        v = ell(bm, (sx * 0.12, -0.28, 0.03), (0.08, 0.06, 0.08), seg=10)
        put(v, DARK)
        vs += v
    for k in range(6):
        x = (k - 2.5) * 0.045
        v = seg(bm, (x, -0.4, -0.2), (x, -0.4, -0.29), [0.02, 0.0], n=3, nv=5)
        put(v, BONE)
        vs += v
    M = Matrix.Translation(c) @ Euler((0, 0, rz)).to_matrix().to_4x4() @ Matrix.Scale(s, 4)
    bmesh.ops.transform(bm, matrix=M, verts=vs)


def sl_details(bm, colored):
    put = make_put(bm, colored)
    TOOTH, BONE = (0.26, 0.24, 0.1), (0.17, 0.15, 0.09)
    SLIME, BUB = (0.02, 0.04, 0.02), (0.07, 0.15, 0.05)
    EYE, EGLOW = (0.42, 0.5, 0.03), (0.6, 0.78, 0.05)
    rnd = random.Random(11)
    # Zahnreihen im breiten Maul (unregelmaessig, teils abgebrochen)
    for row, sgn, N in ((0, -1, 14), (1, 1, 11)):
        for k in range(N):
            x = -0.77 + 1.54 * (k + rnd.random() * 0.5 - 0.25) / (N - 1.0)
            u = x / 0.82
            if abs(u) >= 0.97:
                continue
            ze = 0.8 - sgn * 0.3 * math.sqrt(1.0 - u * u)
            y = sl_fy(x, ze)
            ln = 0.07 + rnd.random() * 0.17
            if rnd.random() < 0.2:
                ln *= 0.4
            r = 0.028 + rnd.random() * 0.026
            tilt = (rnd.random() - 0.5) * 0.5
            d = Vector((tilt, -0.15, 1.0 if row == 1 else -1.0)).normalized()   # obere Reihe nach unten, untere nach oben
            p0 = Vector((x, y + 0.03, ze))
            put(tube(bm, [p0, p0 + d * ln * 0.5, p0 + d * ln], [r, r * 0.8, 0.0], 5), TOOTH if rnd.random() > 0.3 else lerp3(TOOTH, BONE, 0.6))
    # drei kranke Augen
    for dv, rad, tilt in (((-0.55, -1.0, 0.75), 0.19, 0.4), ((0.45, -0.95, 0.95), 0.15, -0.4), ((-0.05, -0.6, 1.35), 0.11, 0.0)):
        dn = Vector(dv).normalized()
        c = surf((0.1, 0.15, 1.05), (1.1, 1.0, 0.7), dv) - dn * 0.05
        put(ell(bm, c, (rad, rad, rad), seg=14), EYE, EGLOW)
        look = Vector((dn.x * 0.5, -1.0, dn.z * 0.3)).normalized()
        put(ell(bm, c + look * rad * 0.93, (0.03, 0.026, rad * 0.62), seg=10), (0.003, 0.004, 0.002))
        put(ell(bm, c + Vector((0, -0.02, rad * 0.62)), (rad * 1.2, rad * 1.0, rad * 0.55), rot=(0, tilt, 0), seg=12), SLIME)   # schwere, zornige Lider
    sl_skull(bm, put, surf((0, 0, 0.62), (1.55, 1.35, 0.62), (-0.9, -0.8, 0.45)) * 0.9 + Vector((0, 0, 0.08)), 1.1, -0.45)
    # versunkene Knochen
    for a, b in (((0.8, 0.1, 0.9), (1.55, -0.15, 1.35)), ((-0.6, 0.3, 1.0), (-1.5, 0.2, 1.2)), ((0.9, -0.6, 0.45), (1.55, -0.9, 0.62))):
        put(seg(bm, a, b, [0.05, 0.034, 0.05], n=5, nv=7), BONE)
        for e, rr in ((Vector(b), 0.075), (Vector(b) + Vector((0.04, 0.03, 0.0)), 0.06)):
            put(ell(bm, e, (rr, rr, rr), seg=8), BONE)
    for k in range(3):
        y = -0.35 + 0.35 * k
        put(curve3(bm, (1.3, y, 0.55), (2.05, y, 1.0 + 0.1 * k), (1.35, y, 1.6 - 0.1 * k), [0.035, 0.04, 0.03], n=7, nv=6), BONE)
    for k in range(13):   # Blasen
        dv = Vector((rnd.random() * 2 - 1, rnd.random() * 2 - 1, 0.25 + rnd.random() * 0.9))
        cc, rr = rnd.choice((((0, 0, 0.62), (1.55, 1.35, 0.62)), ((0.1, 0.15, 1.05), (1.1, 1.0, 0.7))))
        rb = 0.05 + rnd.random() * 0.07
        put(ell(bm, surf(cc, rr, dv) - dv.normalized() * rb * 0.35, (rb, rb, rb), seg=8), BUB, (0.05, 0.12, 0.0))


# ================================================================ PILZGOLEM
PZ_CAP = ((0.0, 0.05, 2.75), (1.3, 1.2, 0.55))


def pz_body(bm):
    ell(bm, (0, 0.05, 2.75), (1.3, 1.2, 0.55), seg=32)
    ell(bm, (0, 0.05, 2.53), (1.27, 1.17, 0.22), seg=32)
    for k in range(16):   # ausgefranster Hutrand
        a = k * math.pi * 2 / 16.0
        ell(bm, (1.22 * math.cos(a), 0.05 + 1.12 * math.sin(a), 2.47 + 0.05 * math.sin(k * 2.3)), (0.2, 0.2, 0.1), seg=12)
    ell(bm, (0, 0.05, 1.55), (0.62, 0.52, 0.75))
    ell(bm, (0, 0.15, 1.0), (0.55, 0.5, 0.55))
    ell(bm, (0, 0.25, 1.95), (0.5, 0.45, 0.35))
    ell(bm, (0, -0.45, 2.0), (0.38, 0.34, 0.3))
    ell(bm, (0, -0.68, 2.14), (0.34, 0.12, 0.09))
    ell(bm, (0, -0.75, 1.9), (0.08, 0.08, 0.09))
    ell(bm, (0.3, 0.45, 1.5), (0.22, 0.2, 0.2))
    ell(bm, (-0.35, 0.4, 1.1), (0.2, 0.18, 0.22))
    for sx in (-1, 1):
        ell(bm, (sx * 0.3, -0.62, 1.3), (0.2, 0.15, 0.22))
        seg(bm, (sx * 0.3, 0.1, 1.0), (sx * 0.55, -0.1, 0.45), [0.38, 0.34, 0.25], n=6, nv=12)
        rr = random.Random(3 + sx)
        for k in range(6):   # Wurzelfuesse
            a = k * 1.05 + rr.random() * 0.4 + (0.0 if sx > 0 else 0.5)
            curve3(bm, (sx * 0.55, -0.1, 0.4), (sx * 0.55 + math.cos(a) * 0.5, -0.1 + math.sin(a) * 0.5, 0.35), (sx * 0.55 + math.cos(a) * 0.85, -0.1 + math.sin(a) * 0.85, 0.03), [0.13, 0.08, 0.03], n=6, nv=8)
        ell(bm, (sx * 0.75, 0.0, 1.9), (0.28, 0.28, 0.3))
        seg(bm, (sx * 0.75, 0.0, 1.9), (sx * 1.05, -0.15, 1.2), [0.27, 0.23, 0.21], n=6, nv=12)
        ell(bm, (sx * 1.05, -0.15, 1.2), (0.2, 0.2, 0.2))
        seg(bm, (sx * 1.05, -0.15, 1.2), (sx * 1.1, -0.5, 0.55), [0.19, 0.2, 0.14], n=6, nv=12)
        for k in range(4):   # Wurzelfinger
            x = sx * 1.1 + (k - 1.5) * 0.12
            curve3(bm, (sx * 1.1, -0.5, 0.55), (x, -0.62, 0.3), (x * 1.0 + (k - 1.5) * 0.04, -0.85, 0.04), [0.075, 0.05, 0.0], n=6, nv=7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def pz_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.2, -0.76, 2.02))).length
        if r < 0.16:
            f = 1.0 - r / 0.16
            d -= 0.1 * f * f
    if p.y < -0.6 and abs(p.x) < 0.24:
        d -= 0.07 * (1.0 - sstep(0.0, 0.05, abs(p.z - 1.78 - 0.5 * p.x * p.x))) * (1.0 - sstep(0.14, 0.24, abs(p.x)))
    return d


def pz_disp(p, nr, O):
    capm = sstep(2.41, 2.55, p.z)
    d = 0.0
    cb = rot = gill = spot = bark = 0.0
    if capm > 0.0:
        w = p + Vector((noise.noise(p * 2.5 + O[0]), noise.noise(p * 2.5 + O[1]), noise.noise(p * 2.5 + O[2]))) * 0.06
        dd, pts = noise.voronoi(w * 2.4 + O[3])
        cb = max(0.0, 1.0 - (dd[1] - dd[0]) / 0.09)
        cb = cb * cb
        dd2, pts2 = noise.voronoi(w * 7.5 + O[4])
        cm = max(0.0, 1.0 - (dd2[1] - dd2[0]) / 0.1) ** 2 * sstep(-0.1, 0.3, noise.fractal(p * 1.3 + O[5], 0.5, 2.0, 2))
        cb = clamp(cb + cm * 0.7)
        d -= (0.034 * cb) * capm
        d += 0.008 * noise.fractal(p * 9.0 + O[6], 0.6, 2.2, 3) * capm
        dd3, pts3 = noise.voronoi(p * 12.0 + O[7])
        pk = noise.noise(pts3[0] * 6.0)
        if pk > 0.1 and nr.z > -0.2:
            rr = dd3[0] / 0.3
            if rr < 1.0:
                spot = math.sqrt(1.0 - rr * rr)
                d += 0.012 * spot * capm
        if nr.z < -0.25:   # Lamellen unter dem Hut
            ang = math.atan2(p.y - 0.05, p.x)
            rad = math.hypot(p.x, (p.y - 0.05) * 1.08)
            g = 0.5 + 0.5 * math.sin(ang * 70.0 + noise.noise(p * 3.0 + O[8]) * 0.8)
            gm = sstep(0.12, 0.25, rad) * (1.0 - sstep(1.2, 1.33, rad))
            gill = g * gm
            d -= 0.03 * (1.0 - g) * gm * capm
    wm = 1.0 - capm
    if wm > 0.0:
        q = Vector((p.x * 9.0, p.y * 9.0, p.z * 1.5))
        d += 0.03 * noise.fractal(q + O[9], 0.55, 2.2, 4) * wm
        dd, pts = noise.voronoi(Vector((p.x * 7.0, p.y * 7.0, p.z * 1.4)) + O[10])
        bk = max(0.0, 1.0 - (dd[1] - dd[0]) / 0.14)
        bark = bk * bk
        d -= 0.032 * bark * wm
        rt = noise.fractal(p * 1.7 + O[11], 0.5, 2.0, 3)
        rot = sstep(0.1, 0.45, rt)
        d -= 0.03 * sstep(0.5, 0.65, rt) * wm
        d += 0.004 * noise.noise(p * 30.0 + O[0]) * wm
    return d, (capm, cb, rot, gill, spot, bark)


def pz_col(p, nr, m, ao, cav, O):
    capm = m[0]
    t = 0.5 + 0.5 * noise.fractal(p * 2.0 + O[6], 0.5, 2.0, 3)
    cap = lerp3((0.095, 0.022, 0.02), (0.045, 0.016, 0.03), t)
    cap = lerp3(cap, (0.17, 0.06, 0.035), 0.4 * clamp(nr.z) * clamp(noise.noise(p * 5.0 + O[7]) + 0.3))
    cap = lerp3(cap, (0.30, 0.25, 0.15), clamp(m[1] * 1.6) * 0.8)
    cap = lerp3(cap, (0.32, 0.29, 0.17), clamp(m[4] * 1.4) * 0.8)
    gl = (0.0, 0.0, 0.0)
    if nr.z < -0.25:
        cap = lerp3(cap, lerp3((0.04, 0.025, 0.02), (0.22, 0.16, 0.1), m[3]), clamp((-nr.z - 0.25) * 2.5))
    if m[4] > 0.7 and noise.noise(p * 7.0 + O[3]) > 0.35:
        gl = (0.2, 0.8, 0.45)
        gl = mul3(gl, 0.35 * m[4])
    wd = lerp3((0.032, 0.025, 0.018), (0.075, 0.057, 0.038), t)
    wd = mul3(wd, 1.0 - 0.55 * m[5])
    wd = lerp3(wd, (0.012, 0.012, 0.008), m[2] * 0.85)
    ms = 0.9 * noise.fractal(p * 4.0 + O[2], 0.5, 2.0, 3) + 0.5 * clamp(nr.z) + 0.4 * (1.0 - ao) - 0.45
    mw = sstep(0.0, 0.3, ms)
    wd = lerp3(wd, lerp3((0.025, 0.055, 0.012), (0.06, 0.1, 0.025), 0.5 + 0.5 * noise.noise(p * 25.0 + O[1])), mw * 0.9)
    dl, _x = noise.voronoi(p * 20.0 + O[4])
    if dl[0] < 0.22 and nr.z > 0.0 and mw < 0.6 and noise.noise(p * 3.0 + O[5]) > 0.1:
        wd = lerp3(wd, (0.2, 0.23, 0.15), 0.6 * (1.0 - dl[0] / 0.22))
    return lerp3(wd, cap, capm), gl


def pz_toadstool(bm, put, pos, dv, sz, capc, stemc):
    dv = Vector(dv).normalized()
    pos = Vector(pos)
    put(seg(bm, pos, pos + dv * 0.25 * sz, [0.04 * sz, 0.03 * sz], n=3, nv=6), stemc)
    put(ell(bm, pos + dv * 0.27 * sz, (0.14 * sz, 0.14 * sz, 0.06 * sz), rot=rot_to(dv), seg=10), capc)


def pz_details(bm, colored):
    put = make_put(bm, colored)
    WOOD, CAPC, STEM, BRK = (0.035, 0.027, 0.02), (0.14, 0.03, 0.025), (0.24, 0.2, 0.13), (0.1, 0.07, 0.045)
    EYE, EG = (0.12, 0.4, 0.2), (0.22, 0.8, 0.38)
    rnd = random.Random(21)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.2, -0.74, 2.02), (0.075, 0.05, 0.065), seg=12), EYE, EG)
        put(curve3(bm, (sx * 0.8, 0.0, 2.05), (sx * 1.0, 0.0, 2.1), (sx * 0.95, 0.1, 1.95), [0.1, 0.07, 0.0], n=5, nv=6), WOOD)
        for k in range(5):   # Holzsplitter-Zaehne
            x = sx * (0.03 + 0.045 * k)
            if k == 0 and sx == 1:
                continue
            for row, dz in ((0, -1.0), (1, 1.0)):
                z0 = 1.78 + 0.5 * x * x + dz * -0.045
                ln = 0.05 + rnd.random() * 0.06
                p0 = Vector((x, -0.8, z0))
                put(tube(bm, [p0, p0 + Vector((0, -0.01, dz * -ln * 0.5)), p0 + Vector((0, -0.02, dz * -ln))], [0.022, 0.018, 0.0], 5), (0.22, 0.18, 0.11))
    for k in range(4):   # Wurzelbart am Kinn
        x = (k - 1.5) * 0.09
        put(curve3(bm, (x, -0.74, 1.6), (x * 1.5, -0.8, 1.35), (x * 2.0, -0.78, 1.0 - 0.1 * (k % 2)), [0.035, 0.025, 0.0], n=6, nv=5), WOOD)
    for pos, dv, sz in (((0.3, 0.7, 1.7), (0.2, 1, 0.5), 1.0), ((-0.4, 0.65, 1.4), (-0.3, 1, 0.2), 0.8), ((0.5, 0.55, 1.0), (0.5, 1, 0.1), 1.1), ((1.0, 0.1, 1.5), (1, 0.1, 0.8), 0.9), ((-1.0, 0.1, 1.45), (-1, 0.1, 0.8), 1.0), ((-0.55, 0.0, 0.8), (-1, 0, 0.4), 0.7)):
        pz_toadstool(bm, put, pos, dv, sz, CAPC, STEM)
    for dv in ((0.4, 0.2, 1), (-0.5, 0.1, 1), (0.1, -0.5, 1.2), (0.7, 0.5, 0.9), (-0.6, -0.4, 1)):
        pz_toadstool(bm, put, surf(PZ_CAP[0], PZ_CAP[1], dv) - Vector(dv).normalized() * 0.04, dv, 0.8 + rnd.random() * 0.4, CAPC, STEM)
    for c, r, dv in (((0.5, 0.05, 1.7), (0.2, 0.52, 0.75), (0.8, 0.4, 0.2)), ((-0.62, 0.0, 1.45), (0.5, 0.5, 0.7), (-1, 0.1, 0.1)), ((0.0, 0.5, 1.2), (0.55, 0.5, 0.55), (0, 1, 0.1)), ((0.58, 0.2, 1.1), (0.55, 0.5, 0.55), (1, 0.2, 0.1))):
        pp = Vector(c) + Vector(dv).normalized() * 0.1
        put(ell(bm, pp, (0.2, 0.16, 0.045), rot=rot_to(dv), seg=10), BRK)   # Baumschwaemme
    for k in range(10):   # schwebende Sporen
        a = rnd.random() * 6.28
        rr = 0.9 + rnd.random() * 0.6
        put(ell(bm, (math.cos(a) * rr, math.sin(a) * rr * 0.9, 1.3 + rnd.random() * 1.8), (0.025, 0.025, 0.025), seg=6), (0.15, 0.6, 0.3), (0.3, 1.0, 0.5))


# ================================================================ GLUTKAEFER
def bt_legs():
    L = []
    for sx in (-1, 1):
        for (y, dk, da, df) in ((-0.65, -0.4, -0.85, -1.0), (0.2, 0.0, -0.1, -0.05), (1.1, 0.4, 0.9, 1.05)):
            C = Vector((sx * 0.7, y, 0.95))
            K = Vector((sx * 1.35, y + dk, 1.35))
            A = Vector((sx * 1.75, y + da, 0.55))
            F = Vector((sx * 1.9, y + df, 0.0))
            L.append((sx, C, K, A, F))
    return L


BT_KNEES = [L[2] for L in bt_legs()]


def bt_body(bm):
    for sx in (-1, 1):
        ell(bm, (sx * 0.5, 0.95, 1.35), (0.62, 1.55, 0.8), seg=32, rot=(-0.06, 0, sx * 0.04))
        ell(bm, (sx * 0.62, -0.55, 1.2), (0.3, 0.55, 0.35))
        curve3(bm, (sx * 0.5, -0.95, 1.5), (sx * 0.8, -1.25, 1.65), (sx * 0.78, -1.55, 2.05), [0.1, 0.07, 0.0], n=7, nv=8)
        curve3(bm, (sx * 0.22, -1.75, 0.82), (sx * 0.85, -2.15, 0.9), (sx * 0.28, -2.55, 0.95), [0.15, 0.12, 0.0], n=9, nv=10)   # Mandibeln
    ell(bm, (0, 0.7, 0.95), (0.95, 1.3, 0.45))
    ell(bm, (0, -0.55, 1.35), (0.95, 0.8, 0.6), seg=28)
    ell(bm, (0, -1.3, 1.0), (0.52, 0.5, 0.42), seg=24)
    ell(bm, (0, -1.65, 0.9), (0.36, 0.25, 0.25))
    curve3(bm, (0, -1.35, 1.3), (0, -1.95, 1.9), (0, -1.75, 2.6), [0.18, 0.11, 0.0], n=10, nv=10)   # Stirnhorn
    for (sx, C, K, A, F) in bt_legs():
        ell(bm, C, (0.3, 0.3, 0.3), seg=12)
        seg(bm, C, K, [0.25, 0.3, 0.22], n=6, nv=12)
        ell(bm, K, (0.27, 0.27, 0.27), seg=12)
        seg(bm, K, A, [0.2, 0.17, 0.12], n=6, nv=10)
        ell(bm, A, (0.15, 0.15, 0.15), seg=10)
        seg(bm, A, F, [0.1, 0.08, 0.045], n=5, nv=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def bt_disp(p, nr, O):
    ax = abs(p.x)
    d = 0.0
    shell = sstep(0.0, 0.3, nr.z) * sstep(0.9, 1.2, p.z)
    el = sstep(-0.15, 0.15, p.y) * sstep(1.25, 1.5, p.z)
    gr = 0.0
    if el > 0.0:
        s = abs(((ax + 0.02 * noise.noise(p * 4.0 + O[0])) * 7.0) % 1.0 - 0.5) * 2.0
        gr = sstep(0.82, 1.0, s)
        d -= 0.011 * gr * el
    dd, pts = noise.voronoi(p * 24.0 + O[1])
    pit = 0.0
    if dd[0] < 0.16 and noise.noise(pts[0] * 5.0) > -0.1:
        pit = 1.0 - dd[0] / 0.16
        d -= 0.008 * pit * shell
    d += 0.003 * noise.fractal(p * 14.0 + O[6], 0.5, 2.2, 3) + 0.0015 * noise.noise(p * 40.0)
    n1 = noise.noise(p * 4.5 + O[2])
    n2 = noise.noise(p * 7.0 + O[3])
    sc = max(1.0 - sstep(0.0, 0.03, abs(n1)), 1.0 - sstep(0.0, 0.025, abs(n2)))
    d -= 0.005 * sc
    dn = sstep(0.55, 0.72, noise.fractal(p * 1.3 + O[4], 0.5, 2.0, 2))
    d -= 0.03 * dn
    if p.y < -0.1 and p.z > 1.3 and p.y > -1.2:
        d += 0.006 * math.sin((p.y + p.x * p.x * 0.3) * 55.0)
    seam = (1.0 - sstep(0.0, 0.035, ax)) * (1.0 if (p.y > 0.0 and p.z > 1.3) else 0.0)
    gy = p.y - (0.02 + 0.15 * p.x * p.x)
    gap = (1.0 - sstep(0.0, 0.035, abs(gy))) * sstep(1.25, 1.45, p.z) * (1.0 if nr.z > -0.1 else 0.0)
    d -= 0.03 * seam + 0.035 * gap
    if p.z < 1.7 and ax > 1.0:   # Beine: laengs gerillt
        d += 0.01 * abs(noise.noise(Vector((p.x * 3.0, p.y * 12.0, p.z * 3.0)) + O[5]))
    gz = sstep(0.38, 0.6, noise.fractal(p * 1.6 + O[5], 0.5, 2.0, 2))
    gl = (1.0 - sstep(0.0, 0.02, ax)) * seam * gz + (1.0 - sstep(0.0, 0.02, abs(gy))) * gap * gz
    for K in BT_KNEES:
        r = (p - K).length
        if r < 0.3 and noise.noise(p * 12.0 + O[1]) > 0.62:   # nur vereinzelte Glutrisse am Knie
            gl = max(gl, 0.6 * (1.0 - r / 0.3))
    return d, (seam, gap, sc, dn, pit, clamp(gl))


def bt_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 3)
    base = lerp3((0.018, 0.014, 0.013), (0.05, 0.034, 0.028), t)
    base = mul3(base, 1.0 - 0.5 * m[4])
    base = lerp3(base, (0.075, 0.042, 0.03), m[3] * 0.55)
    base = lerp3(base, (0.17, 0.14, 0.12), m[2] * 0.6)
    ax = abs(p.x)
    heat = 0.0
    if p.z > 1.3 and nr.z > -0.1:
        heat = max(clamp(1.0 - ax / 0.22), clamp(1.0 - abs(p.y - (0.02 + 0.15 * p.x * p.x)) / 0.22)) * 0.5
    base = lerp3(base, (0.2, 0.045, 0.01), heat)
    base = lerp3(base, (0.004, 0.003, 0.002), clamp((m[0] + m[1]) * 1.2))
    if p.y < -1.35 and p.z > 1.6 or p.y < -1.85:
        base = lerp3(base, (0.075, 0.058, 0.042), 0.7)
    glow = mul3((1.0, 0.27, 0.03), m[5])
    return base, glow


def bt_details(bm, colored):
    put = make_put(bm, colored)
    HORN, SPINE, EYEC, EG = (0.07, 0.055, 0.04), (0.06, 0.045, 0.038), (0.2, 0.03, 0.01), (0.9, 0.22, 0.03)
    rnd = random.Random(31)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.45, -1.45, 1.17), (0.1, 0.13, 0.1), seg=14), (0.05, 0.012, 0.006), mul3(EG, 0.1))
        for t in (0.35, 0.55, 0.75):   # Zacken innen an den Mandibeln
            a, b, c = Vector((sx * 0.22, -1.75, 0.82)), Vector((sx * 0.85, -2.15, 0.9)), Vector((sx * 0.28, -2.55, 0.95))
            P = a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t
            put(tube(bm, [P - Vector((sx * 0.05, 0, 0)), P - Vector((sx * 0.17, 0.0, -0.02)), P - Vector((sx * 0.26, -0.03, 0.0))], [0.06, 0.04, 0.0], 6), HORN)
        for k in range(3):   # Dornen am Fluegelrand
            y = 0.2 + 0.9 * k
            put(tube(bm, [Vector((sx * 1.05, y, 1.35)), Vector((sx * 1.2, y + 0.1, 1.45)), Vector((sx * 1.35, y + 0.22, 1.6))], [0.075, 0.05, 0.0], 6), SPINE)
    for (sx, C, K, A, F) in bt_legs():
        tv = A - K
        perp = tv.cross(Vector((0, 0, 1))).normalized()
        if perp.x * sx < 0:
            perp = -perp
        for k in range(4):
            t = 0.2 + 0.22 * k
            P = K + tv * t
            dv = (perp * 0.7 + Vector((0, 0, 0.55)) + Vector((0, (1 if F.y > C.y else -1) * 0.1, 0))).normalized()
            ln = 0.2 + 0.08 * rnd.random()
            put(tube(bm, [P, P + dv * ln * 0.5, P + dv * ln], [0.045, 0.035, 0.0], 5), SPINE)
        dv = Vector((sx * 0.35, 0.0, 1.0)).normalized()
        put(tube(bm, [K, K + dv * 0.14, K + dv * 0.3], [0.09, 0.06, 0.0], 6), HORN)
        fw = Vector((0.0, 1.0 if F.y > C.y else -1.0, 0.0))
        put(tube(bm, [F + Vector((0, 0, 0.04)), F + fw * 0.1 + Vector((sx * 0.06, 0, 0.03)), F + fw * 0.2 + Vector((sx * 0.1, 0, 0.0))], [0.045, 0.035, 0.0], 5), HORN)


# ================================================================ MOORKROETE
def td_body(bm):
    ell(bm, (0, 0.35, 1.0), (1.3, 1.35, 0.9), seg=32)
    ell(bm, (0, 0.55, 1.45), (1.05, 1.0, 0.5), seg=28)
    ell(bm, (0, 0.2, 0.65), (1.2, 1.2, 0.5))
    ell(bm, (0, -0.95, 1.15), (1.05, 0.8, 0.58), seg=28)
    ell(bm, (0, -1.55, 1.05), (0.7, 0.35, 0.38))
    ell(bm, (0, -1.35, 0.82), (0.85, 0.55, 0.25))
    ell(bm, (0, -1.0, 0.62), (0.7, 0.55, 0.4))
    for sx in (-1, 1):
        ell(bm, (sx * 0.55, -0.95, 1.62), (0.3, 0.28, 0.26))
        ell(bm, (sx * 0.6, -1.0, 1.74), (0.36, 0.3, 0.14))
        ell(bm, (sx * 0.9, -0.25, 1.45), (0.35, 0.6, 0.28))
        ell(bm, (sx * 1.05, -0.35, 1.0), (0.5, 0.5, 0.5))
        seg(bm, (sx * 1.05, -0.35, 1.0), (sx * 1.4, -0.75, 0.7), [0.38, 0.32, 0.3], n=6, nv=12)
        ell(bm, (sx * 1.4, -0.75, 0.7), (0.3, 0.3, 0.3), seg=14)
        seg(bm, (sx * 1.4, -0.75, 0.7), (sx * 1.35, -1.25, 0.2), [0.3, 0.24, 0.2], n=6, nv=12)
        ell(bm, (sx * 1.35, -1.45, 0.1), (0.3, 0.38, 0.1), seg=16)
        for k in range(4):
            x = sx * 1.35 + (k - 1.5) * 0.17
            seg(bm, (sx * 1.35 + (k - 1.5) * 0.1, -1.55, 0.1), (x, -1.95, 0.06), [0.08, 0.055, 0.045], n=5, nv=8)
            ell(bm, (x, -1.97, 0.06), (0.075, 0.075, 0.045), seg=8)
        ell(bm, (sx * 1.25, 0.75, 0.85), (0.6, 1.0, 0.7), seg=28)
        seg(bm, (sx * 1.35, 1.2, 0.5), (sx * 1.7, 0.1, 0.25), [0.32, 0.26, 0.17], n=7, nv=12)
        ell(bm, (sx * 1.7, 0.1, 0.25), (0.2, 0.2, 0.18), seg=12)
        ell(bm, (sx * 1.65, -0.5, 0.1), (0.3, 0.75, 0.1), seg=16)
        for k in range(5):
            x = sx * 1.65 + (k - 2) * 0.2
            seg(bm, (sx * 1.65 + (k - 2) * 0.1, -1.0, 0.09), (x, -1.62, 0.06), [0.085, 0.06, 0.05], n=5, nv=8)
            ell(bm, (x, -1.65, 0.06), (0.08, 0.08, 0.045), seg=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def td_zm(x):
    return 0.95 - 0.2 * x * x


def td_big(p, nr):
    if p.y < -0.55 and abs(p.x) < 1.15:
        g = 1.0 - sstep(0.0, 0.04, abs(p.z - td_zm(p.x)))
        if g > 0.0:
            return -0.1 * g
    return 0.0


def td_disp(p, nr, O):
    d = 0.012 * noise.fractal(p * 3.0 + O[0], 0.5, 2.0, 3)
    dd, pts = noise.voronoi(p * 6.0 + O[1])
    pk = noise.noise(pts[0] * 4.0 + O[2])
    zone = sstep(-0.2, 0.35, noise.fractal(p * 1.2 + O[3], 0.5, 2.0, 2))
    top = sstep(-0.1, 0.3, nr.z)
    wart = 0.0
    rw = 0.36 + 0.14 * pk
    if dd[0] < rw and pk > -0.6:
        wart = math.sqrt(1.0 - (dd[0] / rw) ** 2)
        d += 0.05 * (0.5 + pk) * wart * (0.3 + 0.7 * zone) * (0.35 + 0.65 * top)
    dd2, pts2 = noise.voronoi(p * 14.0 + O[4])
    sm = 0.0
    if dd2[0] < 0.42 and noise.noise(pts2[0] * 5.0) > -0.3:
        sm = math.sqrt(1.0 - (dd2[0] / 0.42) ** 2)
        d += 0.016 * sm
    d += 0.012 * noise.noise(Vector((p.x * 3.0, p.y * 3.0, p.z * 9.0)) + O[5])
    d += 0.0025 * noise.noise(p * 40.0 + O[6])
    mg = 0.0
    if p.y < -0.55 and abs(p.x) < 1.15:
        mg = 1.0 - sstep(0.0, 0.04, abs(p.z - td_zm(p.x)))
        d -= 0.012 * mg
    spot = sstep(0.12, 0.3, noise.fractal(p * 1.8 + O[7], 0.5, 2.0, 3))
    return d, (wart, mg, zone, spot, sm, 0.0)


def td_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 2.0 + O[6], 0.5, 2.0, 3)
    base = lerp3((0.05, 0.058, 0.02), (0.11, 0.09, 0.036), t)
    base = lerp3(base, (0.012, 0.014, 0.006), m[3] * 0.85)
    base = lerp3(base, (0.17, 0.13, 0.06), clamp(m[0] * 0.6 + m[4] * 0.25) * 0.5)
    belly = clamp((-nr.z - 0.05) * 2.2) + clamp((0.42 - p.z) * 2.0) + (clamp((0.85 - p.z) * 2.0) if p.y < -0.65 else 0.0)
    base = lerp3(base, (0.2, 0.19, 0.085), clamp(belly) * 0.8 * (0.6 + 0.4 * noise.noise(p * 8.0 + O[2])))
    base = lerp3(base, (0.003, 0.003, 0.002), clamp(m[1] * 1.4))
    return base, (0.0, 0.0, 0.0)


def td_details(bm, colored):
    put = make_put(bm, colored)
    SKIN, BONE = (0.03, 0.035, 0.014), (0.2, 0.18, 0.1)
    EYE, EG = (0.7, 0.5, 0.02), (0.75, 0.55, 0.0)
    for sx in (-1, 1):
        c = Vector((sx * 0.58, -1.08, 1.76))
        put(ell(bm, c, (0.2, 0.2, 0.2), seg=18), EYE, EG)
        look = Vector((sx * 0.25, -0.9, 0.35)).normalized()
        put(ell(bm, c + look * 0.19, (0.024, 0.03, 0.15), seg=10), (0.003, 0.003, 0.002))
        put(ell(bm, c + Vector((sx * 0.02, 0.0, 0.14)), (0.25, 0.23, 0.1), seg=12), SKIN)   # schwere Oberlider
        put(curve3(bm, (sx * 0.28, -1.64, 0.9), (sx * 0.34, -1.74, 1.1), (sx * 0.3, -1.68, 1.4), [0.05, 0.04, 0.0], n=6, nv=6), BONE)   # Unterkiefer-Hauer
        put(curve3(bm, (sx * 0.5, -1.55, 0.7), (sx * 0.52, -1.7, 0.5), (sx * 0.5, -1.65, 0.25), [0.03, 0.025, 0.0], n=5, nv=5), (0.05, 0.1, 0.04))   # Schleimfaden


# ================================================================ Konfiguration
MS = {
    "schleim": dict(name="Schleim", x=4.0, body=sl_body, big=sl_big, disp=sl_disp, col=sl_col, details=sl_details, rough=0.22, ems=2.4, vox=(0.008, 0.009, 0.0105, 0.013), edge=(0.0, 0.0, 0.0), edge_k=0.0, ao=0.7, glass=True),
    "pilzgolem": dict(name="Pilzgolem", x=8.0, body=pz_body, big=pz_big, disp=pz_disp, col=pz_col, details=pz_details, rough=0.86, ems=2.6, vox=(0.008, 0.009, 0.0105, 0.013), edge=(0.17, 0.13, 0.09), edge_k=0.4, ao=0.8),
    "glutkaefer": dict(name="Glutkaefer", x=12.0, body=bt_body, big=None, disp=bt_disp, col=bt_col, details=bt_details, rough=0.38, ems=3.0, vox=(0.008, 0.009, 0.0105, 0.013), edge=(0.2, 0.17, 0.14), edge_k=0.5, ao=0.75),
    "moorkroete": dict(name="Moorkroete", x=16.0, body=td_body, big=td_big, disp=td_disp, col=td_col, details=td_details, rough=0.3, ems=2.4, vox=(0.008, 0.009, 0.0105, 0.013), edge=(0.0, 0.0, 0.0), edge_k=0.0, ao=0.75),
}
ORDER = ["schleim", "pilzgolem", "glutkaefer", "moorkroete"]
IDX = int(SC.get("e1a_idx", 0))
STOP = min(int(SC.get("e1a_stop", IDX + 1)), len(ORDER))   # bis (exklusiv) welchem Index in diesem Lauf gebaut wird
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
    md.use_symmetry = KEY != "schleim"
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
        bmp.inputs["Strength"].default_value = 0.5 if S.get("glass") else 0.9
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
    if KEY == "schleim":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\schleim.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    elif KEY == "pilzgolem":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\pilzgolem.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    elif KEY == "glutkaefer":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\glutkaefer.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    else:
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\moorkroete.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    low.location = LOC
    return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}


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
    SC["e1a_idx"] = IDX
result = {"next_idx": IDX, "seconds": round(time.time() - T0, 1), "info": infos if infos else "nichts zu tun; scene['e1a_idx'] / ['e1a_stop'] setzen"}
