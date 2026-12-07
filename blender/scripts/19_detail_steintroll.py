import bpy
import bmesh
import math
import random
import time
from mathutils import Vector, Matrix, Euler, noise
from mathutils.bvhtree import BVHTree

# 19_detail_steintroll.py - Pump & Smash: Test-Neubau "Steintroll" mit echtem Oberflaechendetail (Dark Fantasy).
#
# WEG (fuer alle 24 Monster wiederverwendbar), jeder Lauf dieses Skripts fuehrt EINE Phase aus und schaltet
# scene["dt_phase"] weiter (shape -> detail -> paint -> low -> bake -> final -> preview -> done):
#   shape  : Blockout (Ellipsoide + gebogene Roehren) in EINEM bmesh -> zwei Voxel-Remeshes:
#            DT_High0 (fein, ~6 mm, ca. 0.5-1 Mio Dreiecke) und DT_Body (grob, 12 mm, Quelle fuer das Spielmodell).
#   detail : Python-Displacement auf DT_High0 (noise.voronoi = Risse + Platten, Strata-Schichten, Fraktal-Rauheit,
#            Augenhoehlen, Maul, Narben). Masken werden als Attribute gespeichert (m_*).
#   paint  : Vertexfarben "Color" (Basalt/Schiefer, Strata, Risse, AO, Kavitaet, Kantenabrieb, Moos/Flechten, Narben)
#            und "Glow" (Glutrisse, Augen); dann Details (Augen, Hauer, Zaehne, Krallen, Hoerner, Rueckenstacheln,
#            Kristalle) als eigene Geometrie angefuegt -> DT_High.
#   low    : DT_Body per Decimate (symmetrisch) auf ~9k Dreiecke + dieselben Details = Spielmodell (~12k), Smart-UV.
#   bake   : Cycles kurz an: Normal (High->Low), Basisfarbe + Glow (EMIT aus Vertexfarben), danach Mikro-Normal
#            (Poren/Kratzer als Bump ueber die gebackene Normal-Map, nochmals gebacken). Render-Engine zurueck.
#   final  : Material (Basecolor + Normal + Emission), Bilder packen, Zwischenobjekte loeschen, GLB-Export.
#   preview: Vorher-Nachher-Render (temporaere Kamera/Lichter, alles zurueckgesetzt).
# Neu starten: scene["dt_phase"] = "shape" setzen. Nichts ausserhalb COL_DetailTest wird veraendert.

# Pfade stehen als String-Konstanten direkt an den Aufrufen (Export: models/steintroll.glb, Vorschau: blender/renders/...).
LOW_NAME = "SM_Monster_Steintroll_Detail"
TEX = 1024
LOW_TARGET = 12000
GAIN = 1.0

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


def clean_all():
    for ob in list(COL.objects):
        if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
            continue   # andere Detail-Monster in COL_DetailTest bleiben
        me = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    for m in list(bpy.data.materials):
        if m.name.startswith(("MAT_DT_", "MAT_DT")):
            bpy.data.materials.remove(m)
    for im in list(bpy.data.images):
        if im.name.startswith(("DT_", "T_Steintroll")):
            bpy.data.images.remove(im)


