import bpy
import bmesh
import math
import random
import time
from mathutils import Vector, Matrix, Euler, noise
from mathutils.bvhtree import BVHTree

# 23_detail_e2b - Pump & Smash: Ebene 2 (Versunkene Gruft), Reihe y=-16: Irrlicht (x=16), Ghul (x=20), Lich (x=25), Knochendrache (x=32).
# Pipeline wie 22_detail_e2a.py. Bibliotheksteil (Helfer + Phasen) -> Monsterdefinitionen -> Ablauf.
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
    if KEY == "irrlicht":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\irrlicht.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=72)
    elif KEY == "ghul":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\ghul.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    elif KEY == "lich":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\lich.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    elif KEY == "knochendrache":
        bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\knochendrache.glb", export_format="GLB", use_selection=True, export_apply=True, export_image_format="JPEG", export_image_quality=82)
    low.location = LOC
    low.data.transform(Matrix.Translation((0.0, 0.0, -zmin)))
    low.data.update()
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



# ================================================================ gemeinsam (e2b): Geister-/Gruftfarben, Finger, Flammen, Primitiv-Abstand
EYEC, EYEG = (0.3, 1.0, 0.8), (0.2, 0.95, 0.75)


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


def wisp(bm, put, p, s, col, glow):
    p = Vector(p)
    put(ell(bm, p, (s, s, s * 1.1), seg=8), col, glow)
    crystal(bm, put, p + Vector((0, 0, s * 0.6)), (0.15, 0.1, 1.0), s * 4.5, s * 0.8, col, glow, nv=6)


def prim_sets(caps, ells):
    sv = [(Vector(a), Vector(b) - Vector(a), max((Vector(b) - Vector(a)).length_squared, 1e-9), list(rs)) for a, b, rs in caps]
    ev = [(Vector(c), r, (r[0] * r[1] * r[2]) ** (1.0 / 3.0)) for c, r in ells]
    return sv, ev


def prim_excess(sv, ev, p):
    best = 1e9
    for c, r, rg in ev:
        f = math.sqrt(((p.x - c.x) / r[0]) ** 2 + ((p.y - c.y) / r[1]) ** 2 + ((p.z - c.z) / r[2]) ** 2)
        e = (f - 1.0) * rg
        if e < best:
            best = e
    for a, ab, l2, rs in sv:
        t = clamp((p - a).dot(ab) / l2)
        e = (p - (a + ab * t)).length - prof(rs, t)
        if e < best:
            best = e
    return best



# ================================================================ IRRLICHT (x=16): schwebender Geist, dunkler Kern, Schleier, Schaedelgesicht, Krallenhaende
IR_DARK = (0.003, 0.004, 0.004)
IR_ORB, IR_ORBG = (0.15, 0.7, 0.4), (0.08, 0.55, 0.3)
IR_WZ = [0.12 + 0.13 * i for i in range(14)]
IR_WR = [0.0, 0.035, 0.07, 0.11, 0.16, 0.21, 0.26, 0.30, 0.33, 0.35, 0.35, 0.32, 0.26, 0.17]


def ir_y(z):
    return 0.28 * clamp((1.0 - z) / 1.0) ** 1.5 - 0.1 * sstep(1.2, 1.9, z)


def ir_body(bm):
    tube(bm, [(0, ir_y(z), z) for z in IR_WZ], IR_WR, 18)
    ell(bm, (0, -0.12, 2.0), (0.27, 0.3, 0.31), seg=22)
    curve3(bm, (0, -0.05, 2.2), (0, 0.08, 2.5), (0, 0.35, 2.55), [0.17, 0.09, 0.0], n=8, nv=10)
    for sx in (-1, 1):
        ell(bm, (sx * 0.3, -0.05, 1.62), (0.16, 0.14, 0.14), seg=12)
        curve3(bm, (sx * 0.32, -0.08, 1.6), (sx * 0.62, -0.5, 1.35), (sx * 0.38, -0.95, 1.6), [0.1, 0.085, 0.05], n=9, nv=10)
        ell(bm, (sx * 0.38, -0.95, 1.6), (0.045, 0.05, 0.045), seg=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def ir_big(p, nr):
    r = (p - Vector((0.0, -0.45, 1.98))).length
    if r < 0.24:
        return -0.16 * (1.0 - r / 0.24) ** 1.5
    return 0.0


def ir_disp(p, nr, O):
    fo = noise.fractal(Vector((p.x * 7.0, p.y * 7.0, p.z * 0.9)) + O[0], 0.5, 2.0, 4)
    d = 0.022 * fo + 0.0035 * noise.noise(p * 48.0 + O[7])
    dd, pts = noise.voronoi(Vector((p.x * 5.0, p.y * 5.0, p.z * 2.2)) + O[1])
    edge = 1.0 - sstep(0.0, 0.05, dd[1] - dd[0])
    d -= 0.006 * edge
    zlow = 1.0 - sstep(0.2, 1.4, p.z)
    mold = clamp(sstep(0.45, 0.7, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3)) * (0.4 + 0.6 * zlow))
    d += 0.006 * mold * (0.5 + 0.5 * noise.noise(p * 26.0 + O[6]))
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    gm = sstep(0.55, 0.85, 0.5 + 0.5 * noise.fractal(p * 2.0 + O[2], 0.5, 2.0, 3))
    return d, (clamp(0.5 + fo * 2.2), edge, mold, grime, gm, 0.0)


def ir_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 3.5 + O[6], 0.5, 2.0, 4)
    base = lerp3((0.006, 0.014, 0.018), (0.05, 0.08, 0.08), t)
    base = lerp3(base, (0.14, 0.21, 0.19), sstep(0.6, 0.95, m[0]) * 0.6)
    base = mul3(base, 1.0 - 0.5 * m[3])
    base = lerp3(base, (0.03, 0.08, 0.05), clamp(m[2] * 1.3) * 0.9)
    base = lerp3(base, (0.004, 0.008, 0.008), m[1] * 0.85)
    low = 1.0 - sstep(0.05, 0.9, p.z)
    base = lerp3(base, (0.06, 0.16, 0.14), low * 0.5)
    base = mul3(base, 1.0 - 0.45 * clamp(-cav))
    g = clamp(m[1] * (0.3 + 1.2 * m[4]))
    glow = mul3((0.06, 0.55, 0.42), g)
    glow = (glow[0] + 0.02 * low, glow[1] + 0.16 * low, glow[2] + 0.13 * low)
    return base, glow


def ir_cloth_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 5.0 + Vector((4.0, 1.0, 7.0)), 0.5, 2.0, 3)
    c = lerp3((0.012, 0.025, 0.03), (0.07, 0.12, 0.11), t)
    low = 1.0 - sstep(0.1, 1.2, co.z)
    return lerp3(c, (0.08, 0.2, 0.18), low * 0.4)


def ir_cloth_gl(co):
    low = 1.0 - sstep(0.1, 1.4, co.z)
    return (0.004 + 0.015 * low, 0.025 + 0.11 * low, 0.02 + 0.09 * low)


def ir_bone_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 6.0 + Vector((2.0, 7.0, 3.0)), 0.5, 2.0, 3)
    c = lerp3((0.1, 0.12, 0.1), (0.36, 0.4, 0.33), t)
    mo = sstep(0.45, 0.7, noise.fractal(co * 4.0 + Vector((4.0, 4.0, 1.0)), 0.5, 2.0, 3))
    return lerp3(c, (0.04, 0.09, 0.06), mo * 0.6)


