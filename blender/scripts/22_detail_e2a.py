import bpy
import bmesh
import math
import random
import time
from mathutils import Vector, Matrix, Euler, noise
from mathutils.bvhtree import BVHTree

# 22_detail_e2a - Pump & Smash: Ebene 2 (Versunkene Gruft), Reihe y=-16: Skelettkrieger (x=0), Knochenhund (x=4), Mumie (x=8), Gruftspinne (x=12).
# Pipeline wie 21_detail_e1b.py. Bibliotheksteil (Helfer + Phasen) -> Monsterdefinitionen -> Ablauf.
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


def new_obj(name, me, loc=(0.0, -16.0, 0.0)):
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


def ribbon(bm, pts, wd, th=0.012, tip=True):
    """Doppelseitiger Stoffstreifen entlang pts (Breite wd, zur Spitze verjuengt)."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    allv = []
    rows = []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        ref = Vector((0, 1, 0)) if abs(t.y) < 0.9 else Vector((1, 0, 0))
        sd = t.cross(ref).normalized()
        nr = t.cross(sd).normalized()
        w = wd * (1.0 - 0.8 * (i / (n - 1.0)) ** 1.5) if tip else wd
        rows.append((p, sd * max(w, 0.004) * 0.5, nr * th * 0.5))
    for sgn in (1, -1):
        vs = [(bm.verts.new(p + s + n_ * sgn), bm.verts.new(p - s + n_ * sgn)) for p, s, n_ in rows]
        for i in range(n - 1):
            q = (vs[i][0], vs[i][1], vs[i + 1][1], vs[i + 1][0])
            try:
                bm.faces.new(q if sgn > 0 else q[::-1])
            except ValueError:
                pass
        allv += [v for r in vs for v in r]
    return allv


def torus(bm, c, R, r, rot=(0, 0, 0), nu=24, nv=6, sc=(1.0, 1.0, 1.0)):
    vs = [[None] * nv for _ in range(nu)]
    for i in range(nu):
        a = 2 * math.pi * i / nu
        for j in range(nv):
            b = 2 * math.pi * j / nv
            rr = R + r * math.cos(b)
            vs[i][j] = bm.verts.new(Vector((math.cos(a) * rr * sc[0], math.sin(a) * rr * sc[1], r * math.sin(b) * sc[2])))
    fs = []
    for i in range(nu):
        for j in range(nv):
            fs.append(bm.faces.new((vs[i][j], vs[(i + 1) % nu][j], vs[(i + 1) % nu][(j + 1) % nv], vs[i][(j + 1) % nv])))
    allv = [v for row in vs for v in row]
    bmesh.ops.transform(bm, matrix=Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4(), verts=allv)
    bmesh.ops.recalc_face_normals(bm, faces=fs)
    return allv


def dome(bm, c, r, cut=0.0, rot=(0, 0, 0), seg=16):
    """Offene Kuppel (Helm): Kugel, Teil unter z=cut (Einheitskugel) entfernt."""
    g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
    vs = g["verts"]
    bmesh.ops.delete(bm, geom=[v for v in vs if v.co.z < cut], context="VERTS")
    live = [v for v in vs if v.is_valid]
    m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
    bmesh.ops.transform(bm, matrix=m, verts=live)
    return live


def crystal(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5):
    d = Vector(d).normalized()
    p = Vector(p)
    put(tube(bm, [p, p + d * ln * 0.55, p + d * ln], [r, r * 0.8, 0.0], nv), col, glow)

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
    ks = S.get("k", 1.0)
    if ks != 1.0:
        sel(low)
        low.scale = (ks, ks, ks)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    zmin = min(v.co.z for v in low.data.vertices)
    low.location = (0.0, 0.0, -zmin)
    sel(low)
    if KEY == "skelett":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\skelett.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    elif KEY == "knochenhund":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\knochenhund.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    elif KEY == "mumie":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\mumie.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    elif KEY == "gruftspinne":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\gruftspinne.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    low.location = LOC
    return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}

# ---------------------------------------------------------------- Ablauf
MS = {}
PH = (("shape", phase_shape), ("detail", phase_detail), ("paint", phase_paint), ("low", phase_low), ("bake", phase_bake), ("final", phase_final))


def run(key, p0=0, p1=6):
    global S, KEY, LOW_NAME, LOC
    bpy.ops.wm.save_mainfile()
    KEY = key
    S = MS[key]
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -16.0, 0.0)
    bm_ = bmesh.new()
    S["body"](bm_)
    S["details"](bm_, True)
    bm_.free()
    S["disp"](Vector((0.1, 0.1, 1.0)), Vector((0.0, 0.0, 1.0)), OFFS)
    S["col"](Vector((0.1, 0.1, 1.0)), Vector((0.0, 0.0, 1.0)), [0.3] * 6, 0.8, 0.0, OFFS)
    out = {}
    t0 = time.time()
    for nm_, fn_ in PH[p0:p1]:
        out[nm_] = fn_()
        out[nm_ + "_t"] = round(time.time() - t0, 1)
    return out


ECS, EGS = (0.12, 0.5, 0.4), (0.05, 0.3, 0.24)


def bez(pts, t):
    p = [Vector(x) for x in pts]
    while len(p) > 1:
        p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
    return p[0]


def rib(bm, put, pts, wd, col, n=9, th=0.012):
    put(ribbon(bm, [bez(pts, k / (n - 1.0)) for k in range(n)], wd, th), col)


# ================================================================ gemeinsam (Ueberarbeitung): dunkler, gealterter Knochen, Metall, Leinen
def make_putf(bm, colored):
    cl = bm.verts.layers.float_color.get("Color") if colored else None
    gl = bm.verts.layers.float_color.get("Glow") if colored else None

    def putf(vs, fn):
        if cl is None:
            return
        for v in vs:
            c = fn(v.co)
            v[cl] = (c[0], c[1], c[2], 1.0)
            v[gl] = (0.0, 0.0, 0.0, 1.0)

    return putf


def bone_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 5.0 + Vector((2.0, 7.0, 3.0)), 0.5, 2.0, 3)
    c = lerp3((0.07, 0.055, 0.035), (0.25, 0.195, 0.12), t)
    g = clamp(0.5 + 0.5 * noise.fractal(co * 2.0 + Vector((9.0, 1.0, 4.0)), 0.5, 2.0, 2))
    c = lerp3(c, (0.07, 0.075, 0.06), g * 0.5)
    mo = sstep(0.45, 0.7, noise.fractal(co * 3.5 + Vector((4.0, 4.0, 1.0)), 0.5, 2.0, 3))
    return lerp3(c, (0.045, 0.07, 0.05), mo * 0.8)


def metal_dc(co):
    r = sstep(0.42, 0.62, noise.fractal(co * 6.0 + Vector((1.0, 5.0, 2.0)), 0.5, 2.0, 4))
    s = 0.5 + 0.5 * noise.noise(co * 30.0)
    iron = lerp3((0.02, 0.022, 0.026), (0.07, 0.075, 0.08), s)
    rust = lerp3((0.09, 0.04, 0.02), (0.2, 0.09, 0.04), s)
    return lerp3(iron, rust, r)


def linen_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 6.0 + Vector((5.0, 2.0, 8.0)), 0.5, 2.0, 3)
    c = lerp3((0.1, 0.085, 0.055), (0.3, 0.26, 0.19), t)
    st = sstep(0.5, 0.7, noise.fractal(co * 3.0 + Vector((1.0, 9.0, 3.0)), 0.5, 2.0, 3))
    c = lerp3(c, (0.05, 0.045, 0.032), st * 0.7)
    mo = sstep(0.58, 0.75, noise.fractal(co * 4.0 + Vector((7.0, 3.0, 5.0)), 0.5, 2.0, 3))
    return lerp3(c, (0.05, 0.07, 0.055), mo * 0.6)


def dome2(bm, c, r, cut, rot, seg, keep):
    vs = dome(bm, c, r, cut, rot, seg)
    dead = [v for v in vs if v.is_valid and not keep(v.co)]
    if dead:
        bmesh.ops.delete(bm, geom=dead, context="VERTS")
    return [v for v in vs if v.is_valid]


def ribf(bm, putf, pts, wd, fn, n=9, th=0.012):
    putf(ribbon(bm, [bez(pts, k / (n - 1.0)) for k in range(n)], wd, th), fn)


def bone_disp2(p, nr, O):
    zh = S.get("zh", 1.0)
    d = 0.010 * noise.fractal(p * 4.5 + O[0], 0.5, 2.0, 4)
    cr = 1.0 - sstep(0.0, 0.035, abs(noise.noise(p * 7.0 + O[3])))
    dd, pts = noise.voronoi(p * 20.0 + O[1])
    pit = clamp((1.0 - sstep(0.0, 0.22, dd[0])) * (0.5 + 0.5 * noise.noise(pts[0] * 3.0 + O[2])))
    d -= 0.014 * cr + 0.007 * pit
    graze = 1.0 - sstep(0.0, 0.02, abs(noise.noise(Vector((p.x * 40.0, p.y * 4.0, p.z * 40.0)) + O[5])))
    d -= 0.003 * graze
    zlow = 1.0 - sstep(0.15 * zh, 0.9 * zh, p.z)
    moss = clamp(sstep(0.40, 0.66, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3)) * (0.35 + 0.65 * zlow) * (0.4 + 0.6 * clamp(nr.z * 0.7 + 0.5)))
    d += 0.009 * moss * (0.5 + 0.5 * noise.noise(p * 30.0 + O[6]))
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    d += 0.0025 * noise.noise(p * 44.0 + O[7])
    return d, (cr, pit, moss, grime, graze, 0.0)


def bone_col2(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 4)
    base = lerp3((0.05, 0.04, 0.028), (0.19, 0.15, 0.095), t)
    gr = clamp(0.5 + 0.5 * noise.fractal(p * 1.4 + O[7], 0.5, 2.0, 3))
    base = lerp3(base, (0.075, 0.07, 0.06), gr * 0.5)
    base = mul3(base, 1.0 - 0.55 * m[3])
    base = lerp3(base, (0.03, 0.022, 0.015), clamp(m[1]) * 0.7)
    base = lerp3(base, (0.008, 0.008, 0.008), clamp(m[0] * 1.4) * 0.9)
    base = lerp3(base, (0.04, 0.072, 0.052), clamp(m[2] * 1.4) * 0.9)
    base = mul3(base, 1.0 - 0.5 * clamp(-cav))
    return base, (0.0, 0.0, 0.0)


# ================================================================ SKELETTKRIEGER (x=0): gebeugt, lauernd
SKC, SKR = (0.0, -0.86, 2.12), (0.17, 0.21, 0.18)
SK_TEETH, SK_DARK, SK_LEATHER, SK_CLOTH, SK_IRON, SK_RUST = (0.34, 0.3, 0.2), (0.003, 0.004, 0.004), (0.04, 0.03, 0.022), (0.05, 0.055, 0.04), (0.03, 0.03, 0.033), (0.14, 0.065, 0.03)


def sk_sp(z):
    t = clamp((z - 1.05) / 0.95)
    return 0.15 - 0.55 * t ** 1.4


def sk_body(bm):
    zs = [1.05 + 0.075 * k for k in range(13)]
    tube(bm, [(0, sk_sp(z), z) for z in zs], [0.07] * 13, 10)
    for z in zs:
        ell(bm, (0, sk_sp(z) + 0.075, z), (0.085, 0.06, 0.042), seg=10)
        ell(bm, (0, sk_sp(z), z), (0.1, 0.075, 0.04), seg=10)
    tube(bm, [(0, -0.38, 1.95), (0, -0.52, 2.02), (0, -0.66, 2.07), (0, -0.78, 2.1)], [0.06, 0.055, 0.05, 0.05], 8)
    ell(bm, SKC, SKR, seg=26)
    ell(bm, (0, -0.95, 2.02), (0.1, 0.1, 0.09), seg=16)
    tube(bm, [(0, sk_sp(z) - 0.3, z) for z in (1.92, 1.75, 1.58, 1.42)], [0.04, 0.035, 0.03, 0.022], 7)
    ell(bm, (0, 0.12, 1.04), (0.15, 0.1, 0.13), seg=14)
    for sx in (-1, 1):
        ell(bm, (sx * 0.13, -0.93, 2.06), (0.05, 0.07, 0.04), rot=(0, 0, sx * 0.4), seg=10)
        ell(bm, (sx * 0.09, -0.97, 2.2), (0.08, 0.05, 0.035), rot=(0, 0, sx * 0.25), seg=10)
        ell(bm, (sx * 0.2, 0.1, 1.12), (0.1, 0.07, 0.17), rot=(0, sx * 0.35, 0), seg=14)
        seg(bm, (sx * 0.12, 0.0, 1.0), (sx * 0.06, -0.02, 0.86), [0.04, 0.032], n=4, nv=8)
        hip, knee, ank = (sx * 0.2, 0.12, 1.0), (sx * 0.26, -0.2, 0.58), (sx * 0.22, 0.02, 0.12)
        ell(bm, hip, (0.09, 0.09, 0.09), seg=12)
        seg(bm, hip, knee, [0.075, 0.052, 0.068], n=6, nv=12)
        ell(bm, knee, (0.095, 0.1, 0.09), seg=12)
        seg(bm, knee, ank, [0.065, 0.042, 0.055], n=6, nv=10)
        seg(bm, (sx * 0.3, -0.2, 0.55), (sx * 0.27, 0.0, 0.16), [0.028, 0.022], n=4, nv=7)
        ell(bm, ank, (0.06, 0.06, 0.055), seg=10)
        ell(bm, (sx * 0.22, -0.14, 0.06), (0.08, 0.2, 0.055), seg=12)
        ell(bm, (sx * 0.22, 0.07, 0.075), (0.06, 0.07, 0.07), seg=10)
        seg(bm, (sx * 0.05, -0.36, 1.96), (sx * 0.42, -0.3, 1.95), [0.036, 0.034], n=5, nv=8)
        ell(bm, (sx * 0.3, -0.05, 1.86), (0.13, 0.035, 0.16), rot=(0, 0, sx * 0.2), seg=12)
        sh, el, wr = (sx * 0.46, -0.3, 1.93), (sx * 0.52, -0.42, 1.4), (sx * 0.4, -0.88, 1.2)
        ell(bm, sh, (0.09, 0.09, 0.09), seg=12)
        seg(bm, sh, el, [0.055, 0.04, 0.052], n=6, nv=10)
        ell(bm, el, (0.065, 0.065, 0.065), seg=10)
        seg(bm, el, wr, [0.045, 0.033, 0.04], n=6, nv=10)
        seg(bm, (sx * 0.57, -0.44, 1.38), (sx * 0.47, -0.84, 1.17), [0.027, 0.022], n=5, nv=7)
        ell(bm, wr, (0.04, 0.04, 0.04), seg=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def sk_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.08, -1.03, 2.1))).length
        if r < 0.065:
            f = 1.0 - r / 0.065
            d -= 0.07 * f * f
    r = (p - Vector((0.0, -1.06, 1.99))).length
    if r < 0.035:
        d -= 0.05 * (1.0 - r / 0.035) ** 2
    return d


def sk_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    EYE, EG = (0.3, 1.0, 0.8), (0.2, 0.95, 0.75)
    rnd = random.Random(5)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.08, -0.995, 2.1), (0.026, 0.022, 0.026), seg=8), EYE, EG)
    put(ell(bm, (0, -1.07, 1.99), (0.012, 0.01, 0.025), seg=6), SK_DARK)
    put(ell(bm, (0, -0.95, 1.88), (0.09, 0.07, 0.06), seg=10), SK_DARK)
    for k in range(8):
        x = (k - 3.5) * 0.025
        y = -1.0 + x * x * 5.0
        ln = 0.1 if k in (1, 6) else 0.05 + 0.025 * rnd.random()
        put(tube(bm, [Vector((x, y, 1.96)), Vector((x, y - 0.003, 1.96 - ln * 0.5)), Vector((x, y - 0.006, 1.96 - ln))], [0.014, 0.011, 0.0], 5), SK_TEETH)
    for sx in (-1, 1):
        P = [(sx * 0.13, -0.8, 2.0), (sx * 0.14, -0.95, 1.78), (0.0, -1.04, 1.76)]
        putf(curve3(bm, P[0], P[1], P[2], [0.032, 0.027, 0.022], n=9, nv=7), bone_dc)
        for k in range(5):
            q = bez(P, 0.4 + 0.12 * k)
            ln = 0.075 if k == 4 else 0.04 + 0.02 * rnd.random()
            put(tube(bm, [q + Vector((0, 0, 0.01)), q + Vector((0, -0.003, 0.01 + ln * 0.5)), q + Vector((0, -0.006, 0.01 + ln))], [0.013, 0.01, 0.0], 5), SK_TEETH)
    for sx in (-1, 1):
        for k, w in enumerate((0.36, 0.4, 0.42, 0.4, 0.36, 0.3, 0.22)):
            z = 1.38 + 0.09 * k
            y = sk_sp(z)
            free = k < 2
            p2 = (sx * (0.2 if free else 0.05), y - (0.27 if free else 0.3), z - 0.12)
            putf(curve3(bm, (sx * 0.05, y + 0.03, z), (sx * w * 1.9, y - 0.08, z + 0.03), p2, [0.03, 0.027, 0.018], n=9, nv=6), bone_dc)
        W = Vector((sx * 0.4, -0.88, 1.2))
        putf(ell(bm, W + Vector((0, -0.07, -0.03)), (0.045, 0.065, 0.022), seg=8), bone_dc)
        for k in range(4):
            b = W + Vector(((k - 1.5) * 0.028, -0.13, -0.04))
            putf(curve3(bm, b, b + Vector(((k - 1.5) * 0.01, -0.1, -0.03)), b + Vector(((k - 1.5) * 0.02, -0.17, -0.11)), [0.014, 0.011, 0.0], n=5, nv=5), bone_dc)
        putf(curve3(bm, W + Vector((-sx * 0.04, -0.06, -0.02)), W + Vector((-sx * 0.08, -0.1, -0.03)), W + Vector((-sx * 0.09, -0.17, -0.1)), [0.015, 0.012, 0.0], n=4, nv=5), bone_dc)
        for k in range(4):
            b = Vector((sx * 0.22 + (k - 1.5) * 0.034, -0.34, 0.045))
            putf(tube(bm, [b, b + Vector((0, -0.07, 0.0)), b + Vector((0, -0.14, -0.012))], [0.017, 0.014, 0.0], 5), bone_dc)
    put(ell(bm, (0, -0.2, 1.62), (0.2, 0.1, 0.28), seg=12), SK_DARK)
    put(ell(bm, (0, -0.16, 1.62), (0.045, 0.04, 0.06), seg=8), ECS, EGS)
    # Ruestung: dunkles Metall mit Rost
    putf(dome2(bm, (0.0, -0.86, 2.28), (0.19, 0.23, 0.2), -0.4, (0, 0, 0), 18, lambda co: not (co.x > 0.07 and co.y < -0.92 and co.z < 2.36)), metal_dc)
    putf(box(bm, (0, -1.07, 2.1), (0.03, 0.025, 0.19), (0, 0, 0), 0.006), metal_dc)
    putf(ribbon(bm, [(0, -1.0, 2.4), (0, -0.86, 2.5), (0, -0.7, 2.42), (0, -0.56, 2.26)], 0.05, 0.02, tip=False), metal_dc)
    putf(dome2(bm, (0.5, -0.3, 1.95), (0.19, 0.17, 0.15), -0.3, (0, 0.3, 0), 14, lambda co: True), metal_dc)
    crystal(bm, put, (0.52, -0.3, 2.08), (0.4, 0.0, 1.0), 0.12, 0.025, SK_IRON)
    putf(dome2(bm, (0.0, -0.14, 1.68), (0.37, 0.36, 0.3), 0.12, (math.pi / 2, 0, 0), 18, lambda co: co.x > -0.04 + 0.05 * math.sin(co.z * 25.0) and co.z > 1.45 + 0.04 * math.sin(co.x * 30.0)), metal_dc)
    a, b, rs = Vector((0.52, -0.42, 1.4)), Vector((0.4, -0.88, 1.2)), [0.045, 0.033, 0.04]
    putf(band(bm, a, b, rs, 0.25, 0.05, 0.026), metal_dc)
    putf(band(bm, a, b, rs, 0.72, 0.045, 0.024), metal_dc)
    putf(box(bm, (0.5, -0.65, 1.33), (0.1, 0.26, 0.035), (0.41, 0, 0), 0.008), metal_dc)
    a2, b2, rs2 = Vector((0.26, -0.2, 0.58)), Vector((0.22, 0.02, 0.12)), [0.065, 0.042, 0.055]
    putf(band(bm, a2, b2, rs2, 0.25, 0.06, 0.03), metal_dc)
    # Schartiges Schwert in der rechten Hand
    H = Vector((-0.4, -1.0, 1.16))
    tv = Vector((-0.35, -0.3, -0.89)).normalized()
    sd = Vector((-tv.z, 0.0, tv.x)).normalized()
    for s0, s1, off, wd in ((0.1, 0.62, 0.0, 0.1), (0.55, 1.0, 0.012, 0.085), (0.3, 0.8, -0.012, 0.075)):
        pts = [H + tv * (s0 + (s1 - s0) * k / 3.0) + sd * off for k in range(4)]
        putf(ribbon(bm, pts, wd, 0.02), metal_dc)
    putf(ribbon(bm, [H + tv * 0.08 - sd * 0.13, H + tv * 0.08, H + tv * 0.08 + sd * 0.13], 0.05, 0.03, tip=False), metal_dc)
    put(seg(bm, H - tv * 0.16, H + tv * 0.06, [0.026, 0.026], n=2, nv=8), SK_LEATHER)
    put(ell(bm, H - tv * 0.18, (0.04, 0.04, 0.04), seg=8), SK_IRON)
    # Guertel und Stofffetzen
    put(torus(bm, (0, 0.1, 1.1), 0.27, 0.03, nu=20, nv=6, sc=(1.0, 0.75, 1.0)), SK_LEATHER)
    putf(box(bm, (0, -0.1, 1.1), (0.08, 0.025, 0.07), (0, 0, 0), 0.008), metal_dc)
    putf(ribbon(bm, [(0, -0.1, 1.06), (0.0, -0.16, 0.8), (0.02, -0.12, 0.5)], 0.3), linen_dc)
    putf(ribbon(bm, [(0.22, -0.02, 1.06), (0.3, -0.06, 0.8), (0.28, 0.0, 0.58)], 0.14), linen_dc)
    putf(ribbon(bm, [(-0.28, 0.0, 1.06), (-0.33, -0.02, 0.75), (-0.3, 0.05, 0.38)], 0.12), linen_dc)
    putf(ribbon(bm, [(0, 0.35, 1.06), (0.0, 0.4, 0.75), (0.03, 0.44, 0.4)], 0.26), linen_dc)


MS["skelett"] = dict(name="Skelett", x=0.0, body=sk_body, big=sk_big, disp=bone_disp2, col=bone_col2, details=sk_details, rough=0.6, ems=3.0, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.42, 0.36, 0.25), edge_k=0.8, ao=1.0, sym=True, zh=1.0, k=1.3)


# ================================================================ KNOCHENHUND (x=4): geduckt, angriffsbereit
DG_TEETH, DG_DARK, DG_CLOTH, DG_IRON, DG_RUST, DG_SPINE = (0.3, 0.26, 0.17), (0.003, 0.004, 0.004), (0.05, 0.055, 0.04), (0.04, 0.036, 0.034), (0.15, 0.07, 0.04), (0.17, 0.135, 0.085)


def dg_sp(y):
    return 0.80 + 0.24 * math.exp(-((y + 0.35) / 0.5) ** 2) - 0.05 * clamp((y - 0.4) / 0.6)


def dg_body(bm):
    ys = [0.7 - 0.1 * k for k in range(12)]
    tube(bm, [(0, y, dg_sp(y)) for y in ys], [0.06] * 12, 10)
    for y in ys:
        ell(bm, (0, y, dg_sp(y) + 0.05), (0.05, 0.055, 0.05), seg=8)
    nk = [(0, -0.45, dg_sp(-0.45)), (0, -0.7, 1.02), (0, -0.95, 0.98), (0, -1.2, 0.92)]
    tube(bm, nk, [0.085, 0.09, 0.085, 0.08], 10)
    for p_ in nk[1:]:
        ell(bm, (p_[0], p_[1], p_[2] + 0.06), (0.05, 0.05, 0.05), seg=8)
    ell(bm, (0, -1.42, 0.93), (0.17, 0.22, 0.17), seg=22)
    ell(bm, (0, -1.76, 0.84), (0.1, 0.2, 0.085), seg=16)
    ell(bm, (0, -1.94, 0.84), (0.07, 0.07, 0.06), seg=12)
    ell(bm, (0, 0.7, 0.82), (0.22, 0.2, 0.16), seg=14)
    tube(bm, [(0, -0.55, 0.6), (0, -0.2, 0.52), (0, 0.2, 0.52), (0, 0.5, 0.58)], [0.045, 0.042, 0.04, 0.03], 8)
    tube(bm, [(0, 0.78, 0.78), (0, 1.15, 0.76), (0, 1.5, 0.84), (0, 1.75, 1.0)], [0.05, 0.04, 0.03, 0.015], 8)
    for sx in (-1, 1):
        ell(bm, (sx * 0.1, -1.55, 1.04), (0.07, 0.07, 0.04), rot=(0, 0, sx * 0.3), seg=10)
        ell(bm, (sx * 0.14, -1.52, 0.88), (0.04, 0.1, 0.05), seg=10)
        seg(bm, (sx * 0.1, -1.3, 1.05), (sx * 0.13, -1.22, 1.34), [0.06, 0.0], n=4, nv=8)
        ell(bm, (sx * 0.26, -0.45, 1.0), (0.05, 0.17, 0.2), rot=(0.3, 0, 0), seg=12)
        sh, el, cp, pw = (sx * 0.26, -0.5, 0.92), (sx * 0.3, -0.25, 0.5), (sx * 0.26, -0.6, 0.2), (sx * 0.26, -0.72, 0.06)
        ell(bm, sh, (0.08, 0.08, 0.08), seg=10)
        seg(bm, sh, el, [0.07, 0.05, 0.062], n=6, nv=10)
        ell(bm, el, (0.06, 0.06, 0.06), seg=10)
        seg(bm, el, (sx * 0.3, -0.13, 0.55), [0.04, 0.02], n=3, nv=7)
        seg(bm, el, cp, [0.05, 0.036, 0.042], n=6, nv=9)
        ell(bm, cp, (0.04, 0.04, 0.04), seg=8)
        seg(bm, cp, pw, [0.032, 0.026], n=4, nv=7)
        ell(bm, (sx * 0.26, -0.75, 0.05), (0.075, 0.12, 0.045), seg=10)
        ell(bm, (sx * 0.17, 0.8, 0.9), (0.07, 0.16, 0.14), seg=10)
        hp, kn, hk, pw2 = (sx * 0.22, 0.6, 0.78), (sx * 0.26, 0.3, 0.5), (sx * 0.24, 0.72, 0.3), (sx * 0.24, 0.52, 0.06)
        ell(bm, hp, (0.1, 0.1, 0.1), seg=10)
        seg(bm, hp, kn, [0.095, 0.065, 0.075], n=6, nv=10)
        ell(bm, kn, (0.065, 0.065, 0.065), seg=10)
        seg(bm, kn, hk, [0.06, 0.04, 0.045], n=6, nv=9)
        ell(bm, hk, (0.045, 0.045, 0.045), seg=8)
        seg(bm, hk, pw2, [0.035, 0.026], n=5, nv=7)
        ell(bm, (sx * 0.24, 0.48, 0.045), (0.065, 0.11, 0.045), seg=10)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def dg_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.1, -1.6, 0.97))).length
        if r < 0.065:
            d -= 0.065 * (1.0 - r / 0.065) ** 2
    r = (p - Vector((0.0, -2.0, 0.85))).length
    if r < 0.03:
        d -= 0.035 * (1.0 - r / 0.03) ** 2
    return d


def dg_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    EYE, EG = (0.3, 1.0, 0.8), (0.2, 0.95, 0.75)
    rnd = random.Random(9)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.1, -1.565, 0.97), (0.024, 0.02, 0.024), seg=8), EYE, EG)
    put(ell(bm, (0, -2.0, 0.855), (0.025, 0.015, 0.02), seg=6), DG_DARK)
    put(ell(bm, (0, -1.68, 0.62), (0.085, 0.18, 0.13), seg=10), DG_DARK)
    for sx in (-1, 1):
        for k in range(6):
            y = -1.9 + 0.05 * k
            x = sx * (0.07 - 0.005 * k)
            ln = 0.14 if k == 0 else 0.05 + 0.025 * rnd.random()
            put(tube(bm, [Vector((x, y, 0.77)), Vector((x, y - 0.003, 0.77 - ln * 0.5)), Vector((x, y - 0.006, 0.77 - ln))], [0.017, 0.013, 0.0], 5), DG_TEETH)
        P = [(sx * 0.1, -1.45, 0.8), (sx * 0.11, -1.66, 0.45), (0.0, -1.9, 0.42)]
        putf(curve3(bm, P[0], P[1], P[2], [0.034, 0.028, 0.022], n=9, nv=7), bone_dc)
        for k in range(5):
            q = bez(P, 0.35 + 0.15 * k)
            ln = 0.1 if k == 4 else 0.045 + 0.025 * rnd.random()
            put(tube(bm, [q + Vector((0, 0, 0.01)), q + Vector((0, -0.003, 0.01 + ln * 0.5)), q + Vector((0, -0.006, 0.01 + ln))], [0.016, 0.012, 0.0], 5), DG_TEETH)
    for k in range(4):
        put(tube(bm, [Vector(((k - 1.5) * 0.026, -1.97, 0.79)), Vector(((k - 1.5) * 0.026, -1.975, 0.75)), Vector(((k - 1.5) * 0.026, -1.977, 0.72))], [0.013, 0.01, 0.0], 5), DG_TEETH)
    for k in range(12):
        y = 0.7 - 0.1 * k
        crystal(bm, put, (0, y, dg_sp(y) + 0.06), (0, 0.35, 1.0), 0.1 + 0.1 * math.exp(-((y + 0.35) / 0.3) ** 2), 0.022, DG_SPINE, nv=5)
    wr = (0.28, 0.34, 0.38, 0.4, 0.4, 0.37, 0.32, 0.26, 0.2)
    for sx in (-1, 1):
        for k in range(9):
            y = -0.45 + 0.1 * k
            zt = dg_sp(y)
            end = (sx * 0.05, y, 0.5 if k < 5 else 0.58 + 0.04 * (k - 5))
            putf(curve3(bm, (sx * 0.06, y, zt - 0.04), (sx * wr[k] * 1.9, y, zt - 0.42), end, [0.032, 0.03, 0.02], n=9, nv=6), bone_dc)
        for k in range(4):
            b = Vector((sx * 0.26 + (k - 1.5) * 0.032, -0.82, 0.04))
            put(tube(bm, [b, b + Vector((0, -0.07, -0.002)), b + Vector((0, -0.13, -0.02))], [0.018, 0.014, 0.0], 5), DG_IRON)
            b2 = Vector((sx * 0.24 + (k - 1.5) * 0.03, 0.4, 0.04))
            put(tube(bm, [b2, b2 + Vector((0, -0.07, -0.002)), b2 + Vector((0, -0.13, -0.02))], [0.017, 0.013, 0.0], 5), DG_IRON)
    put(ell(bm, (0, 0.0, 0.78), (0.2, 0.42, 0.22), seg=10), DG_DARK)
    put(ell(bm, (0, -0.2, 0.74), (0.05, 0.07, 0.05), seg=8), ECS, EGS)
    cen = Vector((0, -0.95, 0.98))
    rm = Euler((math.pi / 2, 0, 0)).to_matrix()
    putf(torus(bm, cen, 0.11, 0.026, rot=(math.pi / 2, 0, 0), nu=18, nv=6), metal_dc)
    for k in range(8):
        a = k * math.pi / 4.0
        dv = rm @ Vector((math.cos(a), math.sin(a), 0.0))
        crystal(bm, put, cen + dv * 0.13, dv, 0.1, 0.017, DG_IRON if k % 2 == 0 else DG_RUST, nv=4)
    for k, c in enumerate(((0, -0.98, 0.84), (0, -1.0, 0.77), (0, -1.0, 0.7))):
        put(torus(bm, c, 0.03, 0.007, rot=(0.0 if k % 2 == 0 else 1.57, 0.2, 0.0), nu=10, nv=4), DG_IRON)
    rib(bm, put, [(-0.3, -0.25, 0.65), (-0.36, -0.22, 0.45), (-0.34, -0.3, 0.25)], 0.08, DG_CLOTH)
    rib(bm, put, [(0.3, 0.5, 0.7), (0.36, 0.55, 0.45), (0.33, 0.5, 0.22)], 0.09, DG_CLOTH)


MS["knochenhund"] = dict(name="Knochenhund", x=4.0, body=dg_body, big=dg_big, disp=bone_disp2, col=bone_col2, details=dg_details, rough=0.6, ems=3.0, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.42, 0.36, 0.25), edge_k=0.8, ao=1.0, sym=True, zh=1.2, k=2.1)


# ================================================================ MUMIE (x=8): gebeugt, greifend, Bandagenstreifen als echte Geometrie
MM_BRONZE, MM_DARK, MM_SKIN = (0.04, 0.12, 0.09), (0.003, 0.004, 0.004), (0.11, 0.08, 0.055)


def mm_parts():
    E = [((0, 0.15, 1.25), (0.34, 0.24, 0.22)), ((0, 0.02, 1.62), (0.36, 0.26, 0.30)), ((0, -0.2, 1.98), (0.46, 0.32, 0.36)), ((0, 0.05, 2.12), (0.34, 0.28, 0.26)),
         ((0, -0.75, 2.3), (0.18, 0.21, 0.22)), ((0, -0.88, 2.1), (0.12, 0.14, 0.09))]
    Sg = [((0, -0.3, 2.2), (0, -0.62, 2.3), (0.13, 0.12))]
    for sx in (-1, 1):
        E += [((sx * 0.52, -0.22, 2.12), (0.17, 0.17, 0.17)), ((sx * 0.66, -0.35, 1.7), (0.105, 0.105, 0.105)), ((sx * 0.4, -1.08, 1.85), (0.07, 0.1, 0.035)),
              ((sx * 0.24, -0.2, 0.7), (0.115, 0.115, 0.115)), ((sx * 0.2, -0.12, 0.08), (0.09, 0.24, 0.07)), ((sx * 0.2, 0.12, 0.11), (0.08, 0.08, 0.09))]
        Sg += [((sx * 0.54, -0.24, 2.05), (sx * 0.66, -0.35, 1.7), (0.13, 0.1, 0.105)), ((sx * 0.66, -0.35, 1.7), (sx * 0.4, -1.0, 1.85), (0.1, 0.08, 0.06)),
               ((sx * 0.2, 0.12, 1.2), (sx * 0.24, -0.2, 0.7), (0.15, 0.12, 0.1)), ((sx * 0.24, -0.2, 0.7), (sx * 0.2, 0.12, 0.14), (0.105, 0.075, 0.065))]
    return E, Sg


MM_E, MM_S = mm_parts()
MM_SV = [(Vector(a), Vector(b) - Vector(a), (Vector(b) - Vector(a)).length_squared, list(rs)) for a, b, rs in MM_S]
MM_EV = [(Vector(c), r, (r[0] * r[1] * r[2]) ** (1.0 / 3.0)) for c, r in MM_E]


def mm_excess(p):
    best = 1e9
    for c, r, rg in MM_EV:
        f = math.sqrt(((p.x - c.x) / r[0]) ** 2 + ((p.y - c.y) / r[1]) ** 2 + ((p.z - c.z) / r[2]) ** 2)
        e = (f - 1.0) * rg
        if e < best:
            best = e
    for a, ab, l2, rs in MM_SV:
        t = clamp((p - a).dot(ab) / l2)
        e = (p - (a + ab * t)).length - prof(rs, t)
        if e < best:
            best = e
    return best


def mm_body(bm):
    for c, r in MM_E:
        ell(bm, c, r, seg=20)
    for a, b, rs in MM_S:
        seg(bm, a, b, list(rs), n=7, nv=14)
    rnd = random.Random(11)

    def lring(C, ax, R, hw, tilt):
        ax = Vector(ax).normalized()
        ref = Vector((0, 0, 1)) if abs(ax.z) < 0.9 else Vector((1, 0, 0))
        u = ax.cross(ref).normalized()
        ang = rnd.uniform(0.0, 6.283)
        ax2 = (ax + (u * math.cos(ang) + ax.cross(u) * math.sin(ang)) * math.tan(tilt)).normalized()
        seg(bm, Vector(C) - ax2 * hw, Vector(C) + ax2 * hw, [R, R], n=2, nv=16)

    for a, b, rs in MM_S[1:]:
        av, bv = Vector(a), Vector(b)
        L = (bv - av).length
        t = rnd.uniform(0.02, 0.08)
        while t < 0.97:
            if rnd.random() < 0.82:
                lring(av + (bv - av) * t, bv - av, prof(list(rs), t) + rnd.uniform(0.015, 0.03), rnd.uniform(0.04, 0.07), rnd.uniform(0.0, 0.4))
            t += rnd.uniform(0.05, 0.09) / L

    def sect(z, Es):
        best = None
        for c, r in Es:
            s2 = 1.0 - ((z - c[2]) / r[2]) ** 2
            if s2 > 0.02:
                s = math.sqrt(s2)
                if best is None or r[0] * s > best[2]:
                    best = (c[0], c[1], r[0] * s, r[1] * s)
        return best

    def slab(z, Es, hz, dr, tl):
        sc_ = sect(z, Es)
        if sc_ is None:
            return
        cx, cy, rx, ry = sc_
        rot = Euler((rnd.uniform(-tl, tl), rnd.uniform(-tl, tl), 0.0)).to_matrix().to_4x4()
        m = Matrix.Translation((cx, cy, z)) @ rot @ Matrix.Diagonal((rx + dr, ry + dr, hz * 2.0, 1.0))
        vs = tube(bm, [(0, 0, -0.5), (0, 0, 0.5)], [1.0, 1.0], 22)
        bmesh.ops.transform(bm, matrix=m, verts=vs)

    z = 1.08
    while z < 2.42:
        if rnd.random() < 0.88:
            slab(z, MM_E[:4], rnd.uniform(0.03, 0.055), rnd.uniform(0.012, 0.026), 0.14)
        z += rnd.uniform(0.05, 0.09)
    for zz, dr, hz in ((2.46, 0.015, 0.045), (2.05, 0.015, 0.04)):
        slab(zz, MM_E[4:6], hz, dr, 0.15)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def mm_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.075, -0.94, 2.33))).length
        if r < 0.06:
            d -= 0.055 * (1.0 - r / 0.06) ** 2
    return d


def mm_disp(p, nr, O):
    e = mm_excess(p)
    wrap = sstep(0.006, 0.014, e)
    d = 0.006 * noise.fractal(p * 9.0 + O[0], 0.5, 2.0, 3) * wrap
    d += 0.0025 * noise.noise(p * 70.0 + O[7])
    dd, pts = noise.voronoi(p * 16.0 + O[1])
    crack = 1.0 - sstep(0.0, 0.07, dd[1] - dd[0])
    d -= 0.006 * crack * (1.0 - wrap)
    d += 0.012 * noise.fractal(p * 2.0 + O[2], 0.5, 2.0, 3) * (1.0 - wrap)
    zlow = 1.0 - sstep(0.2, 1.3, p.z)
    mold = clamp(sstep(0.4, 0.65, noise.fractal(p * 2.6 + O[5], 0.5, 2.0, 3)) * (0.3 + 0.7 * zlow))
    d += 0.004 * mold * (0.5 + 0.5 * noise.noise(p * 25.0 + O[6]))
    tone = 0.5 + 0.5 * noise.noise(Vector((e * 50.0, 1.7, 3.1)) + O[3])
    stain = clamp(0.6 * tone + 0.4 * (0.5 + 0.5 * noise.fractal(p * 1.7 + O[6], 0.5, 2.0, 3)))
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    return d, (wrap, stain, mold, grime, crack, 0.0)


def mm_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 4.0 + O[6], 0.5, 2.0, 3)
    lin = lerp3((0.15, 0.125, 0.08), (0.46, 0.4, 0.29), t)
    lin = lerp3(lin, (0.16, 0.12, 0.06), m[1] * 0.6)
    lin = lerp3(lin, (0.045, 0.04, 0.03), m[3] * 0.65)
    lin = lerp3(lin, (0.05, 0.075, 0.058), clamp(m[2] * 1.3) * 0.85)
    skin = lerp3((0.035, 0.025, 0.018), (0.08, 0.055, 0.04), t)
    skin = lerp3(skin, (0.02, 0.015, 0.012), m[4] * 0.8)
    base = lerp3(skin, lin, m[0])
    base = mul3(base, 1.0 - 0.5 * clamp(-cav))
    return base, (0.0, 0.0, 0.0)


def mm_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    EYE, EG = (0.3, 1.0, 0.8), (0.2, 0.95, 0.75)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.075, -0.915, 2.33), (0.026, 0.022, 0.026), seg=8), EYE, EG)
    put(ell(bm, (0, -0.99, 2.17), (0.075, 0.035, 0.03), seg=10), MM_DARK)
    put(torus(bm, (0, -0.545, 1.85), 0.05, 0.012, rot=(math.pi / 2, 0, 0), nu=16, nv=5), MM_BRONZE)
    put(ell(bm, (0, -0.56, 1.85), (0.03, 0.02, 0.03), seg=8), EYE, EG)
    for sx in (-1, 1):
        for k in range(4):
            b = Vector((sx * 0.4 + (k - 1.5) * 0.032, -1.16, 1.85))
            put(curve3(bm, b, b + Vector((0, -0.1, -0.02)), b + Vector((0, -0.17, -0.1)), [0.017, 0.013, 0.0], n=6, nv=5), MM_SKIN)
        put(curve3(bm, Vector((sx * 0.36, -1.06, 1.85)), Vector((sx * 0.3, -1.12, 1.85)), Vector((sx * 0.27, -1.18, 1.8)), [0.019, 0.014, 0.0], n=5, nv=5), MM_SKIN)
        put(band(bm, Vector((sx * 0.66, -0.35, 1.7)), Vector((sx * 0.4, -1.0, 1.85)), [0.1, 0.08, 0.06], 0.88, 0.035, 0.02), MM_BRONZE)
        ribf(bm, putf, [(sx * 0.72, -0.35, 1.7), (sx * 0.8, -0.25, 1.4), (sx * 0.84, -0.2, 1.05)], 0.09, linen_dc)
        ribf(bm, putf, [(sx * 0.7, -0.4, 1.66), (sx * 0.74, -0.45, 1.35), (sx * 0.7, -0.4, 1.12)], 0.06, linen_dc)
        ribf(bm, putf, [(sx * 0.4, -1.0, 1.8), (sx * 0.46, -0.95, 1.55), (sx * 0.52, -0.9, 1.25)], 0.07, linen_dc)
        ribf(bm, putf, [(sx * 0.15, -0.15, 1.4), (sx * 0.22, -0.24, 1.0), (sx * 0.2, -0.2, 0.62)], 0.1, linen_dc)
        ribf(bm, putf, [(sx * 0.3, -0.45, 1.5), (sx * 0.36, -0.5, 1.15), (sx * 0.33, -0.44, 0.85)], 0.07, linen_dc)
        ribf(bm, putf, [(sx * 0.2, 0.4, 1.5), (sx * 0.28, 0.55, 1.0), (sx * 0.3, 0.62, 0.5)], 0.12, linen_dc)
        ribf(bm, putf, [(sx * 0.1, 0.45, 1.6), (sx * 0.12, 0.6, 1.2), (sx * 0.08, 0.66, 0.8)], 0.07, linen_dc)
        ribf(bm, putf, [(sx * 0.3, 0.3, 2.3), (sx * 0.4, 0.5, 1.8), (sx * 0.42, 0.6, 1.2)], 0.11, linen_dc)
        ribf(bm, putf, [(sx * 0.3, -0.5, 1.95), (sx * 0.4, -0.52, 1.7), (sx * 0.46, -0.45, 1.4)], 0.08, linen_dc)
        ribf(bm, putf, [(sx * 0.3, -0.1, 0.95), (sx * 0.34, -0.15, 0.6), (sx * 0.34, -0.1, 0.25)], 0.09, linen_dc)
        ribf(bm, putf, [(sx * 0.2, -0.3, 0.55), (sx * 0.28, -0.35, 0.35), (sx * 0.24, -0.3, 0.12)], 0.06, linen_dc)
    ribf(bm, putf, [(0, -0.55, 2.5), (0.0, -0.3, 2.5), (0.1, -0.05, 2.2), (0.14, 0.05, 1.9)], 0.08, linen_dc)
    ribf(bm, putf, [(0.05, -0.6, 2.48), (0.12, -0.35, 2.52), (0.25, -0.1, 2.3), (0.3, 0.1, 1.95)], 0.06, linen_dc)


MS["mumie"] = dict(name="Mumie", x=8.0, body=mm_body, big=mm_big, disp=mm_disp, col=mm_col, details=mm_details, rough=0.85, ems=3.0, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.55, 0.49, 0.36), edge_k=0.6, ao=1.0, sym=True, k=1.3)


# ================================================================ GRUFTSPINNE (x=12)
SP_HC, SP_HR = (0.0, -0.6, 0.95), (0.28, 0.28, 0.26)
SP_CHIT, SP_BONE, SP_WEB = (0.02, 0.045, 0.045), (0.26, 0.22, 0.14), (0.2, 0.22, 0.2)


def sp_leg(sx, i):
    th = math.radians((58, 24, -14, -46)[i])
    d = Vector((sx * math.cos(th), -math.sin(th), 0.0))
    C = Vector((sx * 0.3, -0.5 + 0.25 * i, 0.82))
    zK, zM, zT = (1.75, 1.5, 0.75) if i == 0 else (1.45, 0.75, 0.0)
    K = C + d * 0.5 + Vector((0, 0, zK - 0.82))
    M = K + d * 0.55 + Vector((0, 0, zM - zK))
    T = M + d * 0.4 + Vector((0, 0, zT - zM))
    return C, K, M, T, d


def sp_body(bm):
    ell(bm, (0, -0.35, 0.85), (0.42, 0.5, 0.32), seg=22)
    ell(bm, SP_HC, SP_HR, seg=20)
    ell(bm, (0, 0.05, 0.88), (0.2, 0.2, 0.16), seg=12)
    ell(bm, (0, 0.75, 1.0), (0.64, 0.85, 0.58), rot=(0.25, 0, 0), seg=28)
    for sx in (-1, 1):
        ell(bm, (sx * 0.13, -0.88, 0.72), (0.1, 0.12, 0.15), seg=12)
        seg(bm, (sx * 0.3, -0.75, 0.78), (sx * 0.28, -1.1, 0.72), [0.06, 0.045], n=5, nv=9)
        seg(bm, (sx * 0.28, -1.1, 0.72), (sx * 0.22, -1.22, 0.45), [0.045, 0.03], n=5, nv=8)
        for i in range(4):
            C, K, M, T, d = sp_leg(sx, i)
            ell(bm, C, (0.11, 0.11, 0.11), seg=10)
            seg(bm, C, K, [0.1, 0.08], n=6, nv=10)
            ell(bm, K, (0.085, 0.085, 0.085), seg=10)
            seg(bm, K, M, [0.08, 0.06], n=7, nv=10)
            ell(bm, M, (0.06, 0.06, 0.06), seg=8)
            seg(bm, M, T, [0.055, 0.03, 0.016], n=7, nv=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def sp_disp(p, nr, O):
    d = 0.008 * noise.fractal(p * 4.0 + O[0], 0.5, 2.0, 3)
    dd, pts = noise.voronoi(p * 6.5 + O[1])
    edge = max(0.0, 1.0 - (dd[1] - dd[0]) / 0.1)
    d -= 0.012 * edge
    dd2, pts2 = noise.voronoi(p * 28.0 + O[2])
    rr = dd2[0] / 0.5
    bump = math.sqrt(1.0 - rr * rr) if rr < 1.0 else 0.0
    d += 0.006 * bump
    e = (p.x / 0.7) ** 2 + ((p.y - 0.75) / 0.95) ** 2 + ((p.z - 1.0) / 0.65) ** 2
    ab = 1.0 - sstep(0.9, 1.15, e)
    gl = sstep(0.82, 1.0, abs(((p.y * 5.0) % 1.0) - 0.5) * 2.0) * ab
    d -= 0.01 * gl
    dd3, pts3 = noise.voronoi(p * 7.0 + O[3])
    dot = (1.0 - sstep(0.12, 0.26, dd3[0])) * ab * (1.0 if noise.noise(pts3[0] * 3.0 + O[4]) > 0.0 else 0.0) * sstep(-0.3, 0.3, nr.z)
    d -= 0.004 * dot
    web = clamp(sstep(0.45, 0.7, noise.fractal(p * 2.4 + O[5], 0.5, 2.0, 3)) * (0.3 + 0.7 * (1.0 - sstep(0.0, 1.2, p.z))))
    d += 0.003 * noise.noise(p * 50.0 + O[7])
    return d, (edge, bump, dot, ab, web, gl)


def sp_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 2.5 + O[6], 0.5, 2.0, 3)
    base = lerp3((0.012, 0.028, 0.03), (0.04, 0.07, 0.065), t)
    base = mul3(base, 1.0 - 0.55 * clamp(m[0]))
    base = lerp3(base, (0.09, 0.12, 0.1), clamp(m[1]) * 0.45)
    base = lerp3(base, (0.02, 0.035, 0.05), m[3] * 0.5)
    base = lerp3(base, (0.12, 0.14, 0.12), m[4] * 0.55)
    base = mul3(base, 1.0 - 0.25 * m[5])
    base = lerp3(base, (0.1, 0.5, 0.45), clamp(m[2] * 1.5))
    return base, mul3((0.1, 0.95, 0.75), clamp(m[2] * 1.2 + 0.3 * m[5]))


def sp_details(bm, colored):
    put = make_put(bm, colored)
    EYE, EG = (0.3, 1.0, 0.8), (0.2, 0.95, 0.75)
    for sx in (-1, 1):
        for dv, r in (((sx * 0.3, -1.0, 0.28), 0.06), ((sx * 0.75, -0.8, 0.2), 0.045), ((sx * 0.2, -0.7, 0.9), 0.03), ((sx * 1.0, -0.45, 0.35), 0.03)):
            put(ell(bm, surf(SP_HC, SP_HR, dv), (r, r * 0.8, r), seg=10), EYE, EG)
        put(curve3(bm, (sx * 0.13, -0.97, 0.66), (sx * 0.11, -1.08, 0.45), (sx * 0.07, -1.02, 0.2), [0.05, 0.035, 0.0], n=8, nv=7), SP_BONE)
        put(ell(bm, (sx * 0.2, -1.23, 0.42), (0.05, 0.05, 0.05), seg=8), SP_CHIT)
        for i in range(4):
            C, K, M, T, d = sp_leg(sx, i)
            up = Vector((0, 0, 1))
            for t in (0.3, 0.62):
                crystal(bm, put, K + (M - K) * t, d * 0.6 + up * 0.8, 0.16, 0.02, SP_BONE, nv=4)
            for t in (0.4, 0.72):
                crystal(bm, put, M + (T - M) * t, d * 0.8 + up * 0.5, 0.12, 0.016, SP_BONE, nv=4)
        rib(bm, put, [(sx * 0.1, 1.5, 0.82), (sx * 0.2, 1.75, 0.4), (sx * 0.1, 1.8, 0.02)], 0.03, SP_WEB, n=7, th=0.006)
    put(ell(bm, (0, 1.58, 0.8), (0.12, 0.1, 0.1), seg=10), SP_CHIT)
    rib(bm, put, [(0.0, 1.55, 0.8), (0.05, 1.7, 0.4), (0.0, 1.75, 0.02)], 0.03, SP_WEB, n=7, th=0.006)
    for k in range(5):
        y = 0.3 + 0.28 * k
        z = 1.0 + 0.55 * math.sqrt(max(0.0, 1.0 - ((y - 0.75) / 0.85) ** 2))
        crystal(bm, put, (0, y, z), (0, 0.3, 1.0), 0.18, 0.03, SP_BONE, nv=5)


MS["gruftspinne"] = dict(name="Gruftspinne", x=12.0, body=sp_body, big=None, disp=sp_disp, col=sp_col, details=sp_details, rough=0.4, ems=3.0, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.08, 0.12, 0.1), edge_k=0.4, ao=0.75, sym=True, k=1.1)

# ---------------------------------------------------------------- Vorschau (Troll-Kamera/Licht, temporaer)
SC = bpy.context.scene
COL = bpy.data.collections["COL_DetailTest"]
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
    OURS = ("SM_Monster_Skelett_Detail", "SM_Monster_Knochenhund_Detail", "SM_Monster_Mumie_Detail", "SM_Monster_Gruftspinne_Detail")
    hid = []
    for o_ in COL.objects:
        if o_.name.startswith("SM_Monster_") and o_.name not in OURS and not o_.hide_render:
            o_.hide_render = True
            hid.append(o_)
    tmp = []
    cx = 6.0
    cd = bpy.data.cameras.new("DT_tmp_cam")
    cd.lens = 40.0
    co = bpy.data.objects.new("DT_tmp_cam", cd)
    COL.objects.link(co)
    co.location = (cx, -35.0, 6.6)
    co.rotation_euler = (Vector((cx, -16.0, 2.0)) - Vector(co.location)).to_track_quat("-Z", "Y").to_euler()
    tmp.append(co)
    for nm, off, en, col, sz in (("key", (-6.0, -7.0, 7.0), 1900.0, (1.0, 0.82, 0.62), 5.0), ("rim", (7.5, 7.0, 4.5), 1500.0, (0.45, 0.6, 1.0), 5.0), ("fill", (3.0, -9.5, -4.0), 260.0, (0.7, 0.75, 1.0), 5.0)):
        loc = Vector((cx + off[0], -16.0 + off[1], 1.2 + off[2]))
        ld = bpy.data.lights.new("DT_tmp_" + nm, "AREA")
        ld.energy = en
        ld.color = col
        ld.size = sz
        lo = bpy.data.objects.new("DT_tmp_" + nm, ld)
        COL.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((cx, -16.0, 1.5)) - loc).to_track_quat("-Z", "Y").to_euler()
        tmp.append(lo)
    try:
        SC.camera = co
        SC.render.resolution_x = 2000
        SC.render.resolution_y = 700
        SC.render.resolution_percentage = 100
        bpy.ops.render.render()
        bpy.data.images["Render Result"].save_render(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\blender\\renders\\detail_e2a.png")
    finally:
        SC.camera = cam_prev
        SC.render.resolution_x, SC.render.resolution_y, SC.render.resolution_percentage = res
        for nm, ex in excl.items():
            lcs[nm].exclude = ex
        for o_ in hid:
            o_.hide_render = False
        for o in tmp:
            dat = o.data
            oname = o.name
            bpy.data.objects.remove(o, do_unlink=True)
            if dat is not None and dat.users == 0 and oname.startswith("DT_tmp_") and not isinstance(dat, bpy.types.Mesh):
                if isinstance(dat, bpy.types.Camera):
                    bpy.data.cameras.remove(dat)
                else:
                    bpy.data.lights.remove(dat)
    return {"render": "blender/renders/detail_e2a.png", "camera_back": SC.camera.name if SC.camera else None, "res_back": [SC.render.resolution_x, SC.render.resolution_y]}

result = {k_: run(k_) for k_ in ("skelett", "knochenhund", "mumie", "gruftspinne")}
result["preview"] = phase_preview()
bpy.ops.wm.save_mainfile()