# ---------------------------------------------------------------- Anatomie: Blockout
def build_body(bm):
    """Gebueckter Basalt-Koloss: Buckel, Nackenwulst, lange Arme bis zum Boden, kurze krumme Beine, Unterbiss."""
    ell(bm, (0, 0.45, 1.0), (0.62, 0.5, 0.42))                       # Becken
    ell(bm, (0, 0.1, 1.42), (0.8, 0.62, 0.62))                       # Bauch
    ell(bm, (0, 0.0, 1.88), (1.0, 0.72, 0.62), rot=(-0.15, 0, 0))    # Brustkorb
    ell(bm, (0, 0.40, 2.15), (0.95, 0.62, 0.5), rot=(-0.3, 0, 0))    # Rueckenbuckel
    ell(bm, (0, -0.22, 2.22), (0.6, 0.46, 0.4))                      # Nacken / Trapez
    ell(bm, (0, -0.72, 2.12), (0.4, 0.44, 0.34))                     # Schaedel
    ell(bm, (0, -1.0, 2.27), (0.24, 0.14, 0.085))                    # Brauenbogen Mitte
    ell(bm, (0, -0.98, 1.86), (0.3, 0.3, 0.14))                      # Kiefer
    ell(bm, (0, -1.2, 1.88), (0.2, 0.14, 0.12))                      # Kinn (Unterbiss)
    ell(bm, (0, -1.13, 2.08), (0.085, 0.09, 0.075))                  # Nase
    ell(bm, (0, 0.72, 2.4), (0.3, 0.24, 0.2), rot=(0.3, 0, 0.4))     # Rueckenfels
    for sx in (-1, 1):
        ell(bm, (sx * 0.2, -0.98, 2.27), (0.2, 0.15, 0.09), rot=(0, 0, sx * 0.35))   # Brauen
        ell(bm, (sx * 0.3, -0.94, 2.0), (0.15, 0.16, 0.11))                          # Wangenknochen
        ell(bm, (sx * 0.25, -0.8, 1.9), (0.2, 0.25, 0.14))                           # Kiefermuskel
        ell(bm, (sx * 0.45, -0.58, 1.95), (0.34, 0.2, 0.3), rot=(0.2, sx * 0.3, sx * 0.4))   # Brustplatte
        ell(bm, (sx * 0.5, -0.45, 1.45), (0.3, 0.22, 0.26), rot=(0.1, sx * -0.3, sx * 0.3))  # Bauchplatte
        # Arm
        ell(bm, (sx * 1.05, -0.05, 2.05), (0.55, 0.5, 0.46))                         # Schulter
        ell(bm, (sx * 1.12, 0.0, 2.36), (0.42, 0.38, 0.2), rot=(0, sx * 0.35, 0))    # Schulterplatte
        seg(bm, (sx * 1.1, -0.05, 1.95), (sx * 1.3, -0.4, 1.15), [0.42, 0.4, 0.3], n=7, nv=14)
        ell(bm, (sx * 1.3, -0.4, 1.13), (0.3, 0.3, 0.28))                            # Ellbogen
        seg(bm, (sx * 1.3, -0.4, 1.13), (sx * 1.32, -0.82, 0.48), [0.3, 0.38, 0.27, 0.24], n=7, nv=14)
        ell(bm, (sx * 1.34, -0.62, 0.9), (0.18, 0.26, 0.24), rot=(0.3, 0, 0))        # Unterarmplatte
        ell(bm, (sx * 1.32, -0.9, 0.3), (0.38, 0.36, 0.3))                           # Faust
        ell(bm, (sx * 1.32, -0.8, 0.5), (0.3, 0.3, 0.2))                             # Handruecken
        for k in range(4):
            ell(bm, (sx * 1.32 + (k - 1.5) * 0.16, -1.15, 0.3), (0.11, 0.1, 0.1), seg=14)   # Knoechel
        # Bein
        ell(bm, (sx * 0.5, 0.45, 0.95), (0.42, 0.4, 0.42))
        seg(bm, (sx * 0.5, 0.4, 0.95), (sx * 0.62, 0.1, 0.6), [0.42, 0.38, 0.3], n=6, nv=14)
        ell(bm, (sx * 0.62, 0.08, 0.58), (0.28, 0.26, 0.26))
        ell(bm, (sx * 0.64, -0.12, 0.64), (0.2, 0.14, 0.2), rot=(0.2, 0, 0))        # Kniescheibe aus Fels
        seg(bm, (sx * 0.62, 0.08, 0.58), (sx * 0.6, -0.12, 0.2), [0.28, 0.3, 0.24], n=6, nv=14)
        ell(bm, (sx * 0.6, -0.3, 0.15), (0.34, 0.55, 0.15), seg=20)                  # Fuss
        for k in range(3):
            ell(bm, (sx * 0.6 + (k - 1) * 0.2, -0.78, 0.1), (0.13, 0.16, 0.1), seg=14)   # Zehen
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def build_details(bm, colored):
    """Eigene Geometrie (nicht im Voxel-Remesh): Augen, Hauer, Zaehne, Krallen, Hoerner, Stacheln, Kristalle.
    colored=True: setzt Vertexfarben 'Color' + 'Glow' (nur fuers Hochaufloesende)."""
    cl = bm.verts.layers.float_color.get("Color") if colored else None
    gl = bm.verts.layers.float_color.get("Glow") if colored else None

    def put(vs, col, glow=(0.0, 0.0, 0.0)):
        if cl is None:
            return
        for v in vs:
            k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
            v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
            v[gl] = (glow[0], glow[1], glow[2], 1.0)

    ROCK = (0.045, 0.047, 0.053)
    BONE = (0.20, 0.17, 0.12)
    HORN = (0.035, 0.033, 0.032)
    EMB = (1.0, 0.27, 0.03)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.17, -1.03, 2.13), (0.09, 0.055, 0.06), rot=(0, 0, sx * 0.25), seg=14), (0.5, 0.1, 0.02), EMB)   # Augen
        put(curve3(bm, (sx * 0.19, -1.2, 1.9), (sx * 0.31, -1.38, 2.05), (sx * 0.26, -1.3, 2.45), [0.085, 0.065, 0.0], n=7, nv=8), BONE)   # Hauer
        put(curve3(bm, (sx * 0.34, -0.84, 2.36), (sx * 0.68, -0.86, 2.56), (sx * 0.62, -0.55, 3.02), [0.12, 0.09, 0.0], n=8, nv=8), HORN)   # Hoerner
        for k in range(3):   # Krallen Hand
            x = sx * 1.32 + (k - 1) * 0.2
            put(curve3(bm, (x, -1.12, 0.3), (x, -1.4, 0.2), (x, -1.52, 0.02), [0.075, 0.055, 0.0], n=6, nv=7), HORN)
        for k in range(3):   # Krallen Fuss
            x = sx * 0.6 + (k - 1) * 0.2
            put(curve3(bm, (x, -0.86, 0.12), (x, -1.0, 0.1), (x, -1.12, 0.03), [0.07, 0.05, 0.0], n=5, nv=7), HORN)
        put(curve3(bm, (sx * 1.5, -0.4, 1.15), (sx * 1.7, -0.4, 1.25), (sx * 1.95, -0.36, 1.45), [0.13, 0.09, 0.0], n=6, nv=6), ROCK)   # Ellbogendorn
        put(curve3(bm, (sx * 1.1, 0.05, 2.45), (sx * 1.2, 0.05, 2.7), (sx * 1.3, 0.0, 2.95), [0.14, 0.1, 0.0], n=6, nv=6), ROCK)   # Schulterstachel
        put(curve3(bm, (sx * 0.8, 0.35, 2.45), (sx * 0.9, 0.4, 2.7), (sx * 0.95, 0.45, 2.88), [0.11, 0.08, 0.0], n=6, nv=6), ROCK)
    for k in range(6):   # Zaehne Unterkiefer
        x = (k - 2.5) * 0.065
        put(seg(bm, (x, -1.32, 1.93), (x, -1.33, 2.05), [0.03, 0.0], n=3, nv=6), BONE)
    for p, d, ln, r in (((0, 0.2, 2.5), (0, 0.5, 0.85), 0.42, 0.09), ((0, 0.52, 2.5), (0, 0.7, 0.7), 0.42, 0.09), ((0, 0.78, 2.25), (0, 0.9, 0.4), 0.38, 0.09),
                        ((0, 0.85, 1.9), (0, 1.0, 0.25), 0.3, 0.08), ((0, 0.78, 1.5), (0, 1.0, 0.0), 0.26, 0.07),
                        ((0.45, 0.48, 2.5), (0.5, 0.5, 0.7), 0.32, 0.075), ((-0.45, 0.48, 2.5), (-0.5, 0.5, 0.7), 0.32, 0.075)):
        d = Vector(d).normalized()
        put(tube(bm, [Vector(p), Vector(p) + d * ln * 0.55, Vector(p) + d * ln], [r, r * 0.75, 0.0], 5), ROCK)
    for base, dirs in (((0.38, 0.62, 2.5), ((0.2, 0.3, 1), (0.6, 0.1, 0.8), (-0.2, 0.2, 1.1))), ((-0.95, 0.1, 2.5), ((-0.2, 0.0, 1), (-0.6, 0.1, 0.7), (0.1, 0.2, 1.1)))):   # Kristalle
        for d in dirs:
            d = Vector(d).normalized()
            p = Vector(base)
            put(tube(bm, [p, p + d * 0.16, p + d * 0.26], [0.045, 0.045, 0.0], 6), (0.9, 0.4, 0.1), (0.9, 0.26, 0.04))