def ir_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    putg = make_putg(bm, colored)
    rnd = random.Random(31)
    BONE = ir_bone_dc
    # Schaedelgesicht im Kapuzenschatten
    putf(ell(bm, (0, -0.29, 2.02), (0.15, 0.14, 0.17), seg=16), BONE)
    putf(ell(bm, (0, -0.37, 1.85), (0.09, 0.1, 0.05), rot=(-0.2, 0, 0), seg=10), BONE)
    for sx in (-1, 1):
        putf(ell(bm, (sx * 0.095, -0.36, 1.97), (0.04, 0.04, 0.035), seg=8), BONE)
        put(ell(bm, (sx * 0.06, -0.4, 2.04), (0.045, 0.04, 0.05), seg=8), IR_DARK)
        put(ell(bm, (sx * 0.06, -0.425, 2.04), (0.028, 0.02, 0.03), seg=8), EYEC, EYEG)
    put(ell(bm, (0, -0.42, 1.95), (0.016, 0.014, 0.03), seg=6), IR_DARK)
    put(ell(bm, (0, -0.4, 1.84), (0.06, 0.04, 0.035), seg=8), IR_DARK)
    for k in range(6):
        x = (k - 2.5) * 0.024
        put(tube(bm, [Vector((x, -0.405 - x * x * 2.0, 1.875)), Vector((x, -0.407 - x * x * 2.0, 1.845)), Vector((x, -0.409 - x * x * 2.0, 1.82))], [0.01, 0.008, 0.0], 5), (0.34, 0.3, 0.2))
        put(tube(bm, [Vector((x, -0.43 - x * x * 2.0, 1.815)), Vector((x, -0.432 - x * x * 2.0, 1.84)), Vector((x, -0.434 - x * x * 2.0, 1.86))], [0.009, 0.007, 0.0], 5), (0.3, 0.27, 0.18))
    # Seelenflamme in der Brust, von Rippen umgeben
    put(ell(bm, (0, -0.34, 1.3), (0.2, 0.1, 0.27), seg=10), IR_DARK)
    put(ell(bm, (0, -0.42, 1.3), (0.13, 0.13, 0.13), seg=14), IR_ORB, IR_ORBG)
    crystal(bm, put, (0, -0.42, 1.38), (0.0, 0.1, 1.0), 0.32, 0.085, IR_ORB, IR_ORBG, nv=7)
    for sx in (-1, 1):
        for k in range(5):
            z = 1.1 + 0.1 * k
            putf(curve3(bm, (sx * 0.3, -0.12, z + 0.05), (sx * 0.34, -0.52, z - 0.02), (sx * 0.03, -0.52, z - 0.07), [0.024, 0.021, 0.016], n=9, nv=6), BONE)
    putf(tube(bm, [(0, -0.53, 1.04), (0, -0.54, 1.3), (0, -0.53, 1.55)], [0.02, 0.022, 0.02], 6), BONE)
    # Krallenhaende
    for sx in (-1, 1):
        W = Vector((sx * 0.38, -0.95, 1.6))
        putf(ell(bm, W + Vector((0, -0.06, 0.0)), (0.045, 0.065, 0.025), seg=8), BONE)
        for k in range(4):
            finger(bm, putf, W + Vector(((k - 1.5) * 0.03, -0.1, 0.0)), ((k - 1.5) * 0.12, -1.0, 0.08), (0, 0, 1), (0.12, 0.1, 0.085, 0.15), 0.019, 0.45, BONE, BONE)
        finger(bm, putf, W + Vector((-sx * 0.04, -0.06, 0.0)), (-sx * 0.8, -0.7, 0.2), (0, 0, 1), (0.08, 0.07, 0.13), 0.019, 0.45, BONE, BONE)
    # Schleier: ausgefranste Streifen
    for k in range(16):
        a = k * 2.0 * math.pi / 16.0 + rnd.uniform(-0.1, 0.1)
        z0 = rnd.uniform(0.7, 1.45)
        ri = IR_WR[min(13, max(1, int((z0 - 0.12) / 0.13)))] * 0.9
        o = Vector((math.cos(a), math.sin(a), 0.0))
        p0 = Vector((o.x * ri, ir_y(z0) + o.y * ri, z0))
        ln = rnd.uniform(0.5, 0.95)
        p1 = p0 + o * 0.12 + Vector((0, 0.1 * rnd.uniform(0.5, 1.5), -ln * 0.4))
        p2 = p0 + o * rnd.uniform(0.15, 0.3) + Vector((0, 0.25 * rnd.uniform(0.5, 1.5), -ln))
        p2.z = max(p2.z, 0.03)
        pe, ph = Vector((-o.y, o.x, 0.0)), rnd.uniform(0.0, 6.28)
        putg(ribbon(bm, [bez([p0, p1, p2], t / 8.0) + pe * 0.05 * (t / 8.0) * math.sin(t * 0.9 + ph) for t in range(9)], rnd.uniform(0.12, 0.2), 0.01), ir_cloth_dc, ir_cloth_gl)
    for sx in (-1, 1):
        putg(ribbon(bm, [bez([(sx * 0.2, 0.15, 1.8), (sx * 0.34, 0.5, 1.5), (sx * 0.28, 0.95, 0.95)], t / 8.0) for t in range(9)], 0.15, 0.01), ir_cloth_dc, ir_cloth_gl)
        putg(ribbon(bm, [bez([(sx * 0.55, -0.45, 1.36), (sx * 0.62, -0.42, 1.0), (sx * 0.56, -0.35, 0.6)], t / 8.0) for t in range(9)], 0.1, 0.01), ir_cloth_dc, ir_cloth_gl)
        putg(ribbon(bm, [bez([(sx * 0.4, -0.9, 1.52), (sx * 0.42, -0.85, 1.22), (sx * 0.36, -0.7, 0.95)], t / 8.0) for t in range(9)], 0.07, 0.01), ir_cloth_dc, ir_cloth_gl)
    # Irrlichter
    for p_, s_ in (((0.85, -0.55, 0.7), 0.055), ((-0.9, -0.25, 1.15), 0.05), ((0.75, 0.4, 1.7), 0.045), ((-0.65, 0.5, 0.5), 0.05), ((0.5, -1.0, 2.05), 0.04), ((-0.55, -0.9, 0.35), 0.045), ((0.2, 0.7, 2.2), 0.04)):
        wisp(bm, put, p_, s_ * 1.2, IR_ORB, (0.05, 0.4, 0.26))


MS["irrlicht"] = dict(name="Irrlicht", x=16.0, body=ir_body, big=ir_big, disp=ir_disp, col=ir_col, details=ir_details, rough=0.5, ems=2.5, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.14, 0.22, 0.2), edge_k=0.5, ao=0.8, sym=True, zh=1.0, k=1.45)



# ================================================================ GHUL (x=20): ausgemergelter, gebueckter Leichenfresser, Knoechelgaenger mit langen Krallen
GH_CLAW, GH_TEETH, GH_DARK, GH_ROPE, GH_CLOTH = (0.2, 0.17, 0.11), (0.34, 0.3, 0.2), (0.003, 0.004, 0.004), (0.07, 0.055, 0.035), (0.045, 0.05, 0.04)
GH_CC = (0.0, -0.02, 1.5)


def gh_skin_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 5.0 + Vector((3.0, 1.0, 6.0)), 0.5, 2.0, 3)
    c = lerp3((0.07, 0.08, 0.07), (0.25, 0.28, 0.24), t)
    return lerp3(c, (0.04, 0.08, 0.06), sstep(0.5, 0.7, noise.fractal(co * 3.0 + Vector((2.0, 5.0, 1.0)), 0.5, 2.0, 3)) * 0.6)


def gh_claw_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 9.0 + Vector((1.0, 3.0, 8.0)), 0.5, 2.0, 2)
    return lerp3((0.07, 0.06, 0.04), (0.28, 0.24, 0.16), t)


