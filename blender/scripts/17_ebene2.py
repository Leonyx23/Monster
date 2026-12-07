import bpy
import bmesh
import math
import random
from mathutils import Vector, Matrix, noise
from mathutils.bvhtree import BVHTree

# 17_ebene2.py - Pump & Smash: Ebene 2 "Versunkene Gruft", 8 Untoten-Monster (Helfer aus 15_monster_hq.py)
# Technik: Primitive + gebogene Roehren (tube) -> join -> feines VOXEL-Remesh -> Smooth ->
# Displace (Relief) -> Smooth -> Decimate; Details danach; Vertex-Farben mit Raycast-AO + Kavitaet + Noise.
# Teil-Neubau: scene["e2_only"] = "skelett,lich" (Komma-Liste), leer = alle. Objekte: COL_Ebene2, y = 8.

bpy.ops.wm.save_mainfile()
_a = bpy.context.active_object
if _a is not None and _a.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")

R = math.radians


def find_lc(lc, name):
    if lc.name == name:
        return lc
    for ch in lc.children:
        r = find_lc(ch, name)
        if r is not None:
            return r
    return None


# neue Sammlung COL_Ebene2 unter COL_PumpSmash; neue Primitive sollen dort landen
COL = bpy.data.collections.get("COL_Ebene2")
if COL is None:
    COL = bpy.data.collections.new("COL_Ebene2")
_pump = bpy.data.collections.get("COL_PumpSmash")
_parent = _pump if _pump is not None else bpy.context.scene.collection
if COL.name not in _parent.children:
    _parent.children.link(COL)
bpy.context.view_layer.active_layer_collection = find_lc(bpy.context.view_layer.layer_collection, "COL_Ebene2")
# nur Reste eigener Laeufe entfernen
for _ob in list(bpy.data.objects):
    if _ob.name.startswith("e2_tmp") and _ob.type == "MESH":
        _me = _ob.data
        bpy.data.objects.remove(_ob, do_unlink=True)
        if _me is not None and _me.users == 0:
            bpy.data.meshes.remove(_me)
BODY = []
DET = []
MATS = {}
TEX = {}
_o = bpy.context.scene.get("e2_only", "")
ONLY = set(_o.split(",")) if _o else None


# ---------------------------------------------------------------- helpers
def mat(name, rgb, rough=0.6, emit=0.0, metal=0.0, vc=1.0, ecol=None):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    outn = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(b.outputs["BSDF"], outn.inputs["Surface"])
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Emission Strength"].default_value = 0.0
    if emit > 0 and ecol is None:
        b.inputs["Base Color"].default_value = (rgb[0] * 0.25, rgb[1] * 0.25, rgb[2] * 0.25, 1.0)
        b.inputs["Emission Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        b.inputs["Emission Strength"].default_value = emit
        vc = 0.0
    else:
        b.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        if emit > 0:
            b.inputs["Emission Color"].default_value = (ecol[0], ecol[1], ecol[2], 1.0)
            b.inputs["Emission Strength"].default_value = emit
        if vc > 0:
            vcn = nt.nodes.new("ShaderNodeVertexColor")
            vcn.layer_name = "Color"
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs[0].default_value = 1.0
            mix.inputs[6].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
            nt.links.new(vcn.outputs["Color"], mix.inputs[7])
            nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    m["vcamp"] = float(vc)
    m.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    MATS[name] = m
    return m


def sel(ob):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def tris(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def begin():
    BODY.clear()
    DET.clear()


def mk(bm, m, loc=(0, 0, 0), rot=(0, 0, 0), body=False):
    me = bpy.data.meshes.new("e2_tmp")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(m)
    ob = bpy.data.objects.new("e2_tmp", me)
    COL.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    (BODY if body else DET).append(ob)
    return ob


def part(kind, loc, sc, m, rot=(0, 0, 0), seg=12, smooth=True, body=False, verts=8, bevel=None, bseg=2):
    if kind == "cube":
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=2)
        for v in bm.verts:
            v.co = Vector((v.co.x * sc[0], v.co.y * sc[1], v.co.z * sc[2]))
        bw = min(sc) * 0.5 if bevel is None else min(bevel, min(sc) * 0.95)
        if bw > 0.004:
            bmesh.ops.bevel(bm, geom=bm.verts[:] + bm.edges[:], offset=bw, segments=bseg, profile=0.5, affect="EDGES")
        return mk(bm, m, loc, rot, body)
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=max(5, seg // 2), radius=1, location=loc)
    elif kind == "ico":
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1, location=loc)
    elif kind == "cyl":
        bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=1, depth=2, location=loc)
    ob = bpy.context.active_object
    ob.name = "e2_tmp"
    ob.scale = sc
    ob.rotation_euler = rot
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.materials.append(m)
    (BODY if body else DET).append(ob)
    return ob