# ---------------------------------------------------------------- Phase 1: shape
def phase_shape():
    clean_all()
    bm = bmesh.new()
    build_body(bm)
    me = bpy.data.meshes.new("DT_Block")
    bm.to_mesh(me)
    bm.free()
    area = sum(p.area for p in me.polygons)
    used = None
    for vx in (0.0065, 0.008, 0.01, 0.013):
        ob = new_obj("DT_High0", me.copy())
        sel(ob)
        md = ob.modifiers.new("DT_rm", "REMESH")
        md.mode = "VOXEL"
        md.voxel_size = vx
        md.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=md.name)
        if tris(ob) <= 1300000:
            used = vx
            break
    md = ob.modifiers.new("DT_sm", "SMOOTH")
    md.factor = 0.6
    md.iterations = 14
    bpy.ops.object.modifier_apply(modifier=md.name)
    smooth_all(ob.data)
    hi_tris = tris(ob)
    bo = new_obj("DT_Body", me)
    sel(bo)
    md = bo.modifiers.new("DT_rm", "REMESH")
    md.mode = "VOXEL"
    md.voxel_size = 0.012
    md.adaptivity = 0.0
    bpy.ops.object.modifier_apply(modifier=md.name)
    md = bo.modifiers.new("DT_sm", "SMOOTH")
    md.factor = 0.6
    md.iterations = 8
    bpy.ops.object.modifier_apply(modifier=md.name)
    smooth_all(bo.data)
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
    keys = ("crack", "strata", "plate", "layer", "glow", "scar", "mouth", "sock")
    A = {k: [0.0] * n for k in keys}
    O = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
         Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2))]
    eyes = [Vector((-0.17, -1.03, 2.13)), Vector((0.17, -1.03, 2.13))]
    # Narben (Frontansicht x,z; front=True: Flaechen mit n.y<0, sonst Rueckseite)
    scars = []
    for k in range(3):   # drei parallele Kratzer auf der Brust
        scars.append(((0.66 + k * 0.1, 2.08 - k * 0.04), (0.14 + k * 0.1, 1.5 - k * 0.04), 0.014, True))
    scars.append(((0.31, 2.4), (0.21, 1.98), 0.011, True))   # quer ueber das Gesicht
    scars.append(((-0.55, 2.55), (0.15, 1.85), 0.016, False))
    scars.append(((-0.38, 2.6), (0.32, 1.9), 0.014, False))
    for v in bm.verts:
        i = v.index
        p = v.co.copy()
        nr = v.normal
        w = p + Vector((noise.noise(p * 2.7 + O[0]), noise.noise(p * 2.7 + O[1]), noise.noise(p * 2.7 + O[2]))) * 0.07
        # grosse Platten + V-Risse
        dd, pts = noise.voronoi(w * 1.55 + O[3])
        e1 = dd[1] - dd[0]
        cb = max(0.0, 1.0 - e1 / 0.075)
        cb = cb * cb
        ph = noise.noise(pts[0] * 3.9)
        d = 0.030 * ph - 0.036 * cb
        # mittlere Risse (nur in Zonen)
        zm = sstep(-0.05, 0.25, noise.fractal(p * 1.15 + O[4], 0.5, 2.0, 2))
        dd2, pts2 = noise.voronoi(w * 4.6 + O[5])
        cm = max(0.0, 1.0 - (dd2[1] - dd2[0]) / 0.09)
        cm = cm * cm * zm
        d += 0.009 * noise.noise(pts2[0] * 7.7) * zm - 0.012 * cm
        # feine Risse
        zf = sstep(0.0, 0.35, noise.fractal(p * 2.1 + O[6], 0.5, 2.0, 2))
        dd3, pts3 = noise.voronoi(w * 13.0 + O[7])
        cf = max(0.0, 1.0 - (dd3[1] - dd3[0]) / 0.12)
        cf = cf * cf * zf
        d -= 0.0035 * cf
        # Strata: schraege Gesteinsschichten mit Absaetzen
        u = (p.z * 0.92 + p.y * 0.3 + p.x * 0.12) * 7.0 + 1.4 * noise.noise(p * 0.9 + O[8]) + 0.5 * noise.noise(p * 3.3 + O[9])
        fl = math.floor(u)
        fr = u - fl
        lay = noise.noise(Vector((fl * 3.17, 0.5, 1.9)))
        d += 0.010 * fr + 0.006 * lay
        sl = 1.0 - sstep(0.0, 0.10, fr)
        # Rauheit
        d += 0.0045 * noise.fractal(p * 10.0 + O[10], 0.6, 2.2, 4) + 0.0025 * noise.noise(p * 34.0)
        # Gesicht: Augenhoehlen, Maul, Nasenloecher, Stirnfurchen
        sock = 0.0
        for e in eyes:
            r = (p - e).length
            if r < 0.15:
                f = 1.0 - r / 0.15
                sock = max(sock, f)
                d -= 0.075 * f * f
        mouth = 0.0
        if p.y < -1.0 and abs(p.x) < 0.3 and p.z > 1.85 and p.z < 2.12:
            mouth = (1.0 - sstep(0.0, 0.022, abs(p.z - 1.99 - 0.15 * p.x * p.x))) * sstep(-1.06, -1.12, p.y)
            d -= 0.022 * mouth
        for sxn in (-1, 1):
            rn = (p - Vector((sxn * 0.05, -1.14, 2.03))).length
            if rn < 0.025:
                d -= 0.03 * (1.0 - rn / 0.025)
        if p.y < -0.9 and p.z > 2.3 and abs(p.x) < 0.3:
            d -= 0.007 * sstep(0.55, 1.0, abs(math.sin(p.z * 52.0 + noise.noise(p * 5.0) * 2.5)))
        # Narben
        sc = 0.0
        for (a, b, wd, front) in scars:
            if (nr.y < -0.2) != front:
                continue
            ab = (b[0] - a[0], b[1] - a[1])
            apx, apz = p.x - a[0], p.z - a[1]
            tt = clamp((apx * ab[0] + apz * ab[1]) / (ab[0] ** 2 + ab[1] ** 2))
            dx, dz = apx - ab[0] * tt, apz - ab[1] * tt
            dist = math.sqrt(dx * dx + dz * dz)
            if dist < wd * 2.2:
                g = 1.0 - sstep(0.0, wd, dist)
                lip = sstep(wd, wd * 2.0, dist) * (1.0 - sstep(wd * 2.0, wd * 2.2, dist))
                d += -0.016 * g + 0.005 * lip
                sc = max(sc, g)
        v.co = p + nr * d
        # Glut sparsam: hoehere Schwelle (war 0.30-0.55), rechte Schulter (Bildrechts, +x) zusaetzlich stark gedaempft
        gz = sstep(0.43, 0.62, noise.fractal(p * 1.0 + O[2] + Vector((3.0, 0.0, 0.0)), 0.5, 2.0, 2))
        if p.x > 0.5 and p.z > 1.5:
            gz *= 0.15
        A["crack"][i] = clamp(cb * 1.0 + cm * 0.9 + cf * 0.6)
        A["strata"][i] = sl
        A["plate"][i] = ph
        A["layer"][i] = lay
        A["glow"][i] = (max(0.0, 1.0 - e1 / 0.03) ** 1.5 * gz) * 1.0 + (max(0.0, 1.0 - (dd2[1] - dd2[0]) / 0.03) ** 1.5 * zm * gz) * 0.5
        A["scar"][i] = sc
        A["mouth"][i] = mouth
        A["sock"][i] = sock
    bm.to_mesh(me)
    bm.free()
    for k in keys:
        at = me.attributes.new("m_" + k, "FLOAT", "POINT")
        at.data.foreach_set("value", A[k])
    me.update()
    return {"verts": n, "glow_verts": sum(1 for g in A["glow"] if g > 0.2), "crack_mean": round(sum(A["crack"]) / n, 3)}