def gh_body(bm):
    ell(bm, (0, 0.3, 0.98), (0.21, 0.18, 0.15), seg=16)
    tube(bm, [(0, 0.28, 1.05), (0, 0.22, 1.2), (0, 0.1, 1.35)], [0.12, 0.105, 0.14], 12)
    ell(bm, (0, -0.02, 1.5), (0.34, 0.28, 0.3), rot=(0.2, 0, 0), seg=22)
    ell(bm, (0, 0.14, 1.72), (0.2, 0.19, 0.18), seg=16)
    tube(bm, [(0, -0.2, 1.66), (0, -0.5, 1.69), (0, -0.76, 1.6)], [0.085, 0.075, 0.07], 10)
    ell(bm, (0, -0.88, 1.62), (0.13, 0.17, 0.14), seg=18)
    ell(bm, (0, -1.02, 1.55), (0.085, 0.12, 0.075), seg=14)
    ell(bm, (0, -0.95, 1.72), (0.14, 0.07, 0.04), seg=10)
    ell(bm, (0, -1.0, 1.42), (0.075, 0.13, 0.04), rot=(-0.15, 0, 0), seg=12)
    for sx in (-1, 1):
        curve3(bm, (sx * 0.11, -0.8, 1.66), (sx * 0.26, -0.76, 1.8), (sx * 0.34, -0.68, 1.95), [0.032, 0.026, 0.0], n=7, nv=6)
        ell(bm, (sx * 0.32, 0.06, 1.72), (0.12, 0.09, 0.1), seg=10)
        sh, el, wr = (sx * 0.37, -0.04, 1.62), (sx * 0.5, -0.1, 1.05), (sx * 0.5, -0.58, 0.42)
        ell(bm, sh, (0.075, 0.075, 0.075), seg=10)
        seg(bm, sh, el, [0.085, 0.056, 0.066], n=6, nv=10)
        ell(bm, el, (0.07, 0.07, 0.07), seg=8)
        seg(bm, el, wr, [0.066, 0.042, 0.05], n=7, nv=10)
        ell(bm, wr, (0.05, 0.05, 0.05), seg=8)
        seg(bm, wr, (sx * 0.5, -0.68, 0.3), [0.04, 0.04], n=3, nv=8)
        ell(bm, (sx * 0.5, -0.68, 0.3), (0.06, 0.09, 0.04), seg=10)
        hip, kn, an = (sx * 0.22, 0.32, 0.95), (sx * 0.3, -0.02, 0.6), (sx * 0.27, 0.3, 0.24)
        ell(bm, hip, (0.12, 0.12, 0.12), seg=10)
        seg(bm, hip, kn, [0.115, 0.08, 0.085], n=6, nv=10)
        ell(bm, kn, (0.085, 0.085, 0.085), seg=8)
        seg(bm, kn, an, [0.075, 0.045, 0.05], n=6, nv=9)
        ell(bm, an, (0.055, 0.055, 0.055), seg=8)
        seg(bm, an, (sx * 0.27, 0.12, 0.08), [0.045, 0.04], n=4, nv=8)
        ell(bm, (sx * 0.27, 0.1, 0.06), (0.065, 0.16, 0.045), seg=10)
        ell(bm, (sx * 0.27, 0.36, 0.12), (0.04, 0.05, 0.06), seg=8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def gh_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.065, -1.0, 1.66))).length
        if r < 0.055:
            d -= 0.05 * (1.0 - r / 0.055) ** 2
        r = (p - Vector((sx * 0.025, -1.13, 1.57))).length
        if r < 0.025:
            d -= 0.025 * (1.0 - r / 0.025) ** 2
    r = (p - Vector((0.0, -0.08, 1.12))).length
    if r < 0.2:
        d -= 0.05 * (1.0 - r / 0.2) ** 2
    return d


def gh_disp(p, nr, O):
    d = 0.010 * noise.fractal(p * 5.0 + O[0], 0.5, 2.0, 4)
    cr = 1.0 - sstep(0.0, 0.03, abs(noise.noise(Vector((p.x * 9.0, p.y * 9.0, p.z * 22.0)) + O[3])))
    dd, pts = noise.voronoi(p * 22.0 + O[1])
    cell = 1.0 - sstep(0.0, 0.09, dd[1] - dd[0])
    d -= 0.006 * cr + 0.004 * cell
    dd2, pts2 = noise.voronoi(p * 38.0 + O[2])
    rr = dd2[0] / 0.55
    bump = math.sqrt(1.0 - rr * rr) if rr < 1.0 else 0.0
    wm = 1.0 if noise.noise(pts2[0] * 3.0 + O[4]) > 0.35 else 0.0
    d += 0.005 * bump * wm
    scar = 1.0 - sstep(0.0, 0.012, abs(noise.noise(Vector((p.x * 3.0, p.y * 14.0, p.z * 3.0)) + O[5])))
    d -= 0.007 * scar
    zlow = 1.0 - sstep(0.1, 1.0, p.z)
    mold = clamp(sstep(0.42, 0.68, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3)) * (0.3 + 0.7 * zlow))
    d += 0.006 * mold * (0.5 + 0.5 * noise.noise(p * 30.0 + O[6]))
    bruise = sstep(0.5, 0.72, noise.fractal(p * 2.2 + O[6], 0.5, 2.0, 3))
    grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
    d += 0.002 * noise.noise(p * 55.0 + O[7])
    return d, (cr, max(cell, scar), mold, grime, bruise, bump * wm)


def gh_col(p, nr, m, ao, cav, O):
    t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 4)
    base = lerp3((0.06, 0.07, 0.065), (0.24, 0.27, 0.23), t)
    base = lerp3(base, (0.07, 0.13, 0.13), m[4] * 0.6)
    base = mul3(base, 1.0 - 0.5 * m[3])
    base = lerp3(base, (0.015, 0.02, 0.018), m[0] * 0.8)
    base = lerp3(base, (0.03, 0.04, 0.035), m[1] * 0.55)
    base = lerp3(base, (0.04, 0.085, 0.055), clamp(m[2] * 1.3) * 0.9)
    base = lerp3(base, (0.3, 0.31, 0.25), m[5] * 0.4)
    base = mul3(base, 1.0 - 0.5 * clamp(-cav))
    return base, (0.0, 0.0, 0.0)


