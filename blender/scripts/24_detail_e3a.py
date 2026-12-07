import bpy
import bmesh
import math
import random
import time
from mathutils import Vector, Matrix, Euler, noise
from mathutils.bvhtree import BVHTree

# 24_detail_e3a - Pump & Smash: Ebene 3 (Hoellenschlund), Reihe y=-24: Lavawurm (x=0), Feuerimp (x=4), Magmakrabbe (x=8), Aschegeist (x=12).
# Pipeline wie 23_detail_e2b.py (Export laeuft getrennt, je Monster ein eigener Aufruf). Bibliotheksteil (Helfer + Phasen) -> Monsterdefinitionen -> Ablauf.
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


def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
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
        if isinstance(dv, Vector):
            v.co = v.co + dv
        elif dv != 0.0:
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
    sel(low)
    low.data.transform(Matrix.Translation((0.0, 0.0, -zmin)))
    low.data.update()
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
    LOC = (S["x"], -24.0, 0.0)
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

def make_putg(bm, colored):
    cl = bm.verts.layers.float_color.get("Color") if colored else None
    gl = bm.verts.layers.float_color.get("Glow") if colored else None

    def putg(vs, fn, gfn=None):
        if cl is None:
            return
        for v in vs:
            c = fn(v.co)
            g = gfn(v.co) if gfn is not None else (0.0, 0.0, 0.0)
            v[cl] = (c[0], c[1], c[2], 1.0)
            v[gl] = (g[0], g[1], g[2], 1.0)

    return putg


def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
    """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
    d = Vector(d).normalized()
    up = Vector(up).normalized()
    pts = [Vector(base)]
    ang = 0.0
    for ln in lens:
        dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
        pts.append(pts[-1] + dv * ln)
        ang += curl
    n = len(pts)
    rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
    vs = tube(bm, pts[:-1], rad, 6)
    for q in pts[1:-2]:
        vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
    putf(vs, fn)
    putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)


def ellb(bm, c, ax, rp, ra, seg=14):
    """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
    ax = Vector(ax).normalized()
    ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
    u = ref.cross(ax).normalized()
    w = ax.cross(u)
    g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
    m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
    bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
    return g["verts"]