# ---------------------------------------------------------------- Phase 3: paint (Vertexfarben) + Details
def phase_paint():
    ob = OB("DT_High0")
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    n = len(bm.verts)
    M = {}
    for k in ("crack", "strata", "plate", "layer", "glow", "scar", "mouth", "sock"):
        arr = [0.0] * n
        me.attributes["m_" + k].data.foreach_get("value", arr)
        M[k] = arr
    cl = bm.verts.layers.float_color.new("Color")
    gl = bm.verts.layers.float_color.new("Glow")
    bvh = BVHTree.FromBMesh(bm)
    zmax = max(v.co.z for v in bm.verts)
    DK, WM = (0.030, 0.034, 0.042), (0.088, 0.078, 0.066)
    EDGE = (0.19, 0.18, 0.16)
    MOSS_D, MOSS_L = (0.026, 0.058, 0.012), (0.075, 0.115, 0.03)
    LICH = (0.20, 0.23, 0.15)
    SCAR = (0.15, 0.14, 0.13)
    EMB = (1.0, 0.27, 0.03)
    OF = [Vector((4.4, 1.2, 7.7)), Vector((9.1, 3.3, 2.2)), Vector((1.7, 8.8, 5.1)), Vector((6.3, 6.6, 11.0))]
    NR = 7
    dirs = []
    for i in range(NR):
        z = math.sqrt((i + 0.5) / NR)
        ph = i * 2.399963
        s = math.sqrt(max(0.0, 1 - z * z))
        dirs.append((s * math.cos(ph), s * math.sin(ph), z))
    moss_n = 0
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
        tt = 0.5 + 0.5 * noise.fractal(p * 1.4 + OF[0], 0.5, 2.0, 3)
        base = lerp3(DK, WM, clamp(tt))
        k = (0.82 + 0.34 * M["layer"][i]) * (1.0 - 0.45 * M["strata"][i]) * (1.0 + 0.28 * M["plate"][i]) * (1.0 + 0.22 * noise.noise(p * 40.0))
        base = (base[0] * k, base[1] * k, base[2] * k)
        cr = M["crack"][i]
        kc = 1.0 - 0.9 * cr
        base = (base[0] * kc, base[1] * kc, base[2] * kc)
        wear = max(cav, 0.0)
        wr = clamp(wear * 1.3) * 0.65 * (0.4 + 0.6 * (noise.noise(p * 17.0 + OF[1]) * 0.5 + 0.5)) * (1.0 - cr)
        base = lerp3(base, EDGE, wr)
        aoc = 0.2 + 0.8 * (ao ** 1.3)
        base = (base[0] * aoc, base[1] * aoc, base[2] * aoc)
        # Moos / Flechten in Vertiefungen und auf Oberseiten
        ms = (1.0 - ao) * 1.2 + max(-cav, 0.0) * 0.9 + 0.55 * max(nr.z, 0.0) + 0.7 * noise.fractal(p * 4.5 + OF[2], 0.5, 2.0, 3) + 0.35 * cr - 0.78
        mw = sstep(0.0, 0.35, ms) * (0.0 if nr.z < -0.35 else 1.0)
        if mw > 0.0:
            mt = 0.5 + 0.5 * noise.noise(p * 26.0 + OF[3])
            mc = lerp3(MOSS_D, MOSS_L, mt)
            mc = (mc[0] * (0.55 + 0.45 * aoc), mc[1] * (0.55 + 0.45 * aoc), mc[2] * (0.55 + 0.45 * aoc))
            base = lerp3(base, mc, mw * 0.92)
            moss_n += 1
        dl, _pl = noise.voronoi(p * 22.0 + OF[1])
        if dl[0] < 0.2 and nr.z > 0.25 and noise.noise(p * 3.1 + OF[2]) > 0.18 and mw < 0.5:
            base = lerp3(base, LICH, 0.55 * (1.0 - dl[0] / 0.2))
        sc = M["scar"][i]
        if sc > 0.0:
            base = lerp3(base, SCAR, sc * 0.8)
        if M["mouth"][i] > 0.0 or M["sock"][i] > 0.35:
            f = max(M["mouth"][i], M["sock"][i])
            base = (base[0] * (1 - 0.8 * f), base[1] * (1 - 0.8 * f), base[2] * (1 - 0.8 * f))
        gw = clamp(M["glow"][i])
        v[cl] = (clamp(base[0] * GAIN), clamp(base[1] * GAIN), clamp(base[2] * GAIN), 1.0)
        v[gl] = (EMB[0] * gw, EMB[1] * gw, EMB[2] * gw, 1.0)
    build_details(bm, True)
    bm.to_mesh(me)
    bm.free()
    for k in list(me.attributes.keys()):
        if k.startswith("m_"):
            me.attributes.remove(me.attributes[k])
    me.color_attributes.active_color = me.color_attributes["Color"]
    smooth_all(me)
    ob.name = "DT_High"
    me.name = "DT_High"
    return {"tris_high": tris(ob), "moss_verts": moss_n}