def gh_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    rnd = random.Random(21)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.065, -0.995, 1.665), (0.024, 0.02, 0.024), seg=8), EYEC, EYEG)
    put(ell(bm, (0, -1.04, 1.5), (0.06, 0.09, 0.03), seg=10), GH_DARK)
    # Fangzaehne oben und unten
    for sx in (-1, 1):
        for k in range(6):
            y = -1.12 + 0.036 * k
            x = sx * 0.07 * math.sqrt(max(0.0, 1.0 - ((y + 1.02) / 0.12) ** 2))
            ln = 0.11 if k == 0 else 0.05 + 0.03 * rnd.random()
            put(tube(bm, [Vector((x, y, 1.485)), Vector((x, y - 0.002, 1.485 - ln * 0.5)), Vector((x, y - 0.004, 1.485 - ln))], [0.013, 0.01, 0.0], 5), GH_TEETH)
            ln2 = 0.1 if k == 1 else 0.04 + 0.03 * rnd.random()
            x2 = sx * 0.06 * math.sqrt(max(0.0, 1.0 - ((y + 0.96) / 0.12) ** 2))
            put(tube(bm, [Vector((x2, y + 0.04, 1.445)), Vector((x2, y + 0.04, 1.445 + ln2 * 0.5)), Vector((x2, y + 0.038, 1.445 + ln2))], [0.012, 0.009, 0.0], 5), GH_TEETH)
    # Rippen unter der gespannten Haut, Wirbelknoten am Ruecken
    for sx in (-1, 1):
        for k in range(6):
            h = -0.45 + 0.17 * k
            P0 = surf(GH_CC, (0.3, 0.25, 0.28), (sx * 0.5, 0.8, h)) + Vector((0, 0.005, 0))
            P1 = surf(GH_CC, (0.3, 0.25, 0.28), (sx * 1.0, 0.05, h)) * 1.0
            P1 = Vector(GH_CC) + (P1 - Vector(GH_CC)) * 1.25
            P2 = surf(GH_CC, (0.3, 0.25, 0.28), (sx * 0.45, -0.9, h)) + Vector((0, -0.005, 0))
            putf(curve3(bm, P0, P1, P2, [0.02, 0.023, 0.019], n=9, nv=6), gh_skin_dc)
    for q in ((0, 0.45, 1.02), (0, 0.41, 1.15), (0, 0.36, 1.28), (0, 0.3, 1.41), (0, 0.27, 1.54), (0, 0.3, 1.67), (0, 0.29, 1.8)):
        putf(ell(bm, (q[0], q[1] + 0.012, q[2]), (0.03, 0.03, 0.03), seg=8), gh_skin_dc)
    # Haende: lange Krallen, am Boden schleifend
    for sx in (-1, 1):
        for k in range(4):
            finger(bm, putf, (sx * 0.5 + (k - 1.5) * 0.035, -0.74, 0.28), ((k - 1.5) * 0.07, -1.0, -0.28), (0, 0, -1), (0.1, 0.09, 0.07, 0.17), 0.02, 0.3, gh_skin_dc, gh_claw_dc)
        finger(bm, putf, (sx * 0.5 - sx * 0.05, -0.7, 0.3), (-sx * 0.6, -0.8, -0.25), (0, 0, -1), (0.07, 0.06, 0.12), 0.018, 0.35, gh_skin_dc, gh_claw_dc)
        for k in range(3):
            finger(bm, putf, (sx * 0.27 + (k - 1) * 0.045, -0.05, 0.045), (0, -1.0, -0.08), (0, 0, -1), (0.07, 0.05, 0.13), 0.02, 0.22, gh_skin_dc, gh_claw_dc)
        putf(tube(bm, [(sx * 0.27, 0.3, 0.12), (sx * 0.27, 0.4, 0.2), (sx * 0.27, 0.44, 0.28)], [0.02, 0.016, 0.0], 5), gh_claw_dc)
    # Lumpen, Gurtseil, Schulterrest, Fessel
    putf(torus(bm, (0, 0.27, 1.05), 0.2, 0.022, nu=20, nv=6, sc=(1.0, 0.85, 1.0)), lambda co: lerp3(GH_ROPE, (0.14, 0.11, 0.07), 0.5 + 0.5 * noise.noise(co * 30.0)))
    for pts, wd in (([(0, -0.0, 1.02), (0.0, -0.1, 0.75), (0.04, -0.06, 0.5)], 0.2), ([(0.2, 0.2, 1.0), (0.28, 0.12, 0.72), (0.27, 0.2, 0.5)], 0.12), ([(-0.2, 0.2, 1.0), (-0.3, 0.18, 0.7), (-0.26, 0.26, 0.42)], 0.12), ([(0, 0.5, 1.0), (0.0, 0.58, 0.7), (0.04, 0.6, 0.42)], 0.2)):
        ribf(bm, putf, pts, wd, linen_dc)
    putf(dome2(bm, (0.4, 0.0, 1.74), (0.18, 0.16, 0.1), -0.3, (0, 0.3, 0), 14, lambda co: True), metal_dc)
    ribf(bm, putf, [(0.3, -0.2, 1.8), (0.05, -0.28, 1.5), (-0.18, -0.2, 1.2)], 0.05, lambda co: lerp3(GH_ROPE, (0.12, 0.09, 0.06), 0.5))
    putf(torus(bm, (-0.5, -0.4, 0.62), 0.065, 0.015, rot=(2.48, 0.0, 0.0), nu=14, nv=5), metal_dc)
    for k in range(3):
        putf(torus(bm, (-0.5, -0.44 - 0.03 * k, 0.55 - 0.05 * k), 0.025, 0.007, rot=(0.0 if k % 2 == 0 else 1.57, 0.2, 0.0), nu=10, nv=4), metal_dc)


MS["ghul"] = dict(name="Ghul", x=20.0, body=gh_body, big=gh_big, disp=gh_disp, col=gh_col, details=gh_details, rough=0.62, ems=2.5, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.38, 0.4, 0.33), edge_k=0.8, ao=1.0, sym=True, zh=1.0, k=1.5)



# ================================================================ LICH (x=25, Boss): Skelettmagier in zerfetzter Robe, Knochenkrone, Kristallstab, Seelenlicht in der Brust
LC_DARK = (0.003, 0.004, 0.004)
LC_ZS = [0.35, 0.55, 0.8, 1.1, 1.4, 1.7, 1.95]
LC_RS = [0.62, 0.55, 0.46, 0.38, 0.31, 0.27, 0.26]
LC_HP = [(0.12, -0.02, 3.2), (0.3, 0.03, 3.45), (0.42, 0.08, 3.7), (0.36, 0.12, 3.98)]
LC_HR = [0.06, 0.05, 0.035, 0.0]
LC_SL = {1: [((0.55, 0.0, 2.6), (0.8, -0.3, 2.15), [0.12, 0.15]), ((0.8, -0.3, 2.15), (0.72, -0.68, 2.0), [0.15, 0.2])],
         -1: [((-0.55, 0.0, 2.6), (-0.9, -0.25, 2.35), [0.12, 0.15]), ((-0.9, -0.25, 2.35), (-0.85, -0.72, 2.55), [0.15, 0.19])]}
LC_FA = {1: ((0.72, -0.6, 2.0), (0.7, -1.0, 1.85)), -1: ((-0.85, -0.65, 2.55), (-0.8, -1.05, 2.75))}
LC_STAFF = Vector((0.78, -1.08, 0.0))
LC_CLOTH_CAPS = [((0, 0, LC_ZS[i]), (0, 0, LC_ZS[i + 1]), [LC_RS[i], LC_RS[i + 1]]) for i in range(6)] + LC_SL[1] + LC_SL[-1]
LC_CLOTH_ELLS = [((0.0, 0.05, 2.62), (0.5, 0.3, 0.14)), ((0.0, 0.22, 2.95), (0.38, 0.1, 0.4))]
LC_BONE_CAPS = [((0, 0.07, 2.0), (0, 0.05, 2.75), [0.055, 0.05]), ((0, 0.04, 2.75), (0, -0.05, 2.88), [0.05, 0.045])] + [(LC_FA[s][0], LC_FA[s][1], [0.04, 0.032]) for s in (-1, 1)]
for _s in (-1, 1):
    for _i in range(3):
        LC_BONE_CAPS.append(((_s * LC_HP[_i][0], LC_HP[_i][1], LC_HP[_i][2]), (_s * LC_HP[_i + 1][0], LC_HP[_i + 1][1], LC_HP[_i + 1][2]), [LC_HR[_i], LC_HR[_i + 1]]))
LC_BONE_ELLS = [((0.0, -0.1, 3.05), (0.17, 0.2, 0.19)), ((0.0, -0.2, 2.83), (0.1, 0.12, 0.055)), ((0.1, -0.22, 2.98), (0.05, 0.07, 0.04)), ((-0.1, -0.22, 2.98), (0.05, 0.07, 0.04)),
                ((0.0, -0.24, 3.12), (0.15, 0.07, 0.04)), ((0.74, -1.04, 1.84), (0.05, 0.05, 0.04)), ((-0.8, -1.12, 2.78), (0.05, 0.06, 0.03))]
LC_CS = prim_sets(LC_CLOTH_CAPS, LC_CLOTH_ELLS)
LC_BS = prim_sets(LC_BONE_CAPS, LC_BONE_ELLS)