def tube(pts, radii, m, verts=10, body=False):
    """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    bm = bmesh.new()
    t0 = (pts[1] - pts[0]).normalized()
    ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
    nrm = ref.cross(t0).normalized()
    rings = []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        nrm = (nrm - t * nrm.dot(t)).normalized()
        bn = t.cross(nrm)
        r = radii[i]
        if r <= 1e-5:
            rings.append([bm.verts.new(p)])
        else:
            rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / verts) + bn * math.sin(2 * math.pi * j / verts)) * r) for j in range(verts)])
    for i in range(n - 1):
        a, b = rings[i], rings[i + 1]
        if len(a) == 1 and len(b) == 1:
            continue
        for j in range(verts):
            j2 = (j + 1) % verts
            try:
                if len(b) == 1:
                    bm.faces.new((a[j], a[j2], b[0]))
                elif len(a) == 1:
                    bm.faces.new((a[0], b[j2], b[j]))
                else:
                    bm.faces.new((a[j], a[j2], b[j2], b[j]))
            except ValueError:
                pass
    for ring in (rings[0], rings[-1]):
        if len(ring) > 2:
            try:
                bm.faces.new(ring)
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return mk(bm, m, (0, 0, 0), (0, 0, 0), body)


def prof(rs, t):
    if len(rs) == 1:
        return rs[0]
    x = t * (len(rs) - 1)
    i = min(int(x), len(rs) - 2)
    f = x - i
    f = f * f * (3 - 2 * f)
    return rs[i] * (1 - f) + rs[i + 1] * f


def seg(p1, p2, rs, m, n=7, bend=(0, 0, 0), verts=12, body=False):
    a, b, bd = Vector(p1), Vector(p2), Vector(bend)
    pts, rr = [], []
    for k in range(n):
        t = k / (n - 1.0)
        pts.append(a + (b - a) * t + bd * (4 * t * (1 - t)))
        rr.append(prof(rs, t))
    return tube(pts, rr, m, verts=verts, body=body)


def curve3(p1, p2, p3, rs, m, n=8, verts=8, body=False):
    """Quadratisch gebogene Roehre p1 -> p3 ueber Kontrollpunkt p2."""
    a, b, c = Vector(p1), Vector(p2), Vector(p3)
    pts, rr = [], []
    for k in range(n):
        t = k / (n - 1.0)
        pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
        rr.append(prof(rs, t))
    return tube(pts, rr, m, verts=verts, body=body)


def limb(p1, p2, r1, r2, m, verts=10, smooth=True, body=False):
    a, b = Vector(p1), Vector(p2)
    return tube([a, a * 0.75 + b * 0.25, (a + b) / 2, a * 0.25 + b * 0.75, b], [r1, r1 * 0.75 + r2 * 0.25, (r1 + r2) / 2, r1 * 0.25 + r2 * 0.75, r2], m, verts=max(verts, 8), body=body)


def dome(c, sc, m, rot=(0, 0, 0), seg=16, body=False):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2, radius=1, location=c)
    ob = bpy.context.active_object
    ob.name = "e2_tmp"
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    ob.scale = sc
    ob.rotation_euler = rot
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.materials.append(m)
    (BODY if body else DET).append(ob)
    return ob


def surf(c, r, d):
    d = Vector(d)
    t = 1.0 / math.sqrt((d.x / r[0]) ** 2 + (d.y / r[1]) ** 2 + (d.z / r[2]) ** 2)
    p = Vector(c) + d * t
    n = Vector(((p.x - c[0]) / r[0] ** 2, (p.y - c[1]) / r[1] ** 2, (p.z - c[2]) / r[2] ** 2)).normalized()
    return p, n


def front_d(c, r, x, z):
    dx, dz = x - c[0], z - c[2]
    q = max(1 - (dx / r[0]) ** 2 - (dz / r[2]) ** 2, 0.05)
    return (dx, -r[1] * math.sqrt(q), dz)


def spot(c, r, d, size, m, kind="sphere", spin=0.0, sink=0.3, seg=10, body=False, bevel=None, bseg=2):
    """Abgeflachtes Teil auf einem Ellipsoid. size = (horizontal, vertikal, normal)."""
    p, n = surf(c, r, d)
    up = Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((0, 1, 0))
    x = up.cross(n).normalized()
    y = n.cross(x)
    rot = (Matrix((x, y, n)).transposed() @ Matrix.Rotation(spin, 3, "Z")).to_euler()
    return part(kind, p - n * size[2] * sink, size, m, rot=rot, seg=seg, body=body, bevel=bevel, bseg=bseg)


def curve(c, r, xs, zf, size, m, seg=6):
    for x in xs:
        spot(c, r, front_d(c, r, x, zf(x)), size, m, seg=seg)


def scatter(c, r, n, smin, smax, m, rng, zmin=-0.1, flat=0.8, kind="sphere", seg=8, back=True, sink=0.35, body=False):
    k = 0
    while k < n:
        d = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(zmin, 1.0)))
        if d.length < 0.3:
            continue
        d.normalize()
        if (not back) and d.y > 0.4:
            continue
        s = rng.uniform(smin, smax)
        spot(c, r, d, (s, s, s * flat), m, kind=kind, seg=seg, spin=rng.uniform(0, 3), sink=sink, body=body)
        k += 1


def tex(kind, scale):
    key = kind + str(scale)
    if key not in TEX:
        t = bpy.data.textures.get("E2_" + key) or bpy.data.textures.new("E2_" + key, type=kind)
        t.noise_scale = scale
        if kind == "CLOUDS":
            t.noise_depth = 2
        TEX[key] = t
    return TEX[key]


def join(obs):
    sel(obs[0])
    for o in obs:
        o.select_set(True)
    bpy.ops.object.join()
    ob = bpy.context.active_object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return ob


def add_mod(ob, typ):
    sel(ob)
    bpy.ops.object.modifier_add(type=typ)
    return ob.modifiers[-1]


def apply_last(ob, md):
    sel(ob)
    bpy.ops.object.modifier_apply(modifier=md.name)


def mod_smooth(ob, factor, iters):
    md = add_mod(ob, "SMOOTH")
    md.factor = factor
    md.iterations = iters
    apply_last(ob, md)


def make_body(voxel=0.03, target=10000, disp=None, objs=None, sm=6, sm2=3):
    ob = join(objs if objs is not None else list(BODY))
    md = add_mod(ob, "REMESH")
    md.mode = "VOXEL"
    md.voxel_size = voxel
    md.adaptivity = 0.0
    apply_last(ob, md)
    mod_smooth(ob, 0.8, sm)
    for kind, scale, strength in (disp or []):
        md = add_mod(ob, "DISPLACE")
        md.texture = tex(kind, scale)
        md.texture_coords = "LOCAL"
        md.direction = "NORMAL"
        md.mid_level = 0.5
        md.strength = strength
        apply_last(ob, md)
    mod_smooth(ob, 0.5, sm2)
    n = tris(ob)
    if n > target:
        md = add_mod(ob, "DECIMATE")
        md.ratio = max(0.02, target / float(n))
        apply_last(ob, md)
    ob.data.update()
    return ob


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def paint(ob, tint=(0.0, 0.0, 0.0), seed=0.0, contrast=1.0, zt=(0.0, 0.0, 0.0)):
    """Vertex-Farben: Raycast-AO + Kavitaet/Kanten + hochfrequenter Noise -> Color Attribute 'Color'."""
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    bvh = BVHTree.FromBMesh(bm)
    zmax = max(0.1, max(v.co.z for v in bm.verts))
    vm = {}
    for f in bm.faces:
        for v in f.verts:
            vm[v.index] = f.material_index
    amps = [(m.get("vcamp", 1.0) if m else 0.0) for m in me.materials]
    off = Vector((seed * 13.1, seed * 7.7, seed * 3.3))
    N = 12
    dirs = []
    for i in range(N):
        z = math.sqrt((i + 0.5) / N)
        ph = i * 2.399963
        s = math.sqrt(max(0.0, 1 - z * z))
        dirs.append((s * math.cos(ph), s * math.sin(ph), z))
    flat = []
    for v in bm.verts:
        amp = amps[vm.get(v.index, 0)] if amps else 1.0
        if amp <= 0.0:
            flat += [1.0, 1.0, 1.0, 1.0]
            continue
        p = v.co
        n = v.normal
        up0 = Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((0, 1, 0))
        t = up0.cross(n).normalized()
        bn = n.cross(t)
        o = p + n * 0.025
        occ = 0
        for dx, dy, dz in dirs:
            if bvh.ray_cast(o, t * dx + bn * dy + n * dz, 0.7)[0] is not None:
                occ += 1
        ao = 1.0 - occ / float(N)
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
            cav = clamp((avg - p).dot(n) / max(ml, 1e-4) * 5.0, -1.0, 1.0)
        h = clamp(p.z / zmax)
        val = 0.30 + 0.70 * (ao ** 1.3)
        val *= 0.78 + 0.14 * (n.z * 0.5 + 0.5) + 0.12 * h
        val *= 1.0 + 0.3 * max(-cav, 0.0) - 0.4 * max(cav, 0.0)
        m1 = noise.fractal(p * 3.5 + off, 0.5, 2.0, 3)
        m2 = noise.noise(p * 14.0 + off)
        m3 = noise.noise(p * 1.3 + off * 2.0)
        val *= 1.12 * (1.0 + contrast * (0.22 * m1 + 0.12 * m2))
        val = 1.0 - amp * (1.0 - val)
        k = m3 * 2.0
        flat += [clamp(val * (1.0 + tint[0] * k + zt[0] * (h - 0.5))), clamp(val * (1.0 + tint[1] * k + zt[1] * (h - 0.5))), clamp(val * (1.0 + tint[2] * k + zt[2] * (h - 0.5))), 1.0]
    bm.free()
    for a in list(me.color_attributes):
        me.color_attributes.remove(a)
    ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
    ca.data.foreach_set("color", flat)
    me.color_attributes.active_color = ca
    me.update()


def finish(name, x, body, tint=(0.0, 0.0, 0.0), seed=0.0, contrast=1.0, fscale=1.0, zt=(0.0, 0.0, 0.0), sharp=55):
    old = bpy.data.objects.get(name)
    if old is not None:
        om = old.data
        bpy.data.objects.remove(old, do_unlink=True)
        if om is not None and om.users == 0:
            bpy.data.meshes.remove(om)
    ob = join([body] + DET)
    me = ob.data
    # Bereinigung: degenerierte Flaechen, lose Geometrie
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(me)
    bm.free()
    me.validate()
    if fscale != 1.0:
        me.transform(Matrix.Scale(fscale, 4))
    xs = [v.co.x for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    me.transform(Matrix.Translation((-(min(xs) + max(xs)) / 2, 0, -min(zs))))
    me.update()
    ob.name = name
    me.name = name
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    COL.objects.link(ob)
    ob.location = (x, 8, 0)
    ob.rotation_euler = (0, 0, 0)
    ob.scale = (1, 1, 1)
    paint(ob, tint, seed, contrast, zt)
    sel(ob)
    bpy.ops.object.shade_smooth_by_angle(angle=R(sharp))
    xs = [v.co.x for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    return {"tris": tris(ob), "dims": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2), round(max(zs) - min(zs), 2)], "mats": len(me.materials), "verts": len(me.vertices)}


def dark_mat():
    return mat("MAT_E2_Dark", (0.03, 0.03, 0.03), 0.7, vc=0.0)


def eye(c, r, x, z, size, glow, dark, spin=0.0, sock=1.5, sink=0.4):
    """Tiefe dunkle Augenhoehle + leuchtendes Auge davor."""
    spot(c, r, front_d(c, r, x, z), (size[0] * sock, size[1] * sock, size[2] * 1.6), dark, spin=spin, sink=0.75, seg=10)
    spot(c, r, front_d(c, r, x, z), size, glow, spin=spin, sink=sink, seg=10)


# ---------------------------------------------------------------- Ebene-2-Helfer
def M():
    return {
        "bone": mat("MAT_E2_Bone", (0.68, 0.57, 0.34), 0.45),
        "ivory": mat("MAT_E2_Ivory", (0.86, 0.8, 0.62), 0.4),
        "steel": mat("MAT_E2_Steel", (0.28, 0.38, 0.52), 0.38, metal=0.5, vc=0.9),
        "iron": mat("MAT_E2_Iron", (0.26, 0.26, 0.3), 0.5, metal=0.6, vc=0.9),
        "rust": mat("MAT_E2_Rust", (0.55, 0.28, 0.12), 0.65, metal=0.3),
        "trim": mat("MAT_E2_Trim", (0.7, 0.52, 0.16), 0.35, metal=0.7, vc=0.8),
        "moss": mat("MAT_E2_Moss", (0.26, 0.46, 0.1), 0.9),
        "glow": mat("MAT_E2_Soul", (0.1, 0.95, 0.78), 0.3, emit=2.6),
        "core": mat("MAT_E2_Core", (0.65, 1.0, 0.95), 0.3, emit=3.4),
        "dark": dark_mat(),
    }


def qpt(a, b, c, t):
    a, b, c = Vector(a), Vector(b), Vector(c)
    return a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t


def aim(d):
    return Vector((0, 0, 1)).rotation_difference(Vector(d).normalized()).to_euler()


def ring_on(p1, p2, rs, m, ts, rng, grow=0.025, th=0.04, wob=0.12, verts=18):
    """Fluessige Binden-Ringe um eine Roehre p1 -> p2 (Radien rs)."""
    a, b = Vector(p1), Vector(p2)
    d = b - a
    for t in ts:
        r = prof(rs, t) + grow
        dd = d.normalized() + Vector((rng.uniform(-wob, wob), rng.uniform(-wob, wob), rng.uniform(-wob, wob)))
        part("cyl", a + d * t, (r, r, th), m, rot=aim(dd), verts=verts)


def ring_tube(c, rad, thick, m, plane="xy", n=20, body=False):
    pts = []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        if plane == "xy":
            pts.append((c[0] + rad * math.cos(a), c[1] + rad * math.sin(a), c[2]))
        else:
            pts.append((c[0] + rad * math.cos(a), c[1], c[2] + rad * math.sin(a)))
    return tube(pts, [thick] * len(pts), m, verts=8, body=body)


def sheet(la, lb, m, th=0.03, flip=False):
    """Membran-Streifen zwischen zwei Polylinien (gleich lang), mit Solidify."""
    bm = bmesh.new()
    va = [bm.verts.new(p) for p in la]
    vb = [bm.verts.new(p) for p in lb]
    for i in range(len(la) - 1):
        q = (va[i], va[i + 1], vb[i + 1], vb[i])
        if flip:
            q = q[::-1]
        try:
            bm.faces.new(q)
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    ob = mk(bm, m)
    md = add_mod(ob, "SOLIDIFY")
    md.thickness = th
    apply_last(ob, md)
    return ob


def claws(base, dirv, n, spread, length, rad, m, curl=0.12):
    """n gebogene Krallen/Zehen ab base in Richtung dirv, entlang x gefaechert."""
    d = Vector(dirv).normalized()
    for k in range(n):
        o = (k - (n - 1) / 2.0) * spread
        p1 = Vector(base) + Vector((o, 0, 0))
        curve3(p1, p1 + d * length * 0.55, p1 + d * length + Vector((o * 0.3, 0, -curl)), [rad, rad * 0.8, 0.0], m, n=6, verts=8)


def group(voxel, target, disp, sm=2, sm2=1):
    """Zweiter/weiterer Koerper aus den bisherigen BODY-Teilen (eigenes Material); landet in DET."""
    bo = make_body(voxel, target, disp=disp, sm=sm, sm2=sm2)
    BODY.clear()
    return bo


# ---------------------------------------------------------------- 1 Skelettkrieger
def build_skelett():
    begin()
    k = M()
    g, d, steel, rust, iv, iron = k["glow"], k["dark"], k["steel"], k["rust"], k["ivory"], k["iron"]
    b = mat("MAT_E2_SkBone", (0.66, 0.54, 0.32), 0.45)
    cloth = mat("MAT_E2_SkCloth", (0.38, 0.14, 0.44), 0.9)
    sc, sr = (0, -0.05, 3.0), (0.42, 0.43, 0.44)
    seg((0, 0.12, 1.3), (0, 0.1, 2.6), [0.13, 0.11, 0.14], b, n=8, verts=12, body=True)
    seg((0, 0.1, 2.55), (0, -0.02, 2.8), [0.12, 0.11], b, n=3, verts=10, body=True)
    part("sphere", sc, sr, b, seg=24, body=True)
    part("sphere", (0, -0.24, 2.66), (0.26, 0.24, 0.11), b, seg=16, body=True)
    for i, w in enumerate((0.42, 0.48, 0.5, 0.46, 0.4)):
        z = 1.62 + i * 0.2
        for s in (-1, 1):
            curve3((0, 0.12, z), (s * w * 1.6, 0.0, z + 0.03), (s * 0.1, -0.34, z - 0.06), [0.08, 0.075, 0.065], b, n=8, verts=10, body=True)
    seg((0, -0.34, 1.5), (0, -0.37, 2.45), [0.09, 0.11, 0.08], b, n=5, verts=10, body=True)
    seg((-0.6, -0.02, 2.55), (0.6, -0.02, 2.55), [0.085, 0.085], b, n=5, bend=(0, -0.08, 0.05), verts=10, body=True)
    part("sphere", (0, 0.08, 1.2), (0.42, 0.3, 0.22), b, seg=16, body=True)
    for s in (-1, 1):
        part("sphere", (s * 0.28, 0.08, 1.2), (0.2, 0.2, 0.22), b, seg=12, body=True)
        seg((s * 0.26, 0.08, 1.15), (s * 0.28, -0.04, 0.62), [0.16, 0.13, 0.115], b, n=6, verts=12, body=True)
        part("sphere", (s * 0.28, -0.06, 0.62), (0.15, 0.15, 0.15), b, seg=12, body=True)
        seg((s * 0.28, -0.06, 0.62), (s * 0.27, 0.0, 0.14), [0.115, 0.1, 0.105], b, n=6, verts=12, body=True)
        part("sphere", (s * 0.27, -0.16, 0.1), (0.16, 0.32, 0.1), b, seg=12, body=True)
        part("sphere", (s * 0.62, 0.0, 2.5), (0.2, 0.2, 0.2), b, seg=12, body=True)
    seg((0.62, 0.0, 2.5), (0.82, -0.12, 1.9), [0.13, 0.105], b, n=6, verts=12, body=True)
    part("sphere", (0.82, -0.12, 1.9), (0.12, 0.12, 0.12), b, seg=10, body=True)
    seg((0.82, -0.12, 1.9), (0.74, -0.5, 2.0), [0.105, 0.09], b, n=6, verts=12, body=True)
    part("sphere", (0.74, -0.55, 2.0), (0.13, 0.14, 0.13), b, seg=10, body=True)
    seg((-0.62, 0.0, 2.5), (-0.84, -0.12, 1.9), [0.13, 0.105], b, n=6, verts=12, body=True)
    part("sphere", (-0.84, -0.12, 1.9), (0.12, 0.12, 0.12), b, seg=10, body=True)
    seg((-0.84, -0.12, 1.9), (-0.92, -0.42, 2.0), [0.105, 0.09], b, n=6, verts=12, body=True)
    part("sphere", (-0.92, -0.45, 2.0), (0.13, 0.14, 0.13), b, seg=10, body=True)
    bo = make_body(0.027, 10500, disp=[("CLOUDS", 0.3, 0.02)], sm=2, sm2=1)
    # Seelenfeuer im Brustkorb
    part("sphere", (0, -0.02, 1.95), (0.14, 0.12, 0.17), g, seg=12)
    part("sphere", (0, -0.02, 1.62), (0.1, 0.09, 0.11), g, seg=10)
    # Schaedel: Augen, Nase, Zaehne, Helm
    for s in (-1, 1):
        eye(sc, sr, s * 0.15, 3.0, (0.095, 0.07, 0.07), g, d, spin=-0.15 * s, sock=1.4)
    spot(sc, sr, front_d(sc, sr, 0, 2.82), (0.05, 0.04, 0.08), d, sink=0.7, seg=8)
    for i in range(7):
        x = (i - 3) * 0.06
        p, _ = surf(sc, sr, front_d(sc, sr, x, 2.72))
        seg((p.x, p.y + 0.01, p.z + 0.02), (p.x, p.y - 0.01, p.z - 0.1), [0.03, 0.0], iv, n=3, verts=6)
    for i in range(7):
        x = (i - 3) * 0.055
        y = -0.24 - 0.24 * math.sqrt(max(0.0, 1 - (x / 0.26) ** 2))
        seg((x, y + 0.02, 2.67), (x, y - 0.01, 2.8), [0.03, 0.0], iv, n=3, verts=6)
    dome((0, -0.05, 3.1), (0.47, 0.48, 0.34), steel, seg=18)
    part("cyl", (0, -0.05, 3.1), (0.49, 0.5, 0.035), rust, verts=24)
    part("cube", (0, -0.5, 2.92), (0.03, 0.025, 0.15), steel, bevel=0.012)
    part("cube", (0, -0.2, 3.5), (0.03, 0.2, 0.08), rust, bevel=0.015)
    # Schwert (rechts), Schild (links)
    part("cube", (0.74, -0.58, 2.8), (0.07, 0.03, 0.78), steel, rot=(0, R(-5), 0), bevel=0.015)
    part("cube", (0.73, -0.62, 2.8), (0.016, 0.008, 0.6), g, rot=(0, R(-5), 0), bevel=0.0)
    part("cube", (0.74, -0.58, 2.02), (0.28, 0.045, 0.05), rust, bevel=0.015)
    part("sphere", (0.74, -0.58, 1.76), (0.08, 0.08, 0.08), rust, seg=10)
    part("cyl", (-1.0, -0.6, 2.0), (0.58, 0.58, 0.07), rust, rot=(R(90), 0, R(8)), verts=28)
    part("cyl", (-1.0, -0.66, 2.0), (0.48, 0.48, 0.05), steel, rot=(R(90), 0, R(8)), verts=28)
    part("sphere", (-1.0, -0.76, 2.0), (0.16, 0.12, 0.16), iron, seg=14)
    part("sphere", (-1.0, -0.82, 2.0), (0.06, 0.05, 0.06), g, seg=8)
    for a in range(6):
        ang = a * math.pi / 3
        part("sphere", (-1.0 + 0.36 * math.cos(ang), -0.71, 2.0 + 0.36 * math.sin(ang)), (0.045, 0.04, 0.045), trim_of(k), seg=8)
    # Pauldron, Guertel, Brustplatte, Umhang
    dome((-0.66, 0.0, 2.5), (0.36, 0.3, 0.22), steel, rot=(0, R(-18), 0), seg=16)
    part("cyl", (-0.66, 0.0, 2.5), (0.37, 0.31, 0.03), rust, rot=(0, R(-18), 0), verts=20)
    part("cyl", (0, 0.08, 1.4), (0.46, 0.34, 0.07), iron, verts=22)
    part("cube", (0, -0.28, 1.4), (0.1, 0.03, 0.09), rust, bevel=0.015)
    part("cube", (0, -0.46, 1.62), (0.3, 0.04, 0.17), steel, rot=(R(6), 0, 0), bevel=0.04, bseg=3)
    part("cube", (0, 0.42, 1.9), (0.5, 0.03, 0.78), cloth, rot=(R(-6), 0, 0), bevel=0.01)
    for xx in (-0.35, 0.0, 0.35):
        seg((xx, 0.44, 1.2), (xx, 0.5, 0.65), [0.1, 0.0], cloth, n=4, verts=6)
    part("cube", (0, -0.34, 1.0), (0.17, 0.03, 0.3), cloth, rot=(R(6), 0, R(3)), bevel=0.01)
    return finish("SM_Monster_Skelett", -10.5, bo, tint=(-0.03, 0.03, -0.05), seed=11.0, contrast=1.0)


def trim_of(k):
    return k["trim"]


# ---------------------------------------------------------------- 2 Knochenhund
def build_hund():
    begin()
    k = M()
    g, d, iron, iv = k["glow"], k["dark"], k["iron"], k["ivory"]
    skin = mat("MAT_E2_HoundHide", (0.46, 0.2, 0.15), 0.5)
    b = mat("MAT_E2_HoundBone", (0.7, 0.6, 0.4), 0.45)
    tc, tr = (0, 0.05, 1.25), (0.5, 0.8, 0.5)
    hc, hr = (0, -1.25, 1.85), (0.34, 0.4, 0.32)
    # Gruppe 1: Haut (Rumpf, Hals, Kopf, obere Beine)
    part("sphere", tc, tr, skin, seg=22, body=True)
    part("sphere", (0, -0.5, 1.3), (0.46, 0.45, 0.5), skin, seg=18, body=True)
    part("sphere", (0, 0.6, 1.2), (0.42, 0.4, 0.42), skin, seg=16, body=True)
    seg((0, -0.7, 1.35), (0, -1.1, 1.78), [0.31, 0.28, 0.28], skin, n=6, verts=14, body=True)
    part("sphere", hc, hr, skin, seg=22, body=True)
    part("sphere", (0, -1.62, 1.72), (0.21, 0.32, 0.16), skin, seg=16, body=True)
    for s in (-1, 1):
        part("sphere", (s * 0.38, -0.55, 1.15), (0.24, 0.3, 0.3), skin, seg=12, body=True)
        seg((s * 0.37, -0.55, 1.1), (s * 0.37, -0.5, 0.6), [0.2, 0.15, 0.13], skin, n=6, verts=12, body=True)
        part("sphere", (s * 0.4, 0.65, 1.0), (0.27, 0.35, 0.35), skin, seg=14, body=True)
        seg((s * 0.4, 0.62, 0.95), (s * 0.38, 0.85, 0.5), [0.18, 0.13, 0.115], skin, n=6, verts=12, body=True)
    bo = group(0.03, 6500, [("CLOUDS", 0.3, 0.02)], sm=3, sm2=2)
    # Gruppe 2: Knochen (Unterschenkel, Pfoten, Schwanz)
    for s in (-1, 1):
        seg((s * 0.37, -0.5, 0.62), (s * 0.34, -0.62, 0.12), [0.115, 0.095, 0.1], b, n=6, verts=10, body=True)
        part("sphere", (s * 0.37, -0.5, 0.62), (0.14, 0.14, 0.14), b, seg=10, body=True)
        part("sphere", (s * 0.34, -0.74, 0.08), (0.16, 0.28, 0.09), b, seg=12, body=True)
        seg((s * 0.38, 0.85, 0.5), (s * 0.36, 0.98, 0.14), [0.115, 0.095, 0.1], b, n=6, verts=10, body=True)
        part("sphere", (s * 0.38, 0.85, 0.5), (0.14, 0.14, 0.14), b, seg=10, body=True)
        part("sphere", (s * 0.36, 0.9, 0.08), (0.16, 0.28, 0.09), b, seg=12, body=True)
    curve3((0, 0.9, 1.2), (0, 1.9, 1.4), (0, 2.2, 0.7), [0.14, 0.1, 0.04], b, n=10, verts=10, body=True)
    bo2 = group(0.03, 4200, [("CLOUDS", 0.3, 0.015)], sm=2, sm2=1)
    DET.append(bo2)
    # Rippen (Knochen ueber der Haut)
    for y in (-0.45, -0.22, 0.01, 0.24, 0.47):
        f = math.sqrt(max(0.05, 1 - ((y - 0.05) / 0.8) ** 2))
        for s in (-1, 1):
            pts = [(s * math.cos(math.radians(a)) * (tr[0] * f + 0.03), y, 1.25 + math.sin(math.radians(a)) * (tr[2] * f + 0.03)) for a in (50, 25, 0, -25, -50, -70)]
            tube(pts, [0.065, 0.065, 0.065, 0.06, 0.055, 0.04], b, verts=8)
    # Rueckendornen
    for i in range(7):
        y = -0.55 + i * 0.22
        f = math.sqrt(max(0.05, 1 - ((y - 0.05) / 0.8) ** 2))
        z = 1.25 + 0.5 * f - 0.03
        seg((0, y, z), (0, y + 0.06, z + 0.3 - 0.02 * i), [0.09, 0.0], b, n=3, verts=8)
    # Gesicht
    for s in (-1, 1):
        eye(hc, hr, s * 0.15, 1.95, (0.085, 0.07, 0.07), g, d, spin=-0.2 * s, sock=1.4)
        seg((s * 0.2, -1.2, 2.05), (s * 0.32, -1.1, 2.62), [0.13, 0.0], skin, n=4, verts=10)
        for i in range(4):
            y = -1.78 - i * 0.07
            seg((s * 0.1, y, 1.58), (s * 0.1, y, 1.43), [0.035, 0.0], iv, n=3, verts=6)
            seg((s * 0.09, y, 1.62), (s * 0.09, y, 1.75), [0.03, 0.0], iv, n=3, verts=6)
    part("sphere", (0, -1.6, 1.46), (0.19, 0.34, 0.08), b, seg=12)
    part("sphere", (0, -1.2, 2.13), (0.2, 0.26, 0.1), b, seg=12)
    part("sphere", (0, -1.93, 1.78), (0.06, 0.05, 0.05), d, seg=8)
    # Halsband, Seelenfeuer-Riss
    part("cyl", (0, -0.93, 1.55), (0.34, 0.34, 0.06), iron, rot=(R(45), 0, 0), verts=18)
    part("sphere", (0, -1.1, 1.38), (0.07, 0.04, 0.09), g, seg=8)
    spot(tc, tr, (0.9, 0.0, 0.25), (0.1, 0.24, 0.05), g, sink=0.4, seg=10)
    spot(tc, tr, (-0.9, 0.2, 0.3), (0.08, 0.18, 0.05), g, sink=0.4, seg=10)
    return finish("SM_Monster_Knochenhund", -7.5, bo, tint=(0.03, 0.0, -0.03), seed=12.0, contrast=1.0, fscale=1.2)


# ---------------------------------------------------------------- 3 Mumie
def build_mumie():
    begin()
    k = M()
    g, d, moss, iv = k["glow"], k["dark"], k["moss"], k["ivory"]
    wrap = mat("MAT_E2_Wrap", (0.78, 0.66, 0.4), 0.8)
    cl = mat("MAT_E2_MummyCloth", (0.36, 0.3, 0.14), 0.85)
    bd = mat("MAT_E2_MummyBone", (0.68, 0.58, 0.38), 0.5)
    base = mat("MAT_E2_MummyBase", (0.42, 0.44, 0.2), 0.85)
    rng = random.Random(21)
    tc, tr = (0, 0.05, 2.0), (0.72, 0.52, 0.9)
    hc, hr = (0, -0.2, 3.2), (0.32, 0.34, 0.38)
    part("sphere", tc, tr, base, seg=24, body=True)
    part("sphere", (0, 0.05, 1.3), (0.62, 0.46, 0.4), base, seg=20, body=True)
    part("sphere", (0, 0.2, 2.45), (0.45, 0.4, 0.4), base, seg=16, body=True)
    part("sphere", hc, hr, base, seg=22, body=True)
    seg((0, 0.0, 2.6), (0, -0.12, 2.95), [0.22, 0.2, 0.2], base, n=4, verts=12, body=True)
    legs, arms = [], []
    for s in (-1, 1):
        seg((s * 0.35, 0.0, 1.2), (s * 0.4, -0.05, 0.15), [0.36, 0.3, 0.26], base, n=6, verts=14, body=True)
        part("sphere", (s * 0.4, -0.22, 0.12), (0.26, 0.42, 0.14), base, seg=14, body=True)
        part("sphere", (s * 0.88, 0.0, 2.55), (0.3, 0.3, 0.28), base, seg=14, body=True)
        seg((s * 0.9, 0.0, 2.55), (s * 0.97, -0.5, 2.2), [0.24, 0.2, 0.18], base, n=6, verts=12, body=True)
        seg((s * 0.97, -0.5, 2.2), (s * 0.78, -1.2, 2.35), [0.18, 0.16, 0.14], base, n=6, verts=12, body=True)
        part("sphere", (s * 0.76, -1.3, 2.35), (0.16, 0.2, 0.14), base, seg=12, body=True)
    bo = make_body(0.035, 6000, disp=[("CLOUDS", 0.4, 0.06), ("CLOUDS", 0.13, 0.012)], sm=3, sm2=2)
    # Binden: Ringe an Torso, Beinen, Armen, Kopf
    for z in [1.0 + 0.125 * i for i in range(15)]:
        dd = (z - 2.0) / 0.9
        if abs(dd) < 0.93:
            f = math.sqrt(1 - dd * dd)
            part("cyl", (0, 0.05, z), (tr[0] * f + 0.03, tr[1] * f + 0.03, 0.045), wrap, rot=(rng.uniform(-0.12, 0.12), rng.uniform(-0.12, 0.12), 0), verts=16)
    for z in (1.0, 1.15, 1.3, 1.45):
        part("cyl", (0, 0.05, z), (0.62, 0.46, 0.04), wrap, rot=(rng.uniform(-0.1, 0.1), rng.uniform(-0.1, 0.1), 0), verts=16)
    for z in [3.0 + 0.1 * i for i in range(6)]:
        dd = (z - 3.2) / 0.38
        if abs(dd) < 0.95 and abs(z - 3.27) > 0.07:
            f = math.sqrt(1 - dd * dd)
            part("cyl", (0, -0.2, z), (hr[0] * f + 0.025, hr[1] * f + 0.025, 0.04), wrap, rot=(rng.uniform(-0.15, 0.15), rng.uniform(-0.15, 0.15), 0), verts=18)
    for s in (-1, 1):
        ring_on((s * 0.35, 0.0, 1.2), (s * 0.4, -0.05, 0.15), [0.36, 0.3, 0.26], wrap, [0.08 + 0.1 * i for i in range(9)], rng, grow=0.03)
        ring_on((s * 0.9, 0.0, 2.55), (s * 0.97, -0.5, 2.2), [0.24, 0.2, 0.18], wrap, [0.1 + 0.15 * i for i in range(6)], rng, grow=0.025)
        ring_on((s * 0.97, -0.5, 2.2), (s * 0.78, -1.2, 2.35), [0.18, 0.16, 0.14], wrap, [0.1 + 0.15 * i for i in range(6)], rng, grow=0.025)
        # Knochenhand mit Fingern
        for kk in range(3):
            x0 = s * 0.76 + (kk - 1) * 0.08
            curve3((x0, -1.38, 2.36), (x0, -1.6, 2.38), (x0 + (kk - 1) * 0.03, -1.82, 2.2), [0.065, 0.055, 0.0], bd, n=6, verts=8)
        curve3((s * 0.9, -1.3, 2.36), (s * 1.0, -1.5, 2.34), (s * 1.0, -1.65, 2.2), [0.065, 0.055, 0.0], bd, n=6, verts=8)
        # lose Streifen
        for t in (0.2, 0.55):
            p = Vector((s * 0.9, 0.0, 2.55)) * (1 - t) + Vector((s * 0.97, -0.5, 2.2)) * t + Vector((s * 0.1, 0, -0.18))
            curve3(p, p + Vector((s * 0.1, 0.05, -0.3)), p + Vector((s * 0.12, 0.0, -0.75 - t * 0.3)), [0.05, 0.04, 0.0], wrap, n=7, verts=6)
        part("cube", (s * 0.3, -0.42, 1.12), (0.16, 0.02, 0.38), wrap, rot=(R(6), 0, R(s * 6)), bevel=0.01)
    # Gesicht: dunkle Schlitze, Glimmen, Mund
    for s in (-1, 1):
        eye(hc, hr, s * 0.13, 3.27, (0.075, 0.05, 0.05), g, d, spin=-0.1 * s, sock=1.5)
    spot(hc, hr, front_d(hc, hr, 0, 3.0), (0.13, 0.03, 0.04), d, sink=0.7, seg=8)
    part("cube", (0, -0.5, 3.12), (0.3, 0.02, 0.025), wrap, rot=(R(-8), 0, R(10)), bevel=0.01)
    # Amulett, Brustriss, Gurt
    spot(tc, tr, front_d(tc, tr, 0, 2.3), (0.22, 0.08, 0.22), bd, sink=0.3, seg=14)
    spot(tc, tr, front_d(tc, tr, 0, 2.3), (0.12, 0.06, 0.15), g, sink=0.3, seg=12)
    spot(tc, tr, front_d(tc, tr, 0.2, 1.5), (0.2, 0.08, 0.22), d, sink=0.8, seg=10)
    for z in (1.42, 1.5, 1.58):
        spot(tc, tr, front_d(tc, tr, 0.2, z), (0.17, 0.035, 0.02), bd, sink=0.2, seg=8)
    part("cyl", (0, 0.05, 1.18), (0.64, 0.48, 0.05), cl, verts=22)
    scatter(tc, tr, 9, 0.16, 0.28, moss, rng, zmin=0.1, flat=0.35, kind="ico", seg=8, sink=0.5)
    scatter(hc, hr, 2, 0.1, 0.15, moss, rng, zmin=0.5, flat=0.35, kind="ico", seg=8, sink=0.5)
    return finish("SM_Monster_Mumie", -4.5, bo, tint=(0.03, 0.04, -0.05), seed=13.0, contrast=0.9)


# ---------------------------------------------------------------- 4 Gruftspinne
def build_spinne():
    begin()
    k = M()
    g, d, moss, iv = k["glow"], k["dark"], k["moss"], k["ivory"]
    ch = mat("MAT_E2_Chitin", (0.26, 0.13, 0.38), 0.32, metal=0.1)
    horn = mat("MAT_E2_SpHorn", (0.62, 0.5, 0.66), 0.42)
    rng = random.Random(31)
    ac, ar = (0, 1.05, 1.05), (0.95, 1.2, 0.9)
    cc, cr = (0, -0.4, 1.0), (0.62, 0.66, 0.46)
    part("sphere", ac, ar, ch, seg=26, body=True)
    part("sphere", cc, cr, ch, seg=22, body=True)
    part("sphere", (0, 0.3, 1.0), (0.5, 0.5, 0.36), ch, seg=14, body=True)
    yb = (-0.55, -0.2, 0.15, 0.5)
    dyk = (-0.7, -0.3, 0.25, 0.8)
    dyt = (-1.4, -0.9, 0.8, 1.6)
    kx = (1.3, 1.6, 1.6, 1.4)
    tx = (1.9, 2.4, 2.4, 2.1)
    for s in (-1, 1):
        for i in range(4):
            base = (s * 0.45, yb[i], 1.0)
            knee = (s * kx[i], yb[i] + dyk[i], 1.7)
            tip = (s * tx[i], yb[i] + dyt[i], 0.05)
            seg(base, knee, [0.22, 0.19, 0.15], ch, n=6, verts=12, body=True)
            part("sphere", knee, (0.19, 0.19, 0.19), ch, seg=10, body=True)
            seg(knee, tip, [0.16, 0.12, 0.09, 0.07], ch, n=8, verts=10, body=True)
        part("sphere", (s * 0.16, -0.95, 0.9), (0.15, 0.17, 0.15), ch, seg=12, body=True)
        seg((s * 0.3, -0.85, 0.95), (s * 0.4, -1.3, 0.6), [0.1, 0.08, 0.07], ch, n=5, verts=10, body=True)
    bo = make_body(0.033, 10500, disp=[("CLOUDS", 0.5, 0.05), ("CLOUDS", 0.14, 0.01)], sm=3, sm2=2)
    # Giftzaehne, Augen
    for s in (-1, 1):
        curve3((s * 0.14, -0.98, 0.85), (s * 0.24, -1.3, 0.65), (s * 0.1, -1.25, 0.15), [0.13, 0.1, 0.0], iv, n=8, verts=10)
        eye(cc, cr, s * 0.2, 1.14, (0.1, 0.085, 0.07), g, d, sock=1.35)
        eye(cc, cr, s * 0.36, 1.04, (0.07, 0.06, 0.06), g, d, sock=1.35)
        spot(cc, cr, front_d(cc, cr, s * 0.1, 1.26), (0.05, 0.045, 0.045), g, sink=0.4, seg=8)
        # Knie-Kappen
        for i in range(4):
            kn = Vector((s * kx[i], yb[i] + dyk[i], 1.7))
            part("sphere", kn + Vector((0, 0, 0.1)), (0.14, 0.14, 0.12), horn, seg=8)
    # Leuchtende Runen und Hoernerstacheln auf dem Hinterleib
    for j in range(4):
        dy = -0.7 + j * 0.5
        f2 = math.sqrt(max(0.05, 1 - (dy / 1.2) ** 2))
        spot(ac, ar, (0, dy, 0.95 * f2 + 0.1), (0.14, 0.2, 0.06), g, sink=0.4, seg=8)
        for s in (-1, 1):
            spot(ac, ar, (s * 0.8 * f2, dy + 0.1, 0.5), (0.08, 0.16, 0.05), g, sink=0.4, seg=8)
    for i in range(5):
        p, n = surf(ac, ar, (0, 0.2 + 0.4 * i, 1.0 - 0.05 * i))
        seg(p - n * 0.08, p + n * (0.38 - 0.04 * i) + Vector((0, 0.08, 0)), [0.13, 0.0], horn, n=4, verts=8)
    scatter(ac, ar, 4, 0.22, 0.34, moss, rng, zmin=0.5, flat=0.3, kind="ico", seg=8, sink=0.5)
    scatter(cc, cr, 2, 0.12, 0.18, moss, rng, zmin=0.6, flat=0.3, kind="ico", seg=8, sink=0.5)
    return finish("SM_Monster_Gruftspinne", -1.5, bo, tint=(0.04, -0.02, 0.05), seed=14.0, contrast=1.0)


# ---------------------------------------------------------------- 5 Irrlicht: kompakte Seelenflamme mit Gesicht
def build_irrlicht():
    begin()
    k = M()
    core, d = k["core"], k["dark"]
    gh = mat("MAT_E2_Wisp", (0.1, 0.55, 0.56), 0.28, emit=0.8, ecol=(0.08, 0.95, 0.8), vc=0.75)
    part("sphere", (0, 0, 1.3), (0.82, 0.72, 0.95), gh, seg=24, body=True)
    seg((0, 0.05, 1.5), (0, 0.4, 0.08), [0.6, 0.42, 0.22, 0.1], gh, n=9, bend=(0, 0.15, 0), verts=18, body=True)
    curve3((0, 0.05, 1.95), (0.0, 0.0, 2.9), (0.08, 0.3, 3.8), [0.5, 0.33, 0.0], gh, n=10, verts=16, body=True)
    for s in (-1, 1):
        curve3((s * 0.38, 0.1, 1.95), (s * 0.9, 0.1, 2.6), (s * 0.85, 0.3, 3.35), [0.3, 0.21, 0.0], gh, n=9, verts=14, body=True)
        seg((s * 0.66, -0.1, 1.4), (s * 1.15, -0.3, 1.2), [0.26, 0.21], gh, n=6, bend=(0, 0, -0.15), verts=14, body=True)
        part("sphere", (s * 1.22, -0.32, 1.12), (0.24, 0.22, 0.24), gh, seg=12, body=True)
        for kk in range(3):
            x0 = s * (1.2 + (kk - 1) * 0.12)
            curve3((x0, -0.32, 1.0), (x0 + s * 0.04, -0.34, 0.75), (x0 + s * 0.1, -0.34, 0.5), [0.1, 0.07, 0.0], gh, n=5, verts=8, body=True)
    curve3((0, 0.45, 1.8), (0, 0.95, 2.5), (0, 1.0, 3.15), [0.3, 0.2, 0.0], gh, n=8, verts=14, body=True)
    bo = make_body(0.034, 9500, disp=[("CLOUDS", 0.35, 0.03)], sm=4, sm2=3)
    cc, cr = (0, 0, 1.3), (0.82, 0.72, 0.95)
    # Gesicht: dunkle Maske, helle Augen, zackiges Grinsen
    spot(cc, cr, front_d(cc, cr, 0, 1.45), (0.5, 0.36, 0.07), d, sink=0.5, seg=14)
    for s in (-1, 1):
        spot(cc, cr, front_d(cc, cr, s * 0.2, 1.52), (0.13, 0.19, 0.1), core, spin=-0.3 * s, sink=0.1, seg=10)
    spot(cc, cr, front_d(cc, cr, 0, 1.0), (0.3, 0.12, 0.06), d, sink=0.5, seg=10)
    for i in range(5):
        x = (i - 2) * 0.1
        p, _ = surf(cc, cr, front_d(cc, cr, x, 1.1))
        seg((p.x, p.y - 0.03, p.z + 0.02), (p.x, p.y - 0.04, p.z - 0.12), [0.04, 0.0], core, n=3, verts=6)
    return finish("SM_Monster_Irrlicht", 1.5, bo, tint=(-0.03, 0.02, 0.0), seed=15.0, contrast=0.8)


# ---------------------------------------------------------------- 6 Ghul
def build_ghul():
    begin()
    k = M()
    g, d, moss, b = k["glow"], k["dark"], k["moss"], k["ivory"]
    sk = mat("MAT_E2_Ghoul", (0.4, 0.55, 0.34), 0.42)
    cl = mat("MAT_E2_GhoulRags", (0.34, 0.2, 0.3), 0.85)
    bd = mat("MAT_E2_GhoulBone", (0.62, 0.55, 0.38), 0.5)
    rng = random.Random(41)
    cc, cr = (0, -0.05, 1.95), (0.62, 0.5, 0.55)
    hc, hr = (0, -0.62, 2.2), (0.36, 0.4, 0.3)
    jc, jr = (0, -0.8, 1.68), (0.27, 0.3, 0.1)
    bc, brr = (0, 0.4, 2.2), (0.4, 0.35, 0.35)
    part("sphere", cc, cr, sk, seg=24, body=True)
    part("sphere", (0, 0.35, 1.5), (0.5, 0.45, 0.55), sk, seg=20, body=True)
    part("sphere", bc, brr, sk, seg=16, body=True)
    part("sphere", hc, hr, sk, seg=22, body=True)
    part("sphere", jc, jr, sk, seg=16, body=True)
    seg((0, -0.25, 2.0), (0, -0.5, 2.1), [0.25, 0.22], sk, n=4, verts=12, body=True)
    for s in (-1, 1):
        seg((s * 0.2, -0.4, 1.9), (s * 0.12, -0.72, 1.72), [0.09, 0.07], sk, n=4, verts=8, body=True)
        part("sphere", (s * 0.72, 0.0, 2.2), (0.26, 0.26, 0.26), sk, seg=14, body=True)
        seg((s * 0.72, 0.0, 2.2), (s * 0.95, -0.35, 1.4), [0.2, 0.15, 0.13], sk, n=6, verts=12, body=True)
        seg((s * 0.95, -0.35, 1.4), (s * 0.9, -0.75, 0.35), [0.13, 0.12, 0.11], sk, n=7, verts=12, body=True)
        part("sphere", (s * 0.9, -0.8, 0.25), (0.14, 0.2, 0.1), sk, seg=12, body=True)
        seg((s * 0.4, 0.35, 1.2), (s * 0.5, 0.05, 0.75), [0.26, 0.2, 0.17], sk, n=6, verts=12, body=True)
        seg((s * 0.5, 0.05, 0.75), (s * 0.45, -0.05, 0.1), [0.15, 0.13, 0.14], sk, n=6, verts=12, body=True)
        part("sphere", (s * 0.45, -0.2, 0.08), (0.18, 0.3, 0.1), sk, seg=12, body=True)
        spot(hc, hr, front_d(hc, hr, s * 0.16, 2.4), (0.15, 0.06, 0.05), sk, sink=0.1, seg=10, body=True)
    bo = make_body(0.03, 9000, disp=[("CLOUDS", 0.45, 0.06), ("CLOUDS", 0.13, 0.012)], sm=3, sm2=2)
    # Gesicht
    for s in (-1, 1):
        eye(hc, hr, s * 0.15, 2.3, (0.075, 0.05, 0.05), g, d, spin=-0.2 * s, sock=1.45)
        seg((s * 0.33, -0.55, 2.3), (s * 0.56, -0.45, 2.55), [0.07, 0.0], sk, n=4, verts=8)
        claws((s * 0.9 + 0.0, -0.85, 0.22), (0, -1, -0.15), 3, 0.11, 0.5, 0.07, b, curl=0.1)
        claws((s * 0.45, -0.38, 0.1), (0, -1, 0), 3, 0.11, 0.25, 0.055, bd, curl=0.03)
    spot(hc, hr, front_d(hc, hr, 0, 1.98), (0.26, 0.05, 0.07), d, sink=0.8, seg=10)
    for i in range(7):
        x = (i - 3) * 0.065
        p, _ = surf(hc, hr, front_d(hc, hr, x, 1.99))
        seg((p.x, p.y, p.z + 0.02), (p.x, p.y - 0.01, p.z - 0.11), [0.03, 0.0], b, n=3, verts=6)
    for i in range(7):
        x = (i - 3) * 0.06
        y = -0.8 - 0.25 * math.sqrt(max(0.0, 1 - (x / 0.27) ** 2))
        seg((x, y, 1.7), (x, y - 0.01, 1.84), [0.026, 0.0], b, n=3, verts=6)
    # Rippen, Rueckendornen, Fetzen
    for i in range(4):
        z = 1.6 + 0.15 * i
        for s in (-1, 1):
            spot(cc, cr, front_d(cc, cr, s * 0.22, z), (0.2, 0.04, 0.04), b, spin=s * 0.3, sink=0.2, seg=8)
    scatter(bc, brr, 8, 0.05, 0.08, bd, rng, zmin=0.1, flat=1.6, seg=8, sink=0.4)
    for i in range(5):
        p, n = surf(bc, brr, (0, 0.6 + 0.1 * i, 0.9 - 0.15 * i))
        seg(p - n * 0.05, p + n * 0.2 + Vector((0, 0.05, 0.05)), [0.06, 0.0], bd, n=3, verts=6)
    for xx in (-0.18, 0.0, 0.18):
        curve3((xx, -0.38, 1.25), (xx, -0.5, 1.0), (xx + xx * 0.2, -0.46, 0.68), [0.075, 0.065, 0.0], cl, n=6, verts=6)
    scatter(bc, brr, 3, 0.15, 0.22, moss, rng, zmin=0.3, flat=0.3, kind="ico", seg=8, sink=0.5)
    return finish("SM_Monster_Ghul", 4.5, bo, tint=(0.03, 0.04, -0.03), seed=16.0, contrast=0.9)


# ---------------------------------------------------------------- 7 Lich (Boss)
def build_lich():
    begin()
    k = M()
    g, g2, d, trim, iron = k["glow"], k["core"], k["dark"], k["trim"], k["iron"]
    robe = mat("MAT_E2_Robe", (0.26, 0.12, 0.38), 0.5)
    b = mat("MAT_E2_LichSkull", (0.84, 0.78, 0.6), 0.4)
    bd = mat("MAT_E2_LichBone", (0.5, 0.46, 0.4), 0.5)
    rng = random.Random(51)
    tc, tr = (0, 0, 2.9), (0.65, 0.48, 0.55)
    sc, sr = (0, -0.12, 3.68), (0.3, 0.33, 0.37)
    seg((0, 0.05, 0.0), (0, 0, 2.95), [1.05, 0.9, 0.7, 0.58, 0.5], robe, n=12, verts=30, body=True)
    part("sphere", tc, tr, robe, seg=22, body=True)
    part("sphere", (0, 0, 3.3), (0.5, 0.38, 0.2), robe, seg=18, body=True)
    for s in (-1, 1):
        part("sphere", (s * 0.75, 0, 3.1), (0.34, 0.3, 0.28), robe, seg=14, body=True)
        seg((s * 0.78, 0, 3.1), (s * 1.1, -0.45, 2.55), [0.3, 0.29, 0.31], robe, n=6, verts=14, body=True)
        seg((s * 1.1, -0.45, 2.55), (s * 0.97, -1.0, 2.7), [0.31, 0.33, 0.36], robe, n=5, verts=14, body=True)
    bo = make_body(0.035, 7000, disp=[("CLOUDS", 0.8, 0.1), ("VORONOI", 0.35, 0.03)], sm=4, sm2=2)
    # Schaedel, Kiefer, Hals, Augen
    seg((0, 0, 3.2), (0, -0.06, 3.42), [0.2, 0.18], b, n=3, verts=10)
    part("sphere", sc, sr, b, seg=24)
    part("sphere", (0, -0.26, 3.36), (0.2, 0.2, 0.1), b, seg=14)
    for s in (-1, 1):
        eye(sc, sr, s * 0.12, 3.72, (0.08, 0.06, 0.06), g, d, spin=-0.15 * s, sock=1.5)
    spot(sc, sr, front_d(sc, sr, 0, 3.55), (0.04, 0.03, 0.06), d, sink=0.7, seg=8)
    for i in range(7):
        x = (i - 3) * 0.045
        p, _ = surf(sc, sr, front_d(sc, sr, x, 3.5))
        seg((p.x, p.y, p.z + 0.01), (p.x, p.y - 0.01, p.z - 0.07), [0.022, 0.0], b, n=3, verts=6)
    # Krone, Geweih, Knochen-Halo
    ring_tube((0, -0.1, 3.93), 0.32, 0.04, trim, "xy", n=20)
    for i in range(9):
        a = (i + 0.5) * 2 * math.pi / 9
        x, y = 0.32 * math.cos(a), -0.1 + 0.34 * math.sin(a)
        seg((x, y, 3.93), (x * 1.1, y * 1.0 - 0.0, 4.2 + 0.1 * (i % 2)), [0.05, 0.0], trim, n=3, verts=6)
    part("sphere", (0, -0.43, 3.95), (0.05, 0.04, 0.07), g, seg=8)
    for s in (-1, 1):
        curve3((s * 0.2, -0.1, 3.95), (s * 0.85, -0.1, 4.1), (s * 0.95, -0.1, 4.85), [0.14, 0.1, 0.0], bd, n=9, verts=10)
        curve3((s * 0.62, -0.1, 4.12), (s * 0.95, -0.1, 4.3), (s * 1.3, -0.1, 4.5), [0.08, 0.06, 0.0], bd, n=6, verts=8)
    ring_tube((0, 0.55, 3.75), 0.8, 0.06, g, "xz", n=28)
    for i in range(10):
        a = i * math.pi / 5
        c_, s_ = math.cos(a), math.sin(a)
        seg((c_ * 0.8, 0.55, 3.75 + s_ * 0.8), (c_ * 1.35, 0.55, 3.75 + s_ * 1.35), [0.11, 0.0], bd, n=4, verts=8)
    # Haende: rechts Seelenfeuer-Kugel, links Stab mit Kristall
    for s in (-1, 1):
        hx = s * 0.97
        part("sphere", (hx, -1.1, 2.7), (0.12, 0.14, 0.09), b, seg=12)
        for kk in range(4):
            x0 = hx + (kk - 1.5) * 0.065
            curve3((x0, -1.18, 2.72), (x0, -1.4, 2.78), (x0, -1.58, 2.62), [0.05, 0.042, 0.0], b, n=6, verts=8)
        curve3((hx - s * 0.1, -1.1, 2.68), (hx - s * 0.2, -1.3, 2.7), (hx - s * 0.2, -1.4, 2.55), [0.05, 0.042, 0.0], b, n=5, verts=8)
        # Schulterdornen
        for kk in range(3):
            sx0 = s * (0.7 + 0.12 * kk)
            seg((sx0, 0.0, 3.3 - 0.07 * kk), (sx0 + s * 0.12, 0.0, 3.8 - 0.1 * kk), [0.09, 0.0], bd, n=4, verts=8)
    part("sphere", (0.97, -1.3, 3.15), (0.24, 0.24, 0.24), g2, seg=16)
    for i in range(5):
        a = i * 1.26
        curve3((0.97 + 0.15 * math.cos(a), -1.3, 3.2), (0.97 + 0.3 * math.cos(a), -1.3, 3.65), (0.97 + 0.12 * math.cos(a), -1.3, 3.95 + 0.12 * (i % 2)), [0.08, 0.05, 0.0], g, n=6, verts=8)
    seg((-0.97, -1.1, 0.0), (-0.97, -1.1, 4.6), [0.1, 0.09, 0.09], bd, n=4, verts=10)
    part("sphere", (-0.97, -1.1, 4.62), (0.2, 0.2, 0.22), b, seg=14)
    part("sphere", (-0.97, -1.1, 5.1), (0.14, 0.14, 0.3), g2, seg=14)
    for a in range(3):
        ang = a * 2.09
        curve3((-0.97, -1.1, 4.7), (-0.97 + 0.25 * math.cos(ang), -1.1 + 0.25 * math.sin(ang), 4.95), (-0.97 + 0.1 * math.cos(ang), -1.1 + 0.1 * math.sin(ang), 5.35), [0.045, 0.035, 0.0], bd, n=6, verts=6)
    # Phylakterium, Runen
    spot(tc, tr, front_d(tc, tr, 0, 2.8), (0.24, 0.08, 0.3), trim, kind="cube", sink=0.3, bevel=0.04)
    spot(tc, tr, front_d(tc, tr, 0, 2.8), (0.13, 0.12, 0.2), g2, sink=0.2, seg=12)
    for z, r0 in ((0.28, 1.0), (0.75, 0.96), (1.25, 0.88), (1.75, 0.78)):
        for j in range(7 if z > 0.5 else 9):
            a = (j - (3 if z > 0.5 else 4)) * (0.2 if z > 0.5 else 0.24)
            rr = r0
            px, py = rr * math.sin(a), 0.03 - rr * math.cos(a)
            part("cube", (px, py, z), (0.02, 0.012, 0.075), g, rot=(0, 0, a), bevel=0.0)
            if (j + int(z * 10)) % 2 == 0:
                part("cube", (px, py, z + 0.03), (0.055, 0.012, 0.016), g, rot=(0, 0, a), bevel=0.0)
    for s in (-1, 1):
        for kk in range(5):
            a = s * (0.5 + kk * 0.3) + 0.2
            px, py = 1.0 * math.sin(a), 0.03 - 1.0 * math.cos(a) * 0.95
            seg((px, py, 0.5), (px * 1.05, py * 1.05, 0.0), [0.1, 0.0], robe, n=4, verts=8)
    return finish("SM_Monster_Lich", 7.5, bo, tint=(-0.03, 0.04, 0.0), seed=17.0, contrast=0.9, fscale=0.9)


# ---------------------------------------------------------------- 8 Knochendrache (Boss)
def build_drache():
    begin()
    k = M()
    g, g2, d, iv = k["glow"], k["core"], k["dark"], k["ivory"]
    b = mat("MAT_E2_DrBone", (0.34, 0.42, 0.52), 0.42)
    bd = mat("MAT_E2_DrBoneDark", (0.22, 0.27, 0.36), 0.5)
    hide = mat("MAT_E2_DrHide", (0.12, 0.24, 0.33), 0.5)
    mem = mat("MAT_E2_DrWing", (0.13, 0.24, 0.4), 0.5, vc=0.85)
    # Gruppe 1: Haut-Torso
    part("sphere", (0, 0.3, 1.9), (0.56, 1.05, 0.58), hide, seg=20, body=True)
    part("sphere", (0, -0.4, 2.0), (0.62, 0.62, 0.62), hide, seg=20, body=True)
    part("sphere", (0, 1.4, 1.85), (0.5, 0.6, 0.5), hide, seg=16, body=True)
    ho = group(0.045, 3000, [("CLOUDS", 0.4, 0.04)], sm=3, sm2=2)
    # Gruppe 2: Knochen
    seg((0, 2.0, 2.35), (0, -0.7, 2.45), [0.2, 0.17, 0.17, 0.21], b, n=9, verts=12, body=True)
    for y in (-0.5, -0.05, 0.4, 0.85, 1.3):
        for s in (-1, 1):
            curve3((0, y, 2.4), (s * 1.25, y, 2.0), (s * 0.2, y, 0.95), [0.12, 0.105, 0.075], b, n=9, verts=10, body=True)
    seg((0, -0.75, 0.95), (0, 1.4, 0.95), [0.1, 0.13, 0.1], b, n=7, verts=10, body=True)
    for s in (-1, 1):
        part("sphere", (s * 0.62, -0.3, 2.0), (0.36, 0.36, 0.36), b, seg=14, body=True)
        seg((s * 0.68, -0.3, 1.9), (s * 0.9, -0.55, 1.0), [0.3, 0.22, 0.17], b, n=6, verts=12, body=True)
        seg((s * 0.9, -0.55, 1.0), (s * 0.85, -0.9, 0.15), [0.17, 0.14, 0.14], b, n=6, verts=12, body=True)
        part("sphere", (s * 0.85, -1.05, 0.12), (0.26, 0.36, 0.12), b, seg=12, body=True)
        part("sphere", (s * 0.75, 1.6, 1.75), (0.42, 0.5, 0.46), b, seg=14, body=True)
        seg((s * 0.78, 1.6, 1.8), (s * 1.0, 1.3, 0.95), [0.36, 0.26, 0.2], b, n=6, verts=12, body=True)
        seg((s * 1.0, 1.3, 0.95), (s * 0.9, 1.9, 0.5), [0.2, 0.15, 0.13], b, n=6, verts=12, body=True)
        seg((s * 0.9, 1.9, 0.5), (s * 0.9, 1.55, 0.12), [0.13, 0.12, 0.13], b, n=6, verts=10, body=True)
        part("sphere", (s * 0.9, 1.45, 0.12), (0.26, 0.36, 0.12), b, seg=12, body=True)
    curve3((0, -0.7, 2.4), (0, -1.9, 2.5), (0, -1.95, 3.6), [0.34, 0.26, 0.22], b, n=12, verts=14, body=True)
    hc, hr = (0, -2.0, 3.8), (0.44, 0.52, 0.38)
    part("sphere", hc, hr, b, seg=22, body=True)
    part("sphere", (0, -2.55, 3.62), (0.27, 0.5, 0.22), b, seg=16, body=True)
    for s in (-1, 1):
        seg((s * 0.14, -1.95, 3.5), (s * 0.1, -2.85, 3.1), [0.15, 0.12, 0.08], b, n=6, verts=10, body=True)
    curve3((0, 2.0, 1.9), (0, 3.8, 2.3), (0.5, 4.0, 0.8), [0.38, 0.2, 0.05], b, n=14, verts=12, body=True)
    bo = make_body(0.034, 6200, disp=[("CLOUDS", 0.3, 0.018)], sm=2, sm2=1)
    DET.append(ho)
    # Seelenfeuer-Kern, Augen, Maul, Zaehne, Hoerner
    part("sphere", (0, -1.02, 1.85), (0.24, 0.16, 0.26), g, seg=14)
    for s in (-1, 1):
        eye(hc, hr, s * 0.2, 3.9, (0.1, 0.07, 0.07), g, d, spin=-0.2 * s, sock=1.5)
        curve3((s * 0.24, -1.9, 3.95), (s * 0.7, -1.5, 4.2), (s * 0.6, -1.0, 4.9), [0.2, 0.14, 0.0], bd, n=9, verts=10)
        curve3((s * 0.2, -2.2, 4.0), (s * 0.45, -2.3, 4.15), (s * 0.55, -2.25, 4.45), [0.08, 0.06, 0.0], iv, n=6, verts=8)
        for i in range(5):
            y = -2.3 - i * 0.13
            seg((s * 0.12, y, 3.62), (s * 0.12, y, 3.42), [0.04, 0.0], iv, n=3, verts=6)
            zj = 3.55 + (y + 1.95) * 0.47
            seg((s * 0.1, y, zj), (s * 0.1, y, zj + 0.17), [0.038, 0.0], iv, n=3, verts=6)
        claws((s * 0.85, -1.15, 0.1), (0, -1, 0), 3, 0.15, 0.4, 0.075, iv, curl=0.05)
        claws((s * 0.9, 1.28, 0.1), (0, -1, 0), 3, 0.15, 0.4, 0.075, iv, curl=0.05)
    part("sphere", (0, -2.6, 3.4), (0.15, 0.4, 0.08), g, seg=10)
    for i in range(9):
        y = -0.5 + i * 0.3
        seg((0, y, 2.4), (0, y + 0.08, 2.9), [0.11, 0.0], bd, n=3, verts=8)
    for t in (0.35, 0.5, 0.65, 0.8):
        p = qpt((0, -0.7, 2.4), (0, -1.9, 2.5), (0, -1.95, 3.6), t)
        seg(p, p + Vector((0, 0.1, 0.26)), [0.09, 0.0], bd, n=3, verts=8)
    for t in (0.1, 0.25, 0.4, 0.55, 0.7):
        p = qpt((0, 2.0, 1.9), (0, 3.8, 2.3), (0.5, 4.0, 0.8), t)
        seg(p, p + Vector((0, 0.05, 0.34 * (1 - t))), [0.09, 0.0], bd, n=3, verts=8)
    # Fluegel: dicker Knochenarm, Finger, dunkle Flughaut
    for s in (-1, 1):
        S, E, W = (s * 0.5, 0.3, 2.6), (s * 1.6, 0.05, 3.7), (s * 2.6, 0.35, 3.1)
        seg(S, E, [0.3, 0.2], b, n=6, verts=12)
        seg(E, W, [0.2, 0.14], b, n=6, verts=12)
        part("sphere", E, (0.2, 0.2, 0.2), b, seg=10)
        part("sphere", W, (0.19, 0.19, 0.19), g, seg=10)
        seg(W, (s * 3.3, -0.9, 4.0), [0.1, 0.0], b, n=4, verts=8)
        tips = [(s * 4.3, -0.6, 3.7), (s * 4.6, 0.5, 2.7), (s * 4.0, 1.4, 1.6), (s * 2.7, 2.0, 1.3)]
        curves = []
        for T in tips:
            ctrl = ((W[0] + T[0]) / 2, (W[1] + T[1]) / 2, (W[2] + T[2]) / 2 + 0.45)
            curve3(W, ctrl, T, [0.12, 0.09, 0.0], b, n=8, verts=8)
            curves.append([qpt(W, ctrl, T, i / 7.0) for i in range(8)])
        for i in range(len(curves) - 1):
            sheet(curves[i], curves[i + 1], mem, th=0.05, flip=(s < 0))
        body_line = [Vector((s * 0.5, 0.9, 2.3)).lerp(Vector((s * 0.6, 2.0, 1.6)), i / 7.0) for i in range(8)]
        sheet(curves[-1], body_line, mem, th=0.05, flip=(s < 0))
    return finish("SM_Monster_Knochendrache", 10.5, bo, tint=(-0.03, 0.03, 0.04), seed=18.0, contrast=1.0)



BUILDERS = [("skelett", build_skelett), ("knochenhund", build_hund), ("mumie", build_mumie), ("gruftspinne", build_spinne),
            ("irrlicht", build_irrlicht), ("ghul", build_ghul), ("lich", build_lich), ("knochendrache", build_drache)]
result = {}
for key, fn in BUILDERS:
    if ONLY is None or key in ONLY:
        result[key] = fn()

bpy.ops.wm.save_mainfile()