# ---------------------------------------------------------------- Phase 4: low (Spielmodell) + UV
def phase_low():
    kill(LOW_NAME)
    bo = OB("DT_Body")
    det = bmesh.new()
    build_details(det, False)
    det_me = bpy.data.meshes.new("DT_det")
    det.to_mesh(det_me)
    det.free()
    det_tris = sum(len(p.vertices) - 2 for p in det_me.polygons)
    bpy.data.meshes.remove(det_me)
    body_tris = tris(bo)
    low = new_obj(LOW_NAME, bo.data.copy())
    sel(low)
    md = low.modifiers.new("DT_dec", "DECIMATE")
    md.decimate_type = "COLLAPSE"
    md.ratio = max(0.005, (LOW_TARGET - det_tris) / float(body_tris))
    md.use_collapse_triangulate = True
    md.use_symmetry = True
    md.symmetry_axis = "X"
    bpy.ops.object.modifier_apply(modifier=md.name)
    bm = bmesh.new()
    bm.from_mesh(low.data)
    build_details(bm, False)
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
    bpy.ops.uv.pack_islands(rotate=True, margin=0.005)   # fuellt 0-1 aus (smart_project allein nutzte nur ~30 %)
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
    # Hochaufgeloestes: Emission-Material, das die Vertexfarbe 'Color' bzw. 'Glow' ausgibt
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
    im_n1 = new_img("DT_N1", (0.5, 0.5, 1.0, 1.0), "Non-Color")
    im_c = new_img("T_Steintroll_BaseColor", (0.02, 0.02, 0.02, 1.0), "sRGB")
    im_g = new_img("T_Steintroll_Emissive", (0.0, 0.0, 0.0, 1.0), "sRGB")
    im_n2 = new_img("T_Steintroll_Normal", (0.5, 0.5, 1.0, 1.0), "Non-Color")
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
        bk.margin = 4
        bk.cage_extrusion = 0.06
        bk.max_ray_distance = 0.14
        bk.normal_space = "TANGENT"
        run("NORMAL", im_n1, True)
        run("EMIT", im_c, True)
        vc.layer_name = "Glow"
        run("EMIT", im_g, True)
        # Mikro-Detail (Poren, Kratzer, feine Risse) als Bump ueber die gebackene Normal-Map -> zweites Normal-Bake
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
        vor = lt.nodes.new("ShaderNodeTexVoronoi")
        vor.feature = "DISTANCE_TO_EDGE"
        vor.inputs["Scale"].default_value = 26.0
        mr = lt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 0.07
        for nn in (n_fine, n_mid, vor):
            lt.links.new(tc.outputs["Object"], nn.inputs["Vector"])
        h1 = lt.nodes.new("ShaderNodeMath")
        h1.operation = "MULTIPLY_ADD"
        h1.inputs[1].default_value = 0.6
        lt.links.new(n_fine.outputs["Fac"], h1.inputs[0])
        lt.links.new(n_mid.outputs["Fac"], h1.inputs[2])
        lt.links.new(vor.outputs["Distance"], mr.inputs["Value"])
        h2 = lt.nodes.new("ShaderNodeMath")
        h2.operation = "MULTIPLY_ADD"
        h2.inputs[1].default_value = 0.7
        lt.links.new(mr.outputs["Result"], h2.inputs[0])
        lt.links.new(h1.outputs["Value"], h2.inputs[2])
        bmp = lt.nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = 0.9
        bmp.inputs["Distance"].default_value = 0.004
        lt.links.new(h2.outputs["Value"], bmp.inputs["Height"])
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
    im_c = bpy.data.images["T_Steintroll_BaseColor"]
    im_g = bpy.data.images["T_Steintroll_Emissive"]
    im_n = bpy.data.images["T_Steintroll_Normal"]
    low.data.materials.clear()
    m = bpy.data.materials.new("MAT_DT_Steintroll")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    pb = nt.nodes.new("ShaderNodeBsdfPrincipled")
    outn = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(pb.outputs["BSDF"], outn.inputs["Surface"])
    pb.inputs["Roughness"].default_value = 0.82
    pb.inputs["Metallic"].default_value = 0.0
    for im, nm in ((im_c, "c"), (im_g, "g"), (im_n, "n")):
        nd = nt.nodes.new("ShaderNodeTexImage")
        nd.name = "TEX_" + nm
        nd.image = im
    nmn = nt.nodes.new("ShaderNodeNormalMap")
    nmn.uv_map = low.data.uv_layers.active.name
    nt.links.new(nt.nodes["TEX_c"].outputs["Color"], pb.inputs["Base Color"])
    nt.links.new(nt.nodes["TEX_g"].outputs["Color"], pb.inputs["Emission Color"])
    pb.inputs["Emission Strength"].default_value = 2.8
    nt.links.new(nt.nodes["TEX_n"].outputs["Color"], nmn.inputs["Color"])
    nt.links.new(nmn.outputs["Normal"], pb.inputs["Normal"])
    low.data.materials.append(m)
    for im in (im_c, im_g, im_n):
        im.pack()
    # Zwischenobjekte loeschen, .blend klein halten
    for nm in ("DT_High", "DT_High0", "DT_Body"):
        kill(nm)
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
    bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\steintroll.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    low.location = (0.0, -8.0, 0.0)
    return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}