def lc_cloth_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 5.0 + Vector((6.0, 2.0, 4.0)), 0.5, 2.0, 3)
    c = lerp3((0.025, 0.04, 0.04), (0.1, 0.15, 0.13), t)
    mo = sstep(0.5, 0.72, noise.fractal(co * 3.5 + Vector((3.0, 8.0, 1.0)), 0.5, 2.0, 3))
    c = lerp3(c, (0.03, 0.07, 0.045), mo * 0.7)
    return lerp3(c, (0.09, 0.15, 0.12), (1.0 - sstep(0.05, 0.9, co.z)) * 0.4)


def lc_cloth_gl(co):
    low = 1.0 - sstep(0.05, 0.6, co.z)
    return (0.0, 0.04 * low, 0.03 * low)


def lc_wood_dc(co):
    t = 0.5 + 0.5 * noise.fractal(co * 8.0 + Vector((1.0, 6.0, 2.0)), 0.5, 2.0, 3)
    return lerp3((0.03, 0.022, 0.016), (0.13, 0.095, 0.06), t)


def lc_body(bm):
    tube(bm, [(0, 0, z) for z in LC_ZS], LC_RS, 22)
    for c, r in LC_CLOTH_ELLS:
        ell(bm, c, r, seg=20)
    for s in (-1, 1):
        for a, b, rs in LC_SL[s]:
            seg(bm, a, b, rs, n=6, nv=14)
    for a, b, rs in LC_BONE_CAPS[:2]:
        seg(bm, a, b, rs, n=6, nv=10)
    for s in (-1, 1):
        seg(bm, LC_FA[s][0], LC_FA[s][1], [0.04, 0.032], n=5, nv=8)
        tube(bm, [(s * x, y, z) for x, y, z in LC_HP], LC_HR, 10)
    for c, r in LC_BONE_ELLS:
        ell(bm, c, r, seg=24 if r[0] > 0.12 and r[2] > 0.15 else 12)
    for k in range(10):
        z = 2.02 + 0.075 * k
        ell(bm, (0, 0.07 - 0.0025 * k, z), (0.075, 0.06, 0.034), seg=10)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def lc_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.07, -0.265, 3.08))).length
        if r < 0.065:
            d -= 0.06 * (1.0 - r / 0.065) ** 2
    r = (p - Vector((0.0, -0.285, 2.97))).length
    if r < 0.035:
        d -= 0.04 * (1.0 - r / 0.035) ** 2
    return d


def lc_disp(p, nr, O):
    ec = prim_excess(LC_CS[0], LC_CS[1], p)
    eb = prim_excess(LC_BS[0], LC_BS[1], p)
    w = sstep(-0.012, 0.012, eb - ec)
    ang = math.atan2(p.y, p.x)
    fold = math.sin(ang * 9.0 + 3.0 * noise.noise(p * 1.5 + O[0]))
    dc = 0.026 * fold + 0.012 * noise.fractal(p * 6.0 + O[2], 0.5, 2.0, 3)
    dd, pts = noise.voronoi(Vector((p.x * 7.0, p.y * 7.0, p.z * 3.0)) + O[1])
    tear = 1.0 - sstep(0.0, 0.05, dd[1] - dd[0])
    dc -= 0.006 * tear
    mc = clamp(sstep(0.45, 0.7, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3)) * (0.3 + 0.7 * (1.0 - sstep(0.2, 1.6, p.z))))
    dc += 0.005 * mc * (0.5 + 0.5 * noise.noise(p * 26.0 + O[6])) + 0.003 * noise.noise(p * 44.0 + O[7])
    db, mb = bone_disp2(p, nr, O)
    d = db + (dc - db) * w
    hem = 1.0 - sstep(0.1, 0.9, p.z)
    return d, (mb[0] + (clamp(0.5 + 0.5 * fold) - mb[0]) * w, mb[1] + (tear - mb[1]) * w, mb[2] + (mc - mb[2]) * w, mb[3], w, hem * tear)


def lc_col(p, nr, m, ao, cav, O):
    bone, _ = bone_col2(p, nr, m, ao, cav, O)
    t = 0.5 + 0.5 * noise.fractal(p * 3.5 + O[6], 0.5, 2.0, 4)
    c = lerp3((0.018, 0.03, 0.03), (0.09, 0.14, 0.12), t)
    c = lerp3(c, (0.17, 0.22, 0.19), sstep(0.6, 0.95, m[0]) * 0.5)
    c = lerp3(c, (0.004, 0.008, 0.008), m[1] * 0.8)
    c = mul3(c, 1.0 - 0.5 * m[3])
    c = lerp3(c, (0.03, 0.07, 0.045), clamp(m[2] * 1.3) * 0.85)
    c = lerp3(c, (0.09, 0.15, 0.12), (1.0 - sstep(0.05, 0.9, p.z)) * 0.4)
    c = mul3(c, 1.0 - 0.45 * clamp(-cav))
    base = lerp3(bone, c, m[4])
    return base, mul3((0.04, 0.5, 0.4), clamp(m[5] * m[4]))