def boxb(bm, c, sz, xa, za, bev=0.02):
    """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
    xa = Vector(xa).normalized()
    za = Vector(za)
    za = (za - xa * za.dot(xa)).normalized()
    ya = za.cross(xa)
    g = bmesh.ops.create_cube(bm, size=1.0)
    vs = g["verts"]
    fs0 = list({f for v in vs for f in v.link_faces})
    m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
    bmesh.ops.transform(bm, matrix=m, verts=vs)
    es = list({e for v in vs for e in v.link_edges})
    r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
    return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})


def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
    d = Vector(d).normalized()
    p = Vector(p)
    b = Vector(bend) if bend is not None else Vector((0, 0, 0))
    put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)


# ================================================================ gemeinsam (e3a): Hoellenfarben
EMB, EMB2 = (1.0, 0.22, 0.04), (1.0, 0.45, 0.08)
TOOTH = (0.3, 0.26, 0.19)


def _fr(co, sc, off, o=3):
    return 0.5 + 0.5 * noise.fractal(co * sc + Vector(off), 0.5, 2.0, o)


def rock_dc(co):
    c = lerp3((0.03, 0.03, 0.034), (0.17, 0.16, 0.155), _fr(co, 6.0, (2, 7, 3)))
    c = lerp3(c, (0.11, 0.05, 0.035), sstep(0.6, 0.8, _fr(co, 3.0, (5, 1, 8))) * 0.5)
    return lerp3(c, (0.012, 0.012, 0.013), sstep(0.55, 0.75, _fr(co, 10.0, (1, 4, 2))) * 0.6)


def char_dc(co):
    c = lerp3((0.012, 0.01, 0.01), (0.08, 0.055, 0.048), _fr(co, 7.0, (3, 1, 6)))
    return lerp3(c, (0.12, 0.04, 0.025), sstep(0.62, 0.82, _fr(co, 3.0, (8, 2, 4))) * 0.5)


def horn_dc(co):
    return lerp3((0.014, 0.012, 0.012), (0.17, 0.125, 0.09), _fr(co, 9.0, (4, 4, 1), 2) ** 1.6)


def tooth_dc(co):
    return lerp3((0.12, 0.1, 0.07), (0.34, 0.29, 0.2), _fr(co, 14.0, (6, 2, 5), 2))


def ember_g(co):
    return mul3(EMB, 0.75 + 0.25 * noise.noise(co * 14.0))


# ================================================================ LAVAWURM (x=0): riesiger Wurm, baeumt sich aus dem Boden auf, rundes Maul mit Zahnkraenzen, Basaltplatten, Glut in den Fugen
LW_PATH = [(0, 1.0, -0.05), (0, 1.08, 0.9), (0, 0.8, 2.0), (0, 0.1, 2.65), (0, -0.7, 2.35)]
LW_RS = [0.64, 0.6, 0.54, 0.49, 0.46, 0.5, 0.54]
LW_NS = 15
LW_NSM = 60
LW_RM, LW_F0, LW_FR = 0.32, -0.32, 0.15


def lw_pt(t):
    return bez(LW_PATH, t)


def lw_tn(t):
    return (bez(LW_PATH, min(1.0, t + 0.01)) - bez(LW_PATH, max(0.0, t - 0.01))).normalized()


def lw_dors(t):
    tn = lw_tn(t)
    return Vector((0.0, tn.z, -tn.y))


def lw_r(t):
    return prof(LW_RS, t)


LW_YZ = [(lw_pt(i / float(LW_NSM)).y, lw_pt(i / float(LW_NSM)).z) for i in range(LW_NSM + 1)]
LW_DR = [lw_dors(i / float(LW_NSM)) for i in range(LW_NSM + 1)]
LW_AX = lw_tn(1.0)
LW_MC = lw_pt(1.0) + LW_AX * 0.12


def lw_t(p):
    y, z = p.y, p.z
    bi, bd = 0, 1e9
    for i in range(0, LW_NSM + 1, 4):
        a, b = LW_YZ[i]
        d = (y - a) * (y - a) + (z - b) * (z - b)
        if d < bd:
            bd, bi = d, i
    for i in range(max(0, bi - 3), min(LW_NSM, bi + 3) + 1):
        a, b = LW_YZ[i]
        d = (y - a) * (y - a) + (z - b) * (z - b)
        if d < bd:
            bd, bi = d, i
    best, bt = 1e9, float(bi)
    for j in (bi - 1, bi):
        if j < 0 or j >= LW_NSM:
            continue
        a0, b0 = LW_YZ[j]
        a1, b1 = LW_YZ[j + 1]
        dy, dz = a1 - a0, b1 - b0
        u = clamp(((y - a0) * dy + (z - b0) * dz) / (dy * dy + dz * dz))
        d = (y - a0 - dy * u) ** 2 + (z - b0 - dz * u) ** 2
        if d < best:
            best, bt = d, j + u
    return bt / float(LW_NSM)


def lw_body(bm):
    pts = [lw_pt(k / 28.0) for k in range(29)]
    tube(bm, pts, [lw_r(k / 28.0) for k in range(29)], 20)
    for k in range(LW_NS):
        t = 0.05 + 0.88 * (k + 0.5) / LW_NS
        r = lw_r(t)
        ellb(bm, lw_pt(t), lw_tn(t), (r * 1.13, r * 1.13), 0.16, seg=20)
    ellb(bm, LW_MC - LW_AX * 0.10, LW_AX, (0.57, 0.57), 0.3, seg=24)
    ell(bm, (0, 1.0, 0.05), (1.0, 1.0, 0.28), seg=22)
    for sx in (-1, 1):
        for x, y, rr in ((0.7, 0.55, 0.26), (0.85, 1.05, 0.3), (0.62, 1.55, 0.26), (0.2, 1.85, 0.28)):
            ell(bm, (sx * x, y, 0.12), (rr, rr, rr * 0.75), seg=12)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def lw_f(r):
    return LW_F0 + (LW_FR - LW_F0) * (r / LW_RM) ** 2


def lw_big(p, nr):
    if p.z < 0.0:
        return Vector((0.0, 0.0, -p.z))
    d = p - LW_MC
    a = d.dot(LW_AX)
    if a > -0.45:
        r = (d - LW_AX * a).length
        if r < LW_RM:
            f = lw_f(r)
            if a > f:
                return LW_AX * (f - a)
    return 0.0


def lw_disp(p, nr, O):
    t = lw_t(p)
    ph = (t - 0.05) / (0.88 / LW_NS)
    fr = ph - math.floor(ph)
    gd = min(fr, 1.0 - fr)
    inb = sstep(0.0, 0.03, t) * (1.0 - sstep(0.93, 0.99, t))
    groove = (1.0 - sstep(0.0, 0.16, gd)) * inb
    dors = nr.dot(LW_DR[int(t * LW_NSM + 0.5)]) * 0.5 + 0.5
    d = 0.012 * noise.fractal(p * 4.0 + O[0], 0.5, 2.0, 4)
    dd, pts = noise.voronoi(p * 16.0 + O[1])
    cell = 1.0 - sstep(0.0, 0.1, dd[1] - dd[0])
    d -= 0.009 * cell
    d += 0.006 * math.sin(ph * 6.2832 * 3.0 + 2.0 * noise.noise(p * 3.0 + O[2])) * inb
    d -= 0.05 * groove
    cr = 1.0 - sstep(0.0, 0.03, abs(noise.noise(p * 6.5 + O[3])))
    d -= 0.014 * cr
    zb = 1.0 - sstep(0.12, 0.45, p.z)
    d += zb * (0.035 * noise.fractal(p * 7.0 + O[4], 0.5, 2.0, 4) + 0.018 * noise.noise(p * 20.0 + O[5]))
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    d += 0.0025 * noise.noise(p * 44.0 + O[7])
    return d, (cr, groove, dors, grime, zb, cell)


def lw_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 4)
    skin = lerp3((0.018, 0.012, 0.011), (0.12, 0.05, 0.035), t)
    skin = lerp3(skin, (0.21, 0.08, 0.05), sstep(0.2, 0.7, 1.0 - m[2]) * 0.55)
    skin = lerp3(skin, (0.006, 0.005, 0.005), m[5] * 0.7)
    skin = mul3(skin, 1.0 - 0.55 * m[3])
    skin = lerp3(skin, (0.004, 0.003, 0.003), clamp(m[0] * 1.3) * 0.9)
    base = lerp3(skin, lerp3((0.04, 0.04, 0.045), (0.17, 0.16, 0.155), t), m[4])
    base = lerp3(base, (0.004, 0.003, 0.003), m[1] * 0.9)
    base = mul3(base, 1.0 - 0.5 * clamp(-cav))
    g = sstep(0.55, 0.95, m[1]) * (0.55 + 0.45 * noise.noise(p * 12.0 + O[3])) * (0.4 + 0.6 * sstep(0.3, 0.7, 0.5 + 0.5 * noise.fractal(p * 2.5 + O[4], 0.5, 2.0, 3)))
    g = max(g, sstep(0.55, 1.0, m[0]) * 0.55 * sstep(0.5, 0.75, 0.5 + 0.5 * noise.fractal(p * 2.0 + O[2], 0.5, 2.0, 3)))
    d = p - LW_MC
    a = d.dot(LW_AX)
    r = (d - LW_AX * a).length
    if r < LW_RM * 1.03 and a < lw_f(r) + 0.06:
        base = lerp3(base, (0.05, 0.012, 0.01), 0.85)
        g = max(g, clamp(0.95 * sstep(-0.02, -0.3, a)))
    return base, mul3(EMB, clamp(g))


def lw_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    rnd = random.Random(61)
    X = Vector((1.0, 0.0, 0.0))
    for k in range(LW_NS):
        t = 0.05 + 0.88 * (k + 0.5) / LW_NS
        c0, tn, D = lw_pt(t), lw_tn(t), lw_dors(t)
        rr = lw_r(t) * 1.13
        for a in (-1.15, -0.58, 0.0, 0.58, 1.15):
            dirn = (D * math.cos(a) + X * math.sin(a)).normalized()
            wd = rr * (0.5 if abs(a) < 1.0 else 0.42)
            putf(boxb(bm, c0 + dirn * rr, (wd, 0.15 + 0.02 * ((k + int(abs(a) * 3)) % 2), 0.065), tn.cross(dirn).normalized(), dirn, 0.02), rock_dc)
        if k % 2 == 1:
            spike(bm, put, c0 + D * (rr + 0.04), D - tn * 0.45, 0.3 - 0.12 * t, 0.05, (0.06, 0.05, 0.05))
            for sx in (-1, 1):
                dd_ = (D * 0.45 + X * sx * 0.9).normalized()
                spike(bm, put, c0 + (D * 0.5 + X * sx * 0.87).normalized() * (rr + 0.03), dd_ - tn * 0.4, 0.17, 0.035, (0.06, 0.05, 0.05))
    AXv = LW_AX
    Dh = lw_dors(1.0)
    V = AXv.cross(X).normalized()
    U = X
    Cb = LW_MC - AXv * 0.10
    for sx in (-1, 1):
        B = Cb + (Dh * 0.9 + X * sx * 0.55).normalized() * 0.52
        putf(curve3(bm, B, B + Dh * 0.3 - AXv * 0.15 + X * sx * 0.2, B + Dh * 0.4 - AXv * 0.6 + X * sx * 0.1, [0.075, 0.05, 0.0], n=8, nv=6), horn_dc)
        E = Cb + (Dh * 0.62 + X * sx * 0.52).normalized() * 0.55 + AXv * 0.08
        put(ell(bm, E, (0.06, 0.06, 0.06), seg=8), (0.004, 0.003, 0.003))
        put(ell(bm, E + (E - Cb).normalized() * 0.02, (0.035, 0.035, 0.035), seg=8), EMB2, EMB2)
    for j in range(8):
        ph = 6.2832 * j / 8.0 + 0.2
        rad = U * math.cos(ph) + V * math.sin(ph)
        c = LW_MC + rad * (LW_RM + 0.09) + AXv * 0.12
        za = (rad * 0.75 + AXv * 0.65).normalized()
        putf(boxb(bm, c, (0.15, 0.2, 0.07), rad.cross(AXv).normalized(), za, 0.02), rock_dc)
        if j % 2 == 0:
            spike(bm, put, c + za * 0.03, rad * 0.3 + AXv, 0.24, 0.04, (0.2, 0.17, 0.12))
    for rr, n, ln, br in ((0.285, 16, 0.15, 0.026), (0.19, 11, 0.12, 0.024), (0.09, 6, 0.09, 0.02)):
        a0 = lw_f(rr)
        for j in range(n):
            ph = 6.2832 * (j + (0.5 if rr < 0.2 else 0.0)) / n
            rad = U * math.cos(ph) + V * math.sin(ph)
            b0 = LW_MC + rad * rr + AXv * (a0 + 0.01)
            dv = (-rad * 0.7 + AXv * 0.75).normalized()
            l_ = ln * (0.8 + 0.4 * rnd.random())
            put(tube(bm, [b0, b0 + dv * l_ * 0.5, b0 + dv * l_], [br, br * 0.75, 0.0], 5), TOOTH)
    for k in range(13):
        a = 0.3 + k * 0.5 + 0.2 * rnd.random()
        rg = 0.85 + 0.3 * rnd.random()
        b0 = Vector((math.cos(a) * rg, 1.0 + math.sin(a) * rg, 0.02))
        dv = Vector((math.cos(a) * (0.45 + 0.3 * rnd.random()), math.sin(a) * (0.45 + 0.3 * rnd.random()), 1.0)).normalized()
        h = 0.3 + 0.35 * rnd.random()
        r0 = 0.14 + 0.07 * rnd.random()
        putf(tube(bm, [b0, b0 + dv * h * 0.45, b0 + dv * h], [r0, r0 * 0.8, 0.0], 5), rock_dc)
    for k in range(7):
        a = 0.9 + k * 0.55
        b0 = Vector((math.cos(a) * 0.95, 1.0 + math.sin(a) * 0.95, 0.0))
        dv = Vector((math.cos(a) * 0.3, math.sin(a) * 0.3, 1.0)).normalized()
        h = 0.5 + 0.4 * rnd.random()
        putf(tube(bm, [b0, b0 + dv * h * 0.5, b0 + dv * h, b0 + dv * (h + 0.14)], [0.13, 0.125, 0.11, 0.0], 6), rock_dc)


MS["lavawurm"] = dict(name="Lavawurm", x=0.0, body=lw_body, big=lw_big, disp=lw_disp, col=lw_col, details=lw_details, rough=0.62, ems=2.5, vox=(0.009, 0.0105, 0.013, 0.012), edge=(0.22, 0.15, 0.12), edge_k=0.55, ao=0.9, sym=True, zh=1.0, k=1.5)


# ================================================================ FEUERIMP (x=4): drahtiger Kobold-Daemon, gebueckt, Hoerner, Fledermausfluegel, Krallen, Grinsen, Flamme in der Hand
FI_CC, FI_CR = Vector((0.0, -0.1, 1.5)), (0.24, 0.2, 0.25)
FI_HD, FI_HR = Vector((0.0, -0.5, 1.85)), (0.17, 0.19, 0.155)
FI_ARM = {1: ((0.3, -0.08, 1.64), (0.52, -0.32, 1.5), (0.4, -0.62, 1.66)), -1: ((-0.3, -0.08, 1.64), (-0.5, -0.08, 1.2), (-0.42, -0.3, 0.82))}
FI_LEG = ((0.17, 0.2, 0.95), (0.25, -0.1, 0.66), (0.2, 0.22, 0.3), (0.2, -0.07, 0.045))


def fi_eye(sx):
    return surf(FI_HD, FI_HR, (sx * 0.5, -1.0, 0.2))


def fi_skin_dc(co):
    return lerp3((0.09, 0.022, 0.014), (0.3, 0.07, 0.038), _fr(co, 8.0, (3, 5, 2)))


def fi_body(bm):
    ell(bm, (0, 0.2, 0.95), (0.2, 0.17, 0.15), seg=16)
    tube(bm, [(0, 0.18, 1.0), (0, 0.03, 1.28), (0, -0.1, 1.5)], [0.15, 0.14, 0.2], 14)
    ell(bm, FI_CC, FI_CR, rot=(0.15, 0, 0), seg=20)
    ell(bm, (0, -0.04, 1.2), (0.14, 0.12, 0.15), seg=12)
    tube(bm, [(0, -0.2, 1.62), (0, -0.34, 1.74), (0, -0.43, 1.8)], [0.075, 0.068, 0.07], 10)
    ell(bm, FI_HD, FI_HR, seg=18)
    ell(bm, (0, -0.67, 1.77), (0.105, 0.13, 0.075), seg=12)
    ell(bm, (0, -0.63, 1.68), (0.085, 0.11, 0.04), rot=(-0.12, 0, 0), seg=10)
    ell(bm, (0, -0.6, 1.945), (0.155, 0.075, 0.05), rot=(0.2, 0, 0), seg=10)
    curve3(bm, (0, 0.3, 0.98), (0, 0.95, 0.85), (0, 1.15, 0.4), [0.06, 0.04, 0.022], n=10, nv=8)
    for sx in (-1, 1):
        ell(bm, (sx * 0.13, 0.12, 1.58), (0.06, 0.05, 0.07), seg=8)
        S0, E0, W0 = FI_ARM[sx]
        ell(bm, (sx * 0.29, -0.06, 1.64), (0.1, 0.09, 0.09), seg=10)
        seg(bm, S0, E0, [0.062, 0.04, 0.045], n=6, nv=9)
        ell(bm, E0, (0.05, 0.05, 0.05), seg=8)
        seg(bm, E0, W0, [0.045, 0.032, 0.04], n=6, nv=9)
        ell(bm, W0, (0.04, 0.04, 0.04), seg=8)
        ell(bm, Vector(W0) + Vector((0, -0.05, 0.0)), (0.045, 0.06, 0.03), seg=8)
        H, K, A, B = [Vector((sx * q[0], q[1], q[2])) for q in FI_LEG]
        ell(bm, H, (0.1, 0.1, 0.1), seg=10)
        seg(bm, H, K, [0.1, 0.07, 0.07], n=6, nv=10)
        ell(bm, K, (0.07, 0.07, 0.07), seg=8)
        seg(bm, K, A, [0.065, 0.04, 0.045], n=6, nv=9)
        ell(bm, A, (0.045, 0.045, 0.045), seg=8)
        seg(bm, A, B, [0.04, 0.034, 0.036], n=5, nv=8)
        ell(bm, B + Vector((0, -0.03, 0)), (0.05, 0.09, 0.04), seg=10)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def fi_big(p, nr):
    if p.z < 0.0:
        return Vector((0.0, 0.0, -p.z))
    d = 0.0
    for sx in (-1, 1):
        r = (p - fi_eye(sx)).length
        if r < 0.04:
            d -= 0.035 * (1.0 - r / 0.04) ** 2
    return d


def fi_disp(p, nr, O):
    d = 0.008 * noise.fractal(p * 5.0 + O[0], 0.5, 2.0, 4)
    dd, pts = noise.voronoi(p * 26.0 + O[1])
    cell = 1.0 - sstep(0.0, 0.1, dd[1] - dd[0])
    d -= 0.005 * cell
    cr = 1.0 - sstep(0.0, 0.028, abs(noise.noise(p * 8.0 + O[3])))
    d -= 0.012 * cr
    sc = 1.0 - sstep(0.0, 0.02, abs(noise.noise(Vector((p.x * 4.0, p.y * 4.0, p.z * 18.0)) + O[5])))
    d -= 0.006 * sc
    char = sstep(0.5, 0.72, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3))
    d += 0.007 * char * (0.5 + 0.5 * noise.noise(p * 30.0 + O[6]))
    ember = cr * sstep(0.5, 0.8, 0.5 + 0.5 * noise.fractal(p * 2.2 + O[2], 0.5, 2.0, 3))
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    d += 0.002 * noise.noise(p * 50.0 + O[7])
    return d, (cr, cell, char, grime, ember, sstep(-0.2, 0.6, -nr.y))


def fi_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 4)
    base = lerp3((0.09, 0.022, 0.014), (0.34, 0.075, 0.04), t)
    base = lerp3(base, (0.4, 0.12, 0.06), m[5] * 0.35)
    base = mul3(base, 1.0 - 0.5 * m[3])
    base = lerp3(base, (0.012, 0.01, 0.01), m[2] * 0.85)
    base = lerp3(base, (0.012, 0.006, 0.005), m[1] * 0.6)
    base = lerp3(base, (0.004, 0.003, 0.003), clamp(m[0] * 1.3) * 0.9)
    base = mul3(base, 1.0 - 0.5 * clamp(-cav))
    return base, mul3(EMB, clamp(m[4] * 0.95))


def fi_wing(bm, putf, sx):
    R0, E, W = Vector((sx * 0.13, 0.14, 1.6)), Vector((sx * 0.42, 0.34, 1.95)), Vector((sx * 0.55, 0.2, 2.3))
    F = [Vector((sx * 1.05, 0.5, 2.35)), Vector((sx * 1.1, 0.7, 1.85)), Vector((sx * 0.78, 0.7, 1.4)), Vector((sx * 0.16, 0.2, 1.35))]
    putf(seg(bm, R0, E, [0.045, 0.032, 0.035], n=5, nv=7), horn_dc)
    putf(seg(bm, E, W, [0.035, 0.026, 0.03], n=5, nv=7), horn_dc)
    for f in F[:3]:
        putf(curve3(bm, W, (W + f) * 0.5 + Vector((0, 0.05, 0.12)), f, [0.028, 0.02, 0.0], n=7, nv=5), horn_dc)
    for i in range(3):
        A, B = F[i], F[i + 1]
        grid = []
        for j in range(6):
            row = []
            for ii in range(5):
                u = ii / 4.0
                t = (0.15 + 0.85 * j / 5.0) * (1.0 - 0.18 * math.sin(math.pi * u))
                P = W + ((A - W) * (1.0 - u) + (B - W) * u) * t
                P.y += 0.08 * math.sin(math.pi * u) * t
                row.append(P)
            grid.append(row)
        for off, rev in ((0.008, sx > 0), (-0.008, sx < 0)):
            vs = [[bm.verts.new(P + Vector((0, off, 0))) for P in row] for row in grid]
            for j in range(5):
                for ii in range(4):
                    if j >= 3 and noise.noise(Vector((ii * 0.9 + i * 2.0, j * 0.8, sx * 3.0 + 1.7))) > 0.3:
                        continue
                    q = (vs[j][ii], vs[j][ii + 1], vs[j + 1][ii + 1], vs[j + 1][ii])
                    try:
                        bm.faces.new(q[::-1] if rev else q)
                    except ValueError:
                        pass
            bmesh.ops.delete(bm, geom=[v for row in vs for v in row if not v.link_faces], context="VERTS")
            putf([v for row in vs for v in row if v.is_valid], lambda co: lerp3((0.06, 0.014, 0.012), (0.22, 0.05, 0.034), 0.5 + 0.5 * noise.noise(co * 7.0)))


def fi_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    rnd = random.Random(71)
    for sx in (-1, 1):
        E = fi_eye(sx)
        put(ell(bm, E + Vector((0, 0.012, 0)), (0.032, 0.02, 0.02), seg=8), (0.5, 0.1, 0.02), mul3(EMB, 0.9))
        put(ell(bm, (sx * 0.03, -0.775, 1.79), (0.012, 0.012, 0.012), seg=6), (0.003, 0.003, 0.003))
        B = Vector((sx * 0.09, -0.55, 1.99))
        putf(curve3(bm, B, B + Vector((sx * 0.07, 0.05, 0.2)), B + Vector((sx * 0.02, 0.2, 0.34)), [0.045, 0.033, 0.0], n=7, nv=6), horn_dc)
        C = Vector((sx * 0.15, -0.46, 1.87))
        putf(curve3(bm, C, C + Vector((sx * 0.2, 0.0, 0.08)), C + Vector((sx * 0.36, 0.06, 0.2)), [0.04, 0.03, 0.0], n=6, nv=5), fi_skin_dc)
        spike(bm, put, (sx * 0.14, -0.58, 1.95), (sx * 0.7, -0.2, 0.7), 0.08, 0.02, (0.1, 0.08, 0.06))
    put(ell(bm, (0, -0.745, 1.735), (0.09, 0.045, 0.016), seg=8), (0.004, 0.002, 0.002), mul3(EMB, 0.3))
    for k in range(9):
        x = (k - 4) * 0.0185
        y = -0.67 - 0.125 * math.sqrt(max(0.0, 1.0 - (x / 0.105) ** 2))
        ln = 0.07 if k in (1, 7) else 0.035 + 0.02 * rnd.random()
        put(tube(bm, [Vector((x, y + 0.004, 1.745)), Vector((x, y - 0.005, 1.745 - ln))], [0.0095, 0.0], 4), TOOTH)
        put(tube(bm, [Vector((x * 0.9, y * 0.97, 1.722)), Vector((x * 0.9, y * 0.97 - 0.003, 1.722 + 0.03 + 0.02 * rnd.random()))], [0.008, 0.0], 4), TOOTH)
    spike(bm, put, (0, -0.7, 1.63), (0, -0.4, -1.0), 0.1, 0.02, (0.1, 0.08, 0.06))
    for sx in (-1, 1):
        for k in range(5):
            h = -0.35 + 0.2 * k
            P0 = surf(FI_CC, FI_CR, (sx * 0.45, 0.85, h))
            P1 = FI_CC + (surf(FI_CC, FI_CR, (sx * 1.0, 0.05, h)) - FI_CC) * 1.12
            P2 = surf(FI_CC, FI_CR, (sx * 0.45, -0.9, h))
            putf(curve3(bm, P0, P1, P2, [0.014, 0.017, 0.013], n=8, nv=5), fi_skin_dc)
    for k in range(8):
        q = bez([(0, 0.4, 1.0), (0, 0.12, 1.3), (0, 0.02, 1.72)], k / 7.0)
        spike(bm, put, q + Vector((0, 0.008, 0.0)), (0, 0.55, 0.85), 0.06 + 0.03 * math.sin(k * 0.4), 0.022, (0.12, 0.05, 0.035))
    tipp = Vector((0, 1.15, 0.4))
    putf(ell(bm, tipp + Vector((0, 0.05, -0.07)), (0.07, 0.015, 0.1), rot=(-0.35, 0, 0), seg=8), horn_dc)
    # Flamme in der rechten Hand
    W = Vector(FI_ARM[1][2])
    F0 = W + Vector((0.0, -0.1, 0.1))
    put(ell(bm, F0, (0.05, 0.05, 0.05), seg=8), (0.5, 0.1, 0.02), EMB)
    for k, (ox, oy, hh, bx) in enumerate(((0.0, 0.0, 0.36, 0.02), (0.04, 0.02, 0.24, 0.06), (-0.04, 0.0, 0.26, -0.05), (0.0, -0.04, 0.2, 0.0))):
        b0 = F0 + Vector((ox, oy, 0.02))
        put(tube(bm, [b0, b0 + Vector((bx * 0.4, 0.0, hh * 0.5)), b0 + Vector((bx, 0.0, hh))], [0.045, 0.04, 0.0], 6), (0.5, 0.1, 0.02), EMB)
    # Haende und Fuesse: Krallen
    for k in range(4):
        finger(bm, putf, W + Vector(((k - 1.5) * 0.028, -0.1, 0.0)), ((k - 1.5) * 0.1, -1.0, 0.45), (0, 0, 1), (0.075, 0.06, 0.075), 0.013, 0.5, fi_skin_dc, horn_dc)
    finger(bm, putf, W + Vector((-0.04, -0.06, 0.0)), (-0.6, -0.7, 0.3), (0, 0, 1), (0.06, 0.05, 0.06), 0.013, 0.5, fi_skin_dc, horn_dc)
    WL = Vector(FI_ARM[-1][2])
    for k in range(4):
        finger(bm, putf, WL + Vector(((k - 1.5) * 0.028, -0.06, -0.03)), ((k - 1.5) * 0.06, -0.3, -1.0), (0, -1, 0.2), (0.075, 0.06, 0.09), 0.013, 0.42, fi_skin_dc, horn_dc)
    finger(bm, putf, WL + Vector((0.04, -0.04, -0.02)), (0.7, -0.5, -0.5), (0, -1, 0.2), (0.06, 0.05, 0.08), 0.013, 0.42, fi_skin_dc, horn_dc)
    for sx in (-1, 1):
        B = Vector((sx * FI_LEG[3][0], FI_LEG[3][1], FI_LEG[3][2]))
        for k in range(3):
            finger(bm, putf, B + Vector(((k - 1) * 0.038, -0.1, 0.0)), ((k - 1) * 0.1, -1.0, 0.08), (0, 0, -1), (0.07, 0.06, 0.07), 0.016, 0.3, fi_skin_dc, horn_dc)
        spike(bm, put, B + Vector((0, 0.1, 0.12)), (0, 0.9, -0.2), 0.12, 0.02, (0.12, 0.09, 0.07))
    for sx in (-1, 1):
        fi_wing(bm, putf, sx)


MS["feuerimp"] = dict(name="Feuerimp", x=4.0, body=fi_body, big=fi_big, disp=fi_disp, col=fi_col, details=fi_details, rough=0.6, ems=2.5, vox=(0.0065, 0.0075, 0.009, 0.01), edge=(0.45, 0.2, 0.1), edge_k=0.5, ao=1.0, sym=True, zh=1.0, k=1.4)


# ================================================================ MAGMAKRABBE (x=8): gepanzerte Krabbe, Basaltpanzer in Platten mit Lavafugen, riesige Scheren, Stacheln, Augenstiele
MK_C, MK_R = Vector((0.0, 0.1, 0.64)), (0.84, 0.56, 0.3)
MK_LY = (-0.18, 0.08, 0.34)
MK_DY = (-0.3, -0.02, 0.28)
MK_CLAW = ((0.8, -1.65, 0.7), (0.62, -2.05, 0.6), (0.5, -2.3, 0.68)), ((1.08, -1.62, 0.95), (1.1, -2.05, 1.22), (0.9, -2.35, 1.28))


def mk_leg(sx, i):
    y, dy = MK_LY[i], MK_DY[i]
    return Vector((sx * 0.74, y, 0.58)), Vector((sx * 1.2, y - 0.04 + 0.03 * (i - 1), 1.0)), Vector((sx * 1.55, y + dy, 0.5)), Vector((sx * 1.74, y + dy * 1.6, 0.0))


def mk_body(bm):
    ell(bm, MK_C, MK_R, seg=28)
    ell(bm, (0, 0.1, 0.5), (0.74, 0.5, 0.22), seg=22)
    ell(bm, (0, 0.2, 0.92), (0.34, 0.3, 0.1), seg=14)
    ell(bm, (0, -0.38, 0.7), (0.5, 0.2, 0.2), seg=16)
    for sx in (-1, 1):
        for i in range(3):
            S0, K, A, T = mk_leg(sx, i)
            seg(bm, S0, K, [0.085, 0.065, 0.07], n=6, nv=10)
            ell(bm, K, (0.075, 0.075, 0.075), seg=8)
            seg(bm, K, A, [0.06, 0.045, 0.05], n=6, nv=9)
            ell(bm, A, (0.05, 0.05, 0.05), seg=8)
            seg(bm, A, T, [0.045, 0.0], n=5, nv=8)
        SH, EL, WR = Vector((sx * 0.58, -0.42, 0.66)), Vector((sx * 1.02, -0.72, 0.85)), Vector((sx * 0.98, -1.08, 0.82))
        seg(bm, SH, EL, [0.13, 0.1, 0.11], n=6, nv=12)
        ell(bm, EL, (0.11, 0.11, 0.11), seg=10)
        seg(bm, EL, WR, [0.11, 0.1, 0.14], n=6, nv=12)
        ell(bm, (sx * 0.95, -1.4, 0.82), (0.27, 0.4, 0.23), rot=(0, 0, sx * 0.12), seg=18)
        lo, up = MK_CLAW
        curve3(bm, (sx * lo[0][0], lo[0][1], lo[0][2]), (sx * lo[1][0], lo[1][1], lo[1][2]), (sx * lo[2][0], lo[2][1], lo[2][2]), [0.17, 0.11, 0.0], n=9, nv=10)
        curve3(bm, (sx * up[0][0], up[0][1], up[0][2]), (sx * up[1][0], up[1][1], up[1][2]), (sx * up[2][0], up[2][1], up[2][2]), [0.16, 0.11, 0.0], n=9, nv=10)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def mk_big(p, nr):
    if p.z < 0.0:
        return Vector((0.0, 0.0, -p.z))
    return 0.0


def mk_disp(p, nr, O):
    dd, pts = noise.voronoi(p * 5.5 + O[1])
    e = 1.0 - sstep(0.0, 0.08, dd[1] - dd[0])
    plate = sstep(0.05, 0.25, dd[1] - dd[0])
    d = -0.03 * e + 0.012 * plate + 0.01 * noise.fractal(p * 4.0 + O[0], 0.5, 2.0, 4)
    dd2, pts2 = noise.voronoi(p * 15.0 + O[2])
    e2 = 1.0 - sstep(0.0, 0.1, dd2[1] - dd2[0])
    d -= 0.006 * e2
    cr = 1.0 - sstep(0.0, 0.025, abs(noise.noise(p * 9.0 + O[3])))
    d -= 0.008 * cr
    rr = dd2[0] / 0.5
    bump = math.sqrt(1.0 - rr * rr) if rr < 1.0 else 0.0
    nod = 1.0 if noise.noise(pts2[0] * 3.0 + O[4]) > 0.4 else 0.0
    d += 0.008 * bump * nod
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    d += 0.002 * noise.noise(p * 45.0 + O[7])
    tone = 0.5 + 0.5 * noise.noise(pts[0] * 2.0 + O[5])
    return d, (e, e2, cr, grime, bump * nod, tone)


def mk_col(p, nr, m, ao, cav, O):
    base = lerp3((0.022, 0.022, 0.028), (0.17, 0.16, 0.155), m[5] * (0.6 + 0.4 * (0.5 + 0.5 * noise.fractal(p * 4.0 + O[6], 0.5, 2.0, 3))))
    base = lerp3(base, (0.12, 0.05, 0.03), sstep(0.62, 0.8, 0.5 + 0.5 * noise.fractal(p * 2.5 + O[5], 0.5, 2.0, 3)) * 0.5)
    base = mul3(base, 1.0 - 0.5 * m[3])
    base = lerp3(base, (0.01, 0.01, 0.011), m[1] * 0.7)
    base = lerp3(base, (0.006, 0.004, 0.004), clamp(m[2] * 1.3) * 0.85)
    base = lerp3(base, (0.2, 0.19, 0.18), m[4] * 0.3)
    base = lerp3(base, (0.05, 0.012, 0.008), m[0] * 0.9)
    base = mul3(base, 1.0 - 0.5 * clamp(-cav))
    heat = sstep(0.42, 0.72, 0.5 + 0.5 * noise.fractal(p * 1.7 + O[2], 0.5, 2.0, 3))
    g = sstep(0.5, 0.95, m[0]) * (0.25 + 0.75 * heat) * (0.7 + 0.3 * noise.noise(p * 14.0 + O[3]))
    g = max(g, sstep(0.6, 1.0, m[2]) * 0.5 * heat)
    return base, mul3(EMB, clamp(g))


def mk_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    rnd = random.Random(81)
    C, R = MK_C, MK_R

    def ztop(x, y):
        return C.z + R[2] * math.sqrt(max(0.02, 1.0 - (x / R[0]) ** 2 - ((y - C.y) / R[1]) ** 2))

    for k, (y, w, ln) in enumerate(((-0.2, 0.5, 0.22), (0.08, 0.62, 0.24), (0.34, 0.5, 0.22))):
        putf(boxb(bm, (0, y, ztop(0, y) - 0.005), (w, ln, 0.07), (1, 0, 0), (0, (y - C.y) * 0.6, 1), 0.025), rock_dc)
    for sx in (-1, 1):
        for k, y in enumerate((-0.22, 0.05, 0.3)):
            x = sx * 0.46
            putf(boxb(bm, (x, y, ztop(x, y) - 0.005), (0.26, 0.2, 0.06), (1, 0, 0.5 * sx), ((x / R[0]) * 0.9 * sx * sx, (y - C.y) * 0.4, 1), 0.02), rock_dc)
        # Randstacheln
        for k in range(6):
            ph = math.radians(30 + 28 * k)
            P = Vector((sx * R[0] * math.cos(ph) * 0.98, C.y + R[1] * math.sin(ph) * 0.98 + 0.02, C.z + 0.04))
            spike(bm, put, P, (sx * math.cos(ph) * 0.8, math.sin(ph) * 0.8, 0.55), 0.17 + 0.1 * math.sin(ph), 0.045, (0.06, 0.05, 0.05))
        # Knie- und Scherenstacheln
        for i in range(3):
            S0, K, A, T = mk_leg(sx, i)
            spike(bm, put, K + Vector((0, 0, 0.05)), (sx * 0.25, 0.0, 1.0), 0.2, 0.045, (0.06, 0.05, 0.05))
            spike(bm, put, A, (sx * 0.5, 0.0, 0.8), 0.09, 0.03, (0.06, 0.05, 0.05))
        for k in range(4):
            spike(bm, put, (sx * (0.95 + 0.02 * k), -1.15 - 0.17 * k, 1.03 + 0.01 * k), (sx * 0.2, -0.3, 1.0), 0.15, 0.045, (0.06, 0.05, 0.05))
        spike(bm, put, (sx * 1.02, -0.72, 0.96), (sx * 0.4, 0.0, 1.0), 0.17, 0.05, (0.06, 0.05, 0.05))
        # Augenstiele
        B = Vector((sx * 0.2, -0.4, 0.8))
        putf(tube(bm, [B, B + Vector((sx * 0.04, -0.1, 0.2)), B + Vector((sx * 0.06, -0.15, 0.32))], [0.045, 0.036, 0.034], 7), rock_dc)
        Ey = B + Vector((sx * 0.065, -0.17, 0.35))
        put(ell(bm, Ey, (0.075, 0.07, 0.07), seg=10), (0.004, 0.003, 0.003))
        put(ell(bm, Ey + Vector((0, -0.03, 0.0)), (0.05, 0.04, 0.05), seg=8), EMB2, EMB2)
        putf(torus(bm, Ey + Vector((0, 0.0, -0.05)), 0.07, 0.016, rot=(0.0, 0.0, 0.0), nu=12, nv=4), rock_dc)
        # Mundwerkzeuge
        for k in range(3):
            spike(bm, put, (sx * (0.06 + 0.07 * k), -0.62, 0.5 - 0.02 * k), (sx * 0.25, -0.6, -0.8), 0.14 - 0.02 * k, 0.025, (0.2, 0.17, 0.12))
        # Scherenzaehne
        lo, up = MK_CLAW
        for k in range(5):
            t = 0.28 + 0.14 * k
            q = bez([(sx * a, b, c) for a, b, c in lo], t)
            spike(bm, put, q + Vector((0, 0, 0.1 * (1.0 - t))), (-sx * 0.2, 0.0, 1.0), 0.1 - 0.01 * k, 0.026, TOOTH)
            q = bez([(sx * a, b, c) for a, b, c in up], t)
            spike(bm, put, q - Vector((0, 0, 0.09 * (1.0 - t))), (sx * 0.25, 0.0, -1.0), 0.1 - 0.01 * k, 0.026, TOOTH)
    spike(bm, put, (0, -0.55, 0.86), (0, -0.7, 0.6), 0.14, 0.04, (0.06, 0.05, 0.05))
    spike(bm, put, (0, 0.6, 0.78), (0, 0.8, 0.4), 0.18, 0.05, (0.06, 0.05, 0.05))


MS["magmakrabbe"] = dict(name="Magmakrabbe", x=8.0, body=mk_body, big=mk_big, disp=mk_disp, col=mk_col, details=mk_details, rough=0.6, ems=2.5, vox=(0.0075, 0.0085, 0.01, 0.011), edge=(0.24, 0.17, 0.12), edge_k=0.6, ao=1.0, sym=True, zh=1.0, k=1.3)


# ================================================================ ASCHEGEIST (x=12): Gestalt aus Asche und Rauch, Glutrisse, zerfaserte Raender, Krallenhaende, tief eingesunkenes Gesicht
AG_PATH = [(0.0, 0.32, 0.0), (0.0, 0.26, 0.5), (0.0, 0.08, 1.05), (0.0, -0.04, 1.5)]
AG_FP = Vector((0.0, -0.58, 2.1))
AG_ARM = {s: ((s * 0.4, -0.02, 1.8), (s * 0.62, -0.22, 1.3), (s * 0.64, -0.52, 0.78)) for s in (-1, 1)}


def ag_dc(co):
    return lerp3((0.1, 0.095, 0.09), (0.42, 0.4, 0.37), _fr(co, 7.0, (3, 8, 1)))


def ag_body(bm):
    tube(bm, AG_PATH, [0.03, 0.17, 0.27, 0.33], 14)
    ell(bm, (0, -0.05, 1.65), (0.34, 0.24, 0.3), seg=20)
    ell(bm, (0, 0.17, 1.78), (0.25, 0.2, 0.2), seg=14)
    tube(bm, [(0, -0.1, 1.88), (0, -0.28, 2.05), (0, -0.4, 2.14)], [0.13, 0.11, 0.1], 10)
    ell(bm, (0, -0.42, 2.17), (0.2, 0.22, 0.25), seg=18)
    ell(bm, (0, -0.54, 2.0), (0.12, 0.1, 0.14), seg=12)
    for sx in (-1, 1):
        S0, E0, W0 = AG_ARM[sx]
        ell(bm, (sx * 0.38, -0.02, 1.82), (0.16, 0.14, 0.14), seg=10)
        seg(bm, S0, E0, [0.09, 0.07, 0.075], n=6, nv=9)
        ell(bm, E0, (0.075, 0.075, 0.075), seg=8)
        seg(bm, E0, W0, [0.07, 0.05, 0.06], n=6, nv=9)
        ell(bm, Vector(W0) + Vector((0, -0.04, -0.03)), (0.07, 0.09, 0.05), seg=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def ag_big(p, nr):
    if p.z < 0.0:
        return Vector((0.0, 0.0, -p.z))
    d = 0.0
    r = (p - AG_FP).length
    if r < 0.18:
        d -= 0.1 * (1.0 - r / 0.18) ** 2
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.08, -0.6, 2.19))).length
        if r < 0.07:
            d -= 0.06 * (1.0 - r / 0.07) ** 2
    return d


def ag_disp(p, nr, O):
    low = clamp((1.5 - p.z) / 1.2)
    d = (0.03 + 0.04 * low) * noise.fractal(p * 3.0 + O[0], 0.5, 2.0, 4)
    dd, pts = noise.voronoi(p * 11.0 + O[1])
    cell = 1.0 - sstep(0.0, 0.1, dd[1] - dd[0])
    d -= 0.01 * cell
    cr = 1.0 - sstep(0.0, 0.03, abs(noise.noise(p * 6.0 + O[3])))
    d -= 0.02 * cr
    soot = sstep(0.5, 0.72, noise.fractal(p * 2.5 + O[4], 0.5, 2.0, 3))
    d += 0.006 * soot * (0.5 + 0.5 * noise.noise(p * 25.0 + O[6]))
    heat = sstep(0.45, 0.75, 0.5 + 0.5 * noise.fractal(p * 1.8 + O[2], 0.5, 2.0, 3))
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    d += 0.002 * noise.noise(p * 50.0 + O[7])
    return d, (cr, cell, soot, grime, cr * heat, low)


def ag_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 4.0 + O[5], 0.5, 2.0, 4)
    base = lerp3((0.07, 0.068, 0.065), (0.34, 0.32, 0.3), t)
    base = lerp3(base, (0.2, 0.07, 0.04), m[5] * 0.5)
    base = mul3(base, 1.0 - 0.5 * m[3])
    base = lerp3(base, (0.012, 0.011, 0.011), m[2] * 0.85)
    base = lerp3(base, (0.025, 0.022, 0.022), m[1] * 0.6)
    base = lerp3(base, (0.01, 0.004, 0.003), clamp(m[0] * 1.3) * 0.9)
    base = mul3(base, 1.0 - 0.5 * clamp(-cav))
    return base, mul3(EMB, clamp(m[4] * 0.95))


def ag_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    rnd = random.Random(91)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.08, -0.625, 2.19), (0.045, 0.02, 0.02), rot=(0, 0, sx * 0.4), seg=8), (0.5, 0.1, 0.02), mul3(EMB, 0.95))
        spike(bm, put, (sx * 0.12, -0.4, 2.36), (sx * 0.3, 0.1, 1.0), 0.2, 0.04, (0.2, 0.19, 0.17))
        # Rauchbaender vom Kopf und den Schultern
        for P in (((sx * 0.14, -0.3, 2.32), (sx * 0.24, 0.05, 2.7), (sx * 0.1, 0.4, 3.05)), ((sx * 0.42, -0.1, 1.98), (sx * 0.6, 0.15, 2.45), (sx * 0.62, 0.5, 2.85))):
            put(ribbon(bm, [bez(P, k / 8.0) for k in range(9)], 0.16, 0.012), (0.1, 0.095, 0.09))
        # zerfaserte Fetzen an den Armen
        S0, E0, W0 = AG_ARM[sx]
        for j, dx in enumerate((-0.04, 0.05)):
            Q = ((E0[0] + dx, E0[1], E0[2] - 0.05), (E0[0] + dx * 2, E0[1] + 0.05, E0[2] - 0.45), (E0[0] + dx, E0[1] + 0.1, E0[2] - 0.75 - 0.1 * j))
            put(ribbon(bm, [bez(Q, k / 7.0) for k in range(8)], 0.12, 0.012), (0.14, 0.13, 0.12))
        # Klauenhand
        W = Vector(W0) + Vector((0, -0.04, -0.03))
        for k in range(4):
            finger(bm, putf, W + Vector(((k - 1.5) * 0.03, -0.04, -0.02)), ((k - 1.5) * 0.08, -0.35, -1.0), (0, -1, 0.15), (0.1, 0.09, 0.1), 0.017, 0.4, ag_dc, horn_dc)
        finger(bm, putf, W + Vector((sx * -0.05, -0.04, 0.0)), (-sx * 0.5, -0.6, -0.5), (0, -1, 0.15), (0.08, 0.07, 0.08), 0.017, 0.4, ag_dc, horn_dc)
    # zackiger Glutmund
    pts = [(-0.1, 2.06), (-0.06, 1.99), (-0.02, 2.05), (0.02, 1.98), (0.06, 2.05), (0.1, 1.99)]
    for k, (x, z) in enumerate(pts):
        put(ell(bm, (x, -0.655, z), (0.022, 0.012, 0.014), rot=(0, 0, 0.9 if k % 2 else -0.9), seg=6), (0.5, 0.1, 0.02), mul3(EMB, 0.8))
    for k in range(6):
        x = (k - 2.5) * 0.034
        spike(bm, put, (x, -0.655, 2.085), (0, -0.2, -1.0), 0.05, 0.009, (0.3, 0.28, 0.25), nv=4)
        spike(bm, put, (x, -0.655, 1.945), (0, -0.2, 1.0), 0.04, 0.009, (0.3, 0.28, 0.25), nv=4)
    # Rueckenstacheln und Schulterstacheln aus Asche
    for k in range(6):
        q = bez([(0, 0.4, 1.0), (0, 0.4, 1.5), (0, 0.3, 1.95)], k / 5.0)
        spike(bm, put, q, (0, 0.7, 0.5), 0.12 + 0.03 * k % 2, 0.03, (0.18, 0.17, 0.15))
    # umherfliegende Splitter (Tetraeder) und Funken
    for k in range(16):
        a = rnd.random() * 6.283
        r = 0.45 + 0.4 * rnd.random()
        c = Vector((r * math.cos(a), r * math.sin(a) * 0.8, 0.5 + 1.8 * rnd.random()))
        d = Vector((rnd.random() - 0.5, rnd.random() - 0.5, rnd.random() - 0.5))
        if d.length < 0.05:
            d = Vector((0, 0, 1))
        d = d.normalized()
        ln = 0.07 + 0.08 * rnd.random()
        glow = mul3(EMB, 0.9) if k % 5 == 0 else (0.0, 0.0, 0.0)
        put(tube(bm, [c, c + d * ln], [0.035, 0.0], 3), (0.14, 0.13, 0.12) if k % 5 else (0.5, 0.1, 0.02), glow)


MS["aschegeist"] = dict(name="Aschegeist", x=12.0, body=ag_body, big=ag_big, disp=ag_disp, col=ag_col, details=ag_details, rough=0.85, ems=2.5, vox=(0.0075, 0.0085, 0.01, 0.011), edge=(0.42, 0.4, 0.38), edge_k=0.4, ao=1.0, sym=True, zh=1.0, k=1.6)


# Ablauf: je Monster ein eigener Lauf (Export siehe unten, Dateien < 1 MiB: JPEG-Qualitaet 82, bei Lavawurm/Magmakrabbe 65)
# for k in ("lavawurm", "feuerimp", "magmakrabbe", "aschegeist"):
#     result = run(k, 0, 6)