# ---------------------------------------------------------------- Phase 7: Vorher-Nachher-Vorschau
def phase_preview():
    low = OB(LOW_NAME)
    old = bpy.data.objects["SM_Monster_Steintroll"]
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
    cd = bpy.data.cameras.new("DT_tmp_cam")
    cd.lens = 40.0
    co = bpy.data.objects.new("DT_tmp_cam", cd)
    COL.objects.link(co)
    co.location = (0.0, -17.6, 5.2)
    co.rotation_euler = (Vector((0.0, 9.6, -3.9)).to_track_quat("-Z", "Y")).to_euler()
    tmp.append(co)
    for nm, loc, en, col, sz in (("key", (-4.5, -14.0, 6.5), 900.0, (1.0, 0.82, 0.62), 4.0), ("rim", (5.5, -1.5, 4.5), 700.0, (0.45, 0.6, 1.0), 4.0), ("fill", (3.0, -17.0, 1.5), 120.0, (0.7, 0.75, 1.0), 4.0)):
        ld = bpy.data.lights.new("DT_tmp_" + nm, "AREA")
        ld.energy = en
        ld.color = col
        ld.size = sz
        lo = bpy.data.objects.new("DT_tmp_" + nm, ld)
        COL.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0.0, -8.0, 1.2)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        tmp.append(lo)
    oc = bpy.data.objects.new("DT_tmp_old", old.data)
    COL.objects.link(oc)
    oc.location = (-2.0, -8.0, 0.0)
    tmp.append(oc)
    low_loc = tuple(low.location)
    low.location = (2.0, -8.0, 0.0)
    try:
        SC.camera = co
        SC.render.resolution_x = 1800
        SC.render.resolution_y = 900
        SC.render.resolution_percentage = 100
        bpy.ops.render.render()
        bpy.data.images["Render Result"].save_render(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\blender\\renders\\steintroll_vorher_nachher.png")
    finally:
        SC.camera = cam_prev
        SC.render.resolution_x, SC.render.resolution_y, SC.render.resolution_percentage = res
        low.location = low_loc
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
    return {"render": "blender/renders/steintroll_vorher_nachher.png", "camera_back": SC.camera.name if SC.camera else None, "res_back": [SC.render.resolution_x, SC.render.resolution_y]}


# ---------------------------------------------------------------- Ablauf: eine Phase pro Lauf
PH = ["shape", "detail", "paint", "low", "bake", "final", "preview"]
FN = {"shape": phase_shape, "detail": phase_detail, "paint": phase_paint, "low": phase_low, "bake": phase_bake, "final": phase_final, "preview": phase_preview}
ph = SC.get("dt_phase", "shape")
if ph not in FN:
    result = {"phase": ph, "info": "fertig oder unbekannt; scene['dt_phase'] auf 'shape' setzen zum Neustart"}
else:
    # mehrere Phasen pro Lauf (bis "final" inkl.), solange das Zeitbudget reicht; Vorschau separat
    infos = {}
    while ph in FN and ph != "preview":
        infos[ph] = FN[ph]()
        nxt = PH[PH.index(ph) + 1] if PH.index(ph) + 1 < len(PH) else "done"
        SC["dt_phase"] = nxt
        SC["dt_time_" + ph] = round(time.time() - T0, 1)
        ph = nxt
        if time.time() - T0 > 150:
            break
    result = {"next": ph, "seconds": round(time.time() - T0, 1), "info": infos}