def lc_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    putg = make_putg(bm, colored)
    rnd = random.Random(41)
    TH = (0.34, 0.3, 0.2)
    FL, FLG = (0.15, 0.7, 0.45), (0.1, 0.6, 0.4)
    # Schaedel: Augen in Hoehlen, Zaehne, Mundhoehle
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.07, -0.235, 3.08), (0.045, 0.03, 0.05), seg=8), LC_DARK)
        put(ell(bm, (sx * 0.07, -0.26, 3.08), (0.03, 0.02, 0.032), seg=8), EYEC, EYEG)
    put(ell(bm, (0, -0.25, 2.88), (0.07, 0.05, 0.03), seg=8), LC_DARK)
    for k in range(9):
        x = (k - 4.0) * 0.016
        y = -0.3 + x * x * 3.5
        ln = 0.06 if k in (1, 7) else 0.035 + 0.02 * rnd.random()
        put(tube(bm, [Vector((x, y, 2.9)), Vector((x, y - 0.002, 2.9 - ln * 0.5)), Vector((x, y - 0.004, 2.9 - ln))], [0.011, 0.009, 0.0], 5), TH)
        put(tube(bm, [Vector((x, y - 0.015, 2.87)), Vector((x, y - 0.016, 2.87 + ln * 0.5)), Vector((x, y - 0.017, 2.87 + ln * 0.9))], [0.01, 0.008, 0.0], 5), TH)
    # Krone: Reif mit Knochenzacken
    putf(torus(bm, (0, -0.1, 3.21), 0.18, 0.014, rot=(0.0, 0.0, 0.0), nu=22, nv=5, sc=(1.0, 1.1, 1.0)), metal_dc)
    for k in range(7):
        a = math.pi * (1.1 + 0.8 * k / 6.0)
        c0 = Vector((0.18 * math.cos(a), -0.1 + 0.2 * math.sin(a), 3.21))
        ln = 0.28 if k == 3 else 0.14 + 0.08 * (1.0 - abs(k - 3) / 3.0)
        dv = Vector((math.cos(a) * 0.25, math.sin(a) * 0.25, 1.0)).normalized()
        putf(tube(bm, [c0, c0 + dv * ln * 0.5, c0 + dv * ln], [0.022, 0.017, 0.0], 5), bone_dc)
    # Rippenkaefig mit Seelenlicht
    putf(tube(bm, [(0, -0.31, 2.0), (0, -0.33, 2.3), (0, -0.3, 2.62)], [0.02, 0.022, 0.02], 5), bone_dc)
    for sx in (-1, 1):
        for k, w in enumerate((0.3, 0.34, 0.36, 0.36, 0.33, 0.28, 0.2)):
            z = 2.02 + 0.1 * k
            putf(curve3(bm, (sx * 0.05, 0.08, z), (sx * w * 1.9, -0.04, z + 0.03), (sx * 0.05, -0.3, z - 0.1), [0.032, 0.028, 0.02], n=8, nv=5), bone_dc)
    put(ell(bm, (0, -0.04, 2.33), (0.24, 0.15, 0.4), seg=10), LC_DARK)
    put(ell(bm, (0, -0.12, 2.33), (0.1, 0.1, 0.1), seg=12), FL, FLG)
    crystal(bm, put, (0, -0.12, 2.38), (0, 0.0, 1.0), 0.26, 0.07, FL, FLG, nv=6)
    # Haende: rechts greift den Stab, links haelt eine Seelenflamme
    G = LC_STAFF
    putf(ell(bm, (0.74, -1.04, 1.84), (0.05, 0.05, 0.04), seg=8), bone_dc)
    for k in range(4):
        putf(torus(bm, (G.x, G.y, 1.76 + 0.04 * k), 0.052, 0.014, nu=12, nv=5), bone_dc)
    wl = Vector(LC_FA[-1][1])
    dl = Vector((0.11, -0.89, 0.44)).normalized()
    for k in range(4):
        finger(bm, putf, wl + dl * 0.05 + Vector(((k - 1.5) * 0.032, 0, 0)), dl + Vector(((k - 1.5) * 0.12, 0, 0)), (0, 0, 1), (0.1, 0.085, 0.07, 0.12), 0.016, 0.5, bone_dc, bone_dc)
    finger(bm, putf, wl + dl * 0.03 + Vector((0.05, 0, 0)), (0.7, -0.6, 0.3), (0, 0, 1), (0.07, 0.06, 0.1), 0.016, 0.5, bone_dc, bone_dc)
    wisp(bm, put, wl + dl * 0.2 + Vector((0, 0, 0.12)), 0.08, FL, FLG)
    # Stab: Holz, Metallringe, Knochenkrallen und Leuchtkristall
    putg(tube(bm, [(G.x, G.y, 0.0), (G.x, G.y, 1.9), (G.x, G.y, 3.3)], [0.032, 0.03, 0.028], 8), lc_wood_dc)
    putf(seg(bm, (G.x, G.y, 0.0), (G.x, G.y, 0.2), [0.042, 0.04], n=2, nv=8), metal_dc)
    for z in (0.9, 1.6, 2.2, 3.2):
        putf(torus(bm, (G.x, G.y, z), 0.036, 0.011, nu=12, nv=4), metal_dc)
    for a in (0.0, 2.094, 4.189):
        dv = Vector((math.cos(a), math.sin(a), 0.0))
        b0 = Vector((G.x, G.y, 3.28)) + dv * 0.035
        putf(curve3(bm, b0, Vector((G.x, G.y, 3.62)) + dv * 0.32, Vector((G.x, G.y, 4.05)) + dv * 0.06, [0.036, 0.03, 0.0], n=9, nv=6), bone_dc)
    SF, SFG = (0.2, 0.75, 0.65), (0.1, 0.62, 0.52)
    crystal(bm, put, (G.x, G.y, 3.3), (0, 0, 1), 0.8, 0.09, SF, SFG, nv=6)
    crystal(bm, put, (G.x, G.y, 3.33), (0.5, 0.2, 1.0), 0.45, 0.05, SF, SFG, nv=5)
    crystal(bm, put, (G.x, G.y, 3.33), (-0.45, -0.3, 1.0), 0.4, 0.05, SF, SFG, nv=5)
    # Ruestungsreste: Schulterplatten, Kragenring, Guertel
    for sx in (-1, 1):
        putf(dome2(bm, (sx * 0.62, 0.0, 2.74), (0.26, 0.24, 0.18), -0.3, (0, sx * 0.25, 0), 14, lambda co: True), metal_dc)
        putf(dome2(bm, (sx * 0.66, 0.0, 2.58), (0.24, 0.22, 0.14), -0.3, (0, sx * 0.5, 0), 12, lambda co: True), metal_dc)
        for q, dv in (((sx * 0.62, -0.02, 2.9), (sx * 0.15, 0, 1.0)), ((sx * 0.78, 0.0, 2.84), (sx * 0.7, 0, 0.7)), ((sx * 0.5, 0.0, 2.9), (-sx * 0.2, 0, 1.0))):
            dvv = Vector(dv).normalized()
            putf(tube(bm, [Vector(q), Vector(q) + dvv * 0.12, Vector(q) + dvv * 0.26], [0.04, 0.03, 0.0], 6), metal_dc)
    putf(torus(bm, (0, 0.02, 2.72), 0.2, 0.03, nu=20, nv=5, sc=(1.0, 0.85, 1.0)), metal_dc)
    putf(torus(bm, (0, 0.0, 1.92), 0.285, 0.03, nu=24, nv=5), lambda co: lerp3((0.04, 0.03, 0.022), (0.12, 0.09, 0.06), 0.5 + 0.5 * noise.noise(co * 25.0)))
    putf(box(bm, (0, -0.295, 1.92), (0.09, 0.03, 0.08), (0, 0, 0), 0.008), metal_dc)
    # Stoff: Wappenrock, Umhang, Saumfetzen, Aermelfetzen
    putg(ribbon(bm, [bez([(0, -0.29, 1.88), (0, -0.4, 1.2), (0.02, -0.44, 0.5)], t / 8.0) for t in range(9)], 0.22, 0.012), lc_cloth_dc, lc_cloth_gl)
    putg(ribbon(bm, [bez([(0.2, -0.22, 1.88), (0.3, -0.34, 1.2), (0.3, -0.4, 0.45)], t / 8.0) for t in range(9)], 0.14, 0.012), lc_cloth_dc, lc_cloth_gl)
    putg(ribbon(bm, [bez([(-0.2, -0.22, 1.88), (-0.3, -0.34, 1.2), (-0.28, -0.4, 0.5)], t / 8.0) for t in range(9)], 0.14, 0.012), lc_cloth_dc, lc_cloth_gl)
    for k in range(5):
        x = (k - 2.0) * 0.18
        putg(ribbon(bm, [bez([(x, 0.28, 2.7), (x * 1.5, 0.55, 1.6), (x * 1.7, 0.68, 0.4 + 0.1 * rnd.random())], t / 8.0) for t in range(9)], 0.2, 0.012), lc_cloth_dc, lc_cloth_gl)
    for k in range(24):
        a = 2.0 * math.pi * k / 24.0 + rnd.uniform(-0.05, 0.05)
        ca, sa = math.cos(a), math.sin(a)
        z1 = rnd.uniform(0.03, 0.2)
        putg(ribbon(bm, [bez([(0.58 * ca, 0.58 * sa, 0.5), (0.63 * ca, 0.63 * sa, 0.3), (0.7 * ca, 0.7 * sa, z1)], t / 6.0) for t in range(7)], rnd.uniform(0.13, 0.19), 0.012), lc_cloth_dc, lc_cloth_gl)
    for C in (Vector((0.72, -0.68, 2.0)), Vector((-0.85, -0.72, 2.55))):
        for k in range(5):
            a = math.pi + (k + 0.5) * math.pi / 5.0
            o = Vector((0.19 * math.cos(a), 0.0, 0.19 * math.sin(a)))
            putg(ribbon(bm, [C + o + Vector((0, -0.01 * t, -0.07 * t)) for t in range(7)], 0.08, 0.01), lc_cloth_dc, lc_cloth_gl)


MS["lich"] = dict(name="Lich", x=25.0, body=lc_body, big=lc_big, disp=lc_disp, col=lc_col, details=lc_details, rough=0.6, ems=2.5, vox=(0.009, 0.0105, 0.013, 0.013), edge=(0.34, 0.32, 0.24), edge_k=0.7, ao=1.0, sym=False, zh=2.6, k=0.95)



# ================================================================ KNOCHENDRACHE (x=32, Boss): Drachenskelett, Knochenfluegel mit Membranfetzen, Rippenkaefig, Wirbelschwanz, Leuchtkern
KD_DARK = (0.003, 0.004, 0.004)
KD_TEETH = (0.32, 0.28, 0.19)
KD_MEM, KD_VEIN, KD_VG = (0.02, 0.04, 0.045), (0.06, 0.4, 0.34), (0.05, 0.5, 0.42)
KD_CORE, KD_COREG = (0.15, 0.7, 0.5), (0.1, 0.62, 0.45)
KD_NECK = [(0, -0.6, 2.4), (0, -1.4, 3.2), (0, -2.2, 3.2), (0, -2.6, 2.9)]
KD_TAIL = [(0, 2.0, 1.9), (0, 3.5, 1.5), (0, 4.8, 0.6), (0.8, 6.2, 0.35)]


def kd_zs(y):
    return 2.35 - 0.159 * (y + 0.5)


def kd_body(bm):
    tube(bm, [(0, y, kd_zs(y)) for y in (-0.5, 0.2, 0.9, 1.7)], [0.09, 0.09, 0.09, 0.1], 10)
    for k in range(12):
        y = -0.5 + 0.2 * k
        ell(bm, (0, y, kd_zs(y)), (0.12, 0.1, 0.11), seg=10)
    ell(bm, (0, 1.8, 1.95), (0.4, 0.45, 0.22), seg=16)
    nk = [bez(KD_NECK, k / 9.0) for k in range(10)]
    tube(bm, nk, [0.07] * 10, 8)
    for k, q in enumerate(nk):
        ell(bm, q, (0.12 - 0.003 * k, 0.1, 0.1 - 0.002 * k), seg=10)
    tl = [bez(KD_TAIL, k / 21.0) for k in range(22)]
    tube(bm, tl, [0.075 - 0.0025 * k for k in range(22)], 8)
    for k, q in enumerate(tl):
        r = 0.14 - 0.005 * k
        ell(bm, q, (r, r * 1.1, r * 0.9), seg=10)
    ell(bm, (0, -2.95, 2.88), (0.2, 0.34, 0.19), seg=22)
    ell(bm, (0, -3.45, 2.78), (0.14, 0.3, 0.11), seg=16)
    ell(bm, (0, -3.3, 2.52), (0.1, 0.34, 0.05), rot=(0.12, 0, 0), seg=14)
    ell(bm, (0, -3.0, 3.08), (0.1, 0.2, 0.05), seg=10)
    for sx in (-1, 1):
        ell(bm, (sx * 0.15, -3.0, 3.0), (0.07, 0.14, 0.07), seg=10)
        curve3(bm, (sx * 0.14, -2.95, 3.0), (sx * 0.5, -2.6, 3.5), (sx * 0.55, -2.0, 3.55), [0.08, 0.055, 0.0], n=9, nv=8)
        curve3(bm, (sx * 0.2, -2.85, 2.9), (sx * 0.6, -2.6, 2.95), (sx * 0.8, -2.2, 2.8), [0.06, 0.04, 0.0], n=8, nv=7)
        ell(bm, (sx * 0.5, -0.2, 2.6), (0.2, 0.22, 0.2), seg=12)
        ell(bm, (sx * 0.47, -0.25, 2.35), (0.1, 0.3, 0.14), seg=10)
        ell(bm, (sx * 0.4, 1.75, 2.05), (0.12, 0.4, 0.2), seg=10)
        hip, kn, an, ft = (sx * 0.5, 1.7, 1.9), (sx * 0.75, 1.0, 1.05), (sx * 0.8, 1.55, 0.42), (sx * 0.8, 0.95, 0.1)
        ell(bm, hip, (0.17, 0.17, 0.17), seg=12)
        seg(bm, hip, kn, [0.11, 0.08, 0.09], n=7, nv=10)
        ell(bm, kn, (0.1, 0.1, 0.1), seg=10)
        seg(bm, kn, an, [0.08, 0.05, 0.06], n=7, nv=9)
        ell(bm, an, (0.07, 0.07, 0.07), seg=8)
        seg(bm, an, ft, [0.05, 0.04, 0.045], n=5, nv=8)
        ell(bm, (sx * 0.8, 0.75, 0.08), (0.12, 0.22, 0.06), seg=10)
        sh, el, wr, fo = (sx * 0.55, -0.3, 2.3), (sx * 0.75, 0.0, 1.4), (sx * 0.8, -0.8, 0.5), (sx * 0.8, -1.0, 0.08)
        seg(bm, sh, el, [0.09, 0.065, 0.075], n=6, nv=9)
        ell(bm, el, (0.075, 0.075, 0.075), seg=8)
        seg(bm, el, wr, [0.07, 0.045, 0.055], n=6, nv=9)
        ell(bm, wr, (0.055, 0.055, 0.055), seg=8)
        seg(bm, wr, fo, [0.045, 0.036], n=4, nv=7)
        ell(bm, (sx * 0.8, -1.05, 0.07), (0.1, 0.18, 0.05), seg=10)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def kd_big(p, nr):
    d = 0.0
    for sx in (-1, 1):
        r = (p - Vector((sx * 0.17, -3.1, 2.93))).length
        if r < 0.075:
            d -= 0.08 * (1.0 - r / 0.075) ** 2
        r = (p - Vector((sx * 0.04, -3.74, 2.8))).length
        if r < 0.03:
            d -= 0.03 * (1.0 - r / 0.03) ** 2
    return d


def kd_col(p, nr, m, ao, cav, O):
    base, g = bone_col2(p, nr, m, ao, cav, O)
    base = lerp3(base, (0.04, 0.075, 0.07), clamp(m[4] * 1.3) * 0.5)
    return base, (0.0, 0.0, 0.0)


def kd_wing(bm, put, putf, putg, sx):
    S0 = Vector((sx * 0.55, -0.2, 2.65))
    E = Vector((sx * 1.5, 0.4, 3.5))
    W = Vector((sx * 2.2, -0.3, 4.5))
    F = [Vector((sx * 3.6, 0.2, 5.0)), Vector((sx * 3.7, 1.6, 3.6)), Vector((sx * 3.1, 2.7, 2.3)), Vector((sx * 0.6, 1.8, 2.3))]
    putf(seg(bm, S0, E, [0.1, 0.075, 0.08], n=7, nv=8), bone_dc)
    putf(ell(bm, E, (0.09, 0.09, 0.09), seg=8), bone_dc)
    putf(seg(bm, E, W, [0.075, 0.055, 0.06], n=7, nv=8), bone_dc)
    putf(ell(bm, W, (0.1, 0.1, 0.1), seg=8), bone_dc)
    putf(tube(bm, [W, W + Vector((sx * 0.2, -0.22, 0.15)), W + Vector((sx * 0.35, -0.5, 0.08))], [0.07, 0.05, 0.0], 6), bone_dc)
    for i, f in enumerate(F[:3]):
        putf(curve3(bm, W, (W + f) * 0.5 + Vector((0, 0, 0.25)), f, [0.065, 0.045, 0.0], n=8, nv=6), bone_dc)
        for t in (0.35, 0.65):
            q = bez([W, (W + f) * 0.5 + Vector((0, 0, 0.25)), f], t)
            putf(tube(bm, [q, q + Vector((0, 0.05, 0.1)), q + Vector((0, 0.12, 0.2))], [0.03, 0.022, 0.0], 5), bone_dc)
    for i in range(3):
        A, B = F[i], F[i + 1]
        grid = []
        for j in range(8):
            row = []
            for ii in range(7):
                u = ii / 6.0
                te = 1.0 - 0.2 * math.sin(math.pi * u)
                rg = 1.0 - 0.16 * clamp(noise.noise(Vector((u * 5.0 + i * 3.1, j * 0.5, sx * 2.0))) + 0.2) * sstep(4.0, 7.0, j)
                t = (0.12 + 0.88 * j / 7.0) * te * rg
                P = W + ((A - W) * (1.0 - u) + (B - W) * u) * t
                P.z -= 0.16 * math.sin(math.pi * u) * t
                row.append(P)
            grid.append(row)
        for off, rev in ((0.012, sx > 0), (-0.012, sx < 0)):
            vs = [[bm.verts.new(P + Vector((0, 0, off))) for P in row] for row in grid]
            for j in range(7):
                for ii in range(6):
                    if j >= 4 and noise.noise(Vector((ii * 0.9 + i * 2.0, j * 0.8, sx * 3.0 + 1.7))) > 0.34:
                        continue
                    q = (vs[j][ii], vs[j][ii + 1], vs[j + 1][ii + 1], vs[j + 1][ii])
                    try:
                        bm.faces.new(q[::-1] if rev else q)
                    except ValueError:
                        pass
            bmesh.ops.delete(bm, geom=[v for row in vs for v in row if not v.link_faces], context="VERTS")
            putf([v for row in vs for v in row if v.is_valid], lambda co: lerp3(KD_MEM, (0.07, 0.1, 0.09), 0.5 + 0.5 * noise.noise(co * 6.0)))
        mid = [grid[j][3] + Vector((0, 0, 0.03)) for j in range(6)]
        putg(tube(bm, mid, [0.02, 0.016, 0.013, 0.01, 0.008, 0.0], 4), lambda co: KD_VEIN, lambda co: KD_VG)


def kd_details(bm, colored):
    put = make_put(bm, colored)
    putf = make_putf(bm, colored)
    putg = make_putg(bm, colored)
    rnd = random.Random(51)
    for sx in (-1, 1):
        put(ell(bm, (sx * 0.17, -3.07, 2.93), (0.03, 0.025, 0.03), seg=8), EYEC, EYEG)
    put(ell(bm, (0, -3.35, 2.6), (0.1, 0.3, 0.05), seg=10), KD_DARK)
    for sx in (-1, 1):
        for k in range(9):
            y = -3.1 - 0.075 * k
            x = sx * 0.1 * math.sqrt(max(0.0, 1.0 - ((y + 3.4) / 0.42) ** 2)) * 0.9
            ln = 0.2 if k == 2 else 0.07 + 0.04 * rnd.random()
            put(tube(bm, [Vector((x, y, 2.68)), Vector((x, y - 0.003, 2.68 - ln * 0.5)), Vector((x, y - 0.006, 2.68 - ln))], [0.022, 0.017, 0.0], 5), KD_TEETH)
            ln2 = 0.15 if k == 3 else 0.06 + 0.04 * rnd.random()
            put(tube(bm, [Vector((x * 0.85, y + 0.05, 2.55)), Vector((x * 0.85, y + 0.05, 2.55 + ln2 * 0.5)), Vector((x * 0.85, y + 0.048, 2.55 + ln2))], [0.02, 0.015, 0.0], 5), KD_TEETH)
    # Rippenkaefig mit Leuchtkern
    for sx in (-1, 1):
        for k in range(9):
            y = -0.3 + 0.2 * k
            zs = kd_zs(y)
            w = 0.55 + 0.5 * math.sin(math.pi * (k + 1) / 10.0)
            putf(curve3(bm, (sx * 0.1, y, zs - 0.02), (sx * w * 1.8, y - 0.05, zs - 0.15), (sx * 0.08, y - 0.1, zs - 0.85 * (0.8 + 0.2 * w)), [0.05, 0.045, 0.03], n=10, nv=7), bone_dc)
    putf(tube(bm, [(0, -0.45, kd_zs(-0.4) - 0.9), (0, 0.4, kd_zs(0.4) - 0.92), (0, 1.3, kd_zs(1.3) - 0.85)], [0.04, 0.045, 0.035], 7), bone_dc)
    put(ell(bm, (0, 0.45, 1.85), (0.34, 0.5, 0.36), seg=12), KD_DARK)
    put(ell(bm, (0, 0.3, 1.8), (0.28, 0.3, 0.28), seg=14), KD_CORE, KD_COREG)
    for k in range(5):
        a = k * 1.26
        crystal(bm, put, (0.15 * math.cos(a), 0.3 + 0.15 * math.sin(a), 1.95), (math.cos(a) * 0.6, math.sin(a) * 0.4, 1.0), 0.28, 0.05, KD_CORE, KD_COREG, nv=5)
    # Rueckenzacken (Hals, Ruecken, Schwanz) und Schwanzklinge
    for k in range(10):
        q = bez(KD_NECK, k / 9.0)
        putf(tube(bm, [q + Vector((0, 0, 0.08)), q + Vector((0, 0.04, 0.22)), q + Vector((0, 0.1, 0.34))], [0.04, 0.03, 0.0], 5), bone_dc)
    for k in range(12):
        y = -0.5 + 0.2 * k
        putf(tube(bm, [(0, y, kd_zs(y) + 0.08), (0, y + 0.06, kd_zs(y) + 0.25), (0, y + 0.14, kd_zs(y) + 0.42)], [0.045, 0.035, 0.0], 5), bone_dc)
    for k in range(22):
        q = bez(KD_TAIL, k / 21.0)
        ln = 0.34 - 0.012 * k
        putf(tube(bm, [q + Vector((0, 0, 0.1)), q + Vector((0, 0.05, 0.1 + ln * 0.5)), q + Vector((0, 0.12, 0.1 + ln))], [0.04 - 0.001 * k, 0.03, 0.0], 5), bone_dc)
    te = Vector(bez(KD_TAIL, 1.0))
    putf(ribbon(bm, [te + Vector((0, 0.0, 0.0)), te + Vector((0.05, 0.25, 0.02)), te + Vector((0.12, 0.55, 0.0)), te + Vector((0.22, 0.85, -0.02))], 0.34, 0.03), bone_dc)
    # Fuesse: Krallen
    for sx in (-1, 1):
        for k in range(3):
            finger(bm, putf, (sx * 0.8 + (k - 1) * 0.1, 0.55, 0.07), (0, -1.0, -0.05), (0, 0, -1), (0.18, 0.12, 0.28), 0.035, 0.25, bone_dc, lambda co: lerp3((0.06, 0.05, 0.04), (0.2, 0.17, 0.11), 0.5 + 0.5 * noise.noise(co * 12.0)))
            finger(bm, putf, (sx * 0.8 + (k - 1) * 0.1, -1.2, 0.06), (0, -1.0, -0.05), (0, 0, -1), (0.15, 0.1, 0.24), 0.03, 0.25, bone_dc, lambda co: lerp3((0.06, 0.05, 0.04), (0.2, 0.17, 0.11), 0.5 + 0.5 * noise.noise(co * 12.0)))
        putf(tube(bm, [(sx * 0.8, 1.05, 0.2), (sx * 0.8, 1.2, 0.3), (sx * 0.8, 1.28, 0.42)], [0.04, 0.03, 0.0], 5), bone_dc)
    for sx in (-1, 1):
        kd_wing(bm, put, putf, putg, sx)


MS["knochendrache"] = dict(name="Knochendrache", x=32.0, body=kd_body, big=kd_big, disp=bone_disp2, col=kd_col, details=kd_details, rough=0.6, ems=2.5, vox=(0.0095, 0.011, 0.013, 0.013), edge=(0.42, 0.36, 0.25), edge_k=0.8, ao=1.0, sym=False, zh=2.5, k=1.0)


# Ablauf: alle vier Monster nacheinander (Vorschau: separates Skript mit temporaerer Kamera/Licht)
result = {k_: run(k_) for k_ in ("irrlicht", "ghul", "lich", "knochendrache")}
