import bpy
import bmesh
import math
import random
from mathutils import Vector, Matrix, noise
from mathutils.bvhtree import BVHTree

# 18_ebene3.py - Pump & Smash: Ebene 3 "Hoellenschlund", 8 Vulkan-/Daemonen-Monster (Helfer aus 15_monster_hq.py)
# Technik: Primitive + gebogene Roehren (tube) -> join -> feines VOXEL-Remesh -> Smooth ->
# Displace (Relief) -> Smooth -> Decimate; Details danach; Vertex-Farben mit Raycast-AO + Kavitaet + Noise.
# Teil-Neubau: scene["e3_only"] = "lavawurm,feuertitan" (Komma-Liste), leer = alle. Objekte: COL_Ebene3, y = 16.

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


# neue Sammlung COL_Ebene3 unter COL_PumpSmash; neue Primitive sollen dort landen
COL = bpy.data.collections.get("COL_Ebene3")
if COL is None:
    COL = bpy.data.collections.new("COL_Ebene3")
_pump = bpy.data.collections.get("COL_PumpSmash")
_parent = _pump if _pump is not None else bpy.context.scene.collection
if COL.name not in _parent.children:
    _parent.children.link(COL)
bpy.context.view_layer.active_layer_collection = find_lc(bpy.context.view_layer.layer_collection, "COL_Ebene3")
# nur Reste eigener Laeufe entfernen
for _ob in list(bpy.data.objects):
    if _ob.name.startswith("e3_tmp") and _ob.type == "MESH":
        _me = _ob.data
        bpy.data.objects.remove(_ob, do_unlink=True)
        if _me is not None and _me.users == 0:
            bpy.data.meshes.remove(_me)
BODY = []
DET = []
MATS = {}
TEX = {}
_o = bpy.context.scene.get("e3_only", "")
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
    me = bpy.data.meshes.new("e3_tmp")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(m)
    ob = bpy.data.objects.new("e3_tmp", me)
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
    ob.name = "e3_tmp"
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
    ob.name = "e3_tmp"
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
        t = bpy.data.textures.get("e3_" + key) or bpy.data.textures.new("e3_" + key, type=kind)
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
    ob.location = (x, 16, 0)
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
    return mat("MAT_e3_Dark", (0.03, 0.03, 0.03), 0.7, vc=0.0)


def eye(c, r, x, z, size, glow, dark, spin=0.0, sock=1.5, sink=0.4):
    """Tiefe dunkle Augenhoehle + leuchtendes Auge davor."""
    spot(c, r, front_d(c, r, x, z), (size[0] * sock, size[1] * sock, size[2] * 1.6), dark, spin=spin, sink=0.75, seg=10)
    spot(c, r, front_d(c, r, x, z), size, glow, spin=spin, sink=sink, seg=10)


# ---------------------------------------------------------------- Ebene-3-Helfer
def M():
    return {
        "wurm": mat("MAT_E3_Wurm", (0.34, 0.06, 0.04), 0.5),
        "wurmp": mat("MAT_E3_WurmPlatte", (0.24, 0.07, 0.05), 0.6),
        "stone": mat("MAT_E3_Stein", (0.3, 0.17, 0.13), 0.85),
        "imp": mat("MAT_E3_Imp", (0.95, 0.15, 0.03), 0.42),
        "impb": mat("MAT_E3_ImpBauch", (1.0, 0.52, 0.1), 0.45),
        "impw": mat("MAT_E3_ImpFlug", (0.62, 0.05, 0.05), 0.55, vc=0.85),
        "krab": mat("MAT_E3_Krabbe", (0.27, 0.08, 0.46), 0.25, metal=0.15, vc=0.9),
        "krabl": mat("MAT_E3_KrabbeHell", (0.5, 0.17, 0.74), 0.3, metal=0.1, vc=0.9),
        "ash": mat("MAT_E3_Asche", (0.3, 0.36, 0.47), 0.9),
        "hood": mat("MAT_E3_AscheKapuze", (0.2, 0.23, 0.33), 0.95),
        "sal": mat("MAT_E3_Salamander", (1.0, 0.45, 0.04), 0.4),
        "salh": mat("MAT_E3_SalFleckGelb", (1.0, 0.85, 0.12), 0.4),
        "salr": mat("MAT_E3_SalFleckRot", (0.55, 0.07, 0.02), 0.5),
        "fur": mat("MAT_E3_Fell", (0.2, 0.03, 0.035), 0.7),
        "mane": mat("MAT_E3_Maehne", (0.92, 0.1, 0.04), 0.5),
        "bas": mat("MAT_E3_Basalt", (0.2, 0.2, 0.28), 0.85),
        "basd": mat("MAT_E3_Obsidian", (0.11, 0.09, 0.16), 0.3, metal=0.2, vc=0.85),
        "blood": mat("MAT_E3_Daemon", (0.7, 0.05, 0.06), 0.5),
        "cloak": mat("MAT_E3_Umhang", (0.3, 0.03, 0.09), 0.8, vc=0.9),
        "wingm": mat("MAT_E3_Flughaut", (0.34, 0.04, 0.1), 0.55, vc=0.85),
        "horn": mat("MAT_E3_Horn", (0.26, 0.17, 0.12), 0.5),
        "hornd": mat("MAT_E3_HornDunkel", (0.12, 0.08, 0.08), 0.4),
        "bone": mat("MAT_E3_Tooth", (0.8, 0.7, 0.55), 0.6),
        "iron": mat("MAT_E3_Iron", (0.22, 0.21, 0.24), 0.45, metal=0.6, vc=0.9),
        "lava": mat("MAT_E3_Lava", (1.0, 0.14, 0.0), 0.3, emit=2.6),
        "fire": mat("MAT_E3_Fire", (1.0, 0.3, 0.01), 0.3, emit=2.3),
        "yellow": mat("MAT_E3_Yellow", (1.0, 0.58, 0.04), 0.3, emit=3.2),
        "core": mat("MAT_E3_Core", (1.0, 0.8, 0.25), 0.3, emit=3.5),
        "dark": mat("MAT_E3_Dark", (0.02, 0.015, 0.015), 0.7, vc=0.0),
    }


def group(voxel, target, disp, sm=2, sm2=1):
    """Koerper aus den bisherigen BODY-Teilen (eigenes Material); BODY wird geleert."""
    bo = make_body(voxel, target, disp=disp, sm=sm, sm2=sm2)
    BODY.clear()
    return bo


def lin(p1, p2):
    a, b = Vector(p1), Vector(p2)
    return (a, a + (b - a) / 3.0, a + (b - a) * 2.0 / 3.0, b)


def lava_pts(ctrl, rs, ts, angs, m, size, grow=0.96):
    """Abgeflachte Flecken/Risse auf der Oberflaeche einer Roehre (Winkel 0 = zur Kamera, -Y)."""
    for t, a in zip(ts, angs):
        p = bez(*ctrl, t=t)
        tg = btan(ctrl, t)
        base = Vector((0, -1, 0))
        base = base - tg * base.dot(tg)
        if base.length < 0.2:
            base = Vector((1, 0, 0)) - tg * tg.x
        base.normalize()
        oth = tg.cross(base)
        dn = base * math.cos(a) + oth * math.sin(a)
        x = (tg - dn * tg.dot(dn)).normalized()
        y = dn.cross(x)
        rot = Matrix((x, y, dn)).transposed().to_euler()
        part("sphere", p + dn * prof(rs, t) * grow, size, m, rot=rot, seg=8)


def wing(S, E, W, tips, bl0, bl1, bone_m, mem_m, s, rad=(0.2, 0.13, 0.09), lift=0.4, fr=0.07, th=0.05):
    seg(S, E, [rad[0], rad[1]], bone_m, n=6, verts=10)
    seg(E, W, [rad[1], rad[2]], bone_m, n=6, verts=10)
    part("sphere", E, (rad[1] * 1.1,) * 3, bone_m, seg=10)
    curves = []
    for T in tips:
        ctrl = ((W[0] + T[0]) / 2, (W[1] + T[1]) / 2, (W[2] + T[2]) / 2 + lift)
        curve3(W, ctrl, T, [fr, fr * 0.75, 0.0], bone_m, n=8, verts=8)
        curves.append([qpt(W, ctrl, T, i / 7.0) for i in range(8)])
    for i in range(len(curves) - 1):
        sheet(curves[i], curves[i + 1], mem_m, th=th, flip=(s < 0))
    bl = [Vector(bl0).lerp(Vector(bl1), i / 7.0) for i in range(8)]
    sheet(curves[-1], bl, mem_m, th=th, flip=(s < 0))


def rr(rng, n, lo=-1.3, hi=1.3):
    return [rng.uniform(lo, hi) for _ in range(n)]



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
        curve3(p1, p1 + d * length * 0.55, p1 + d * length + Vector((o * 0.3, 0, -curl)), [rad, rad * 0.8, 0.0], m, n=6, verts=6)




def bez(p0, p1, p2, p3, t):
    p0, p1, p2, p3 = Vector(p0), Vector(p1), Vector(p2), Vector(p3)
    u = 1 - t
    return p0 * u ** 3 + p1 * 3 * u * u * t + p2 * 3 * u * t * t + p3 * t ** 3


def btube(ctrl, rs, m, n=14, verts=12, body=False):
    pts = [bez(*ctrl, t=i / (n - 1.0)) for i in range(n)]
    return tube(pts, [prof(rs, i / (n - 1.0)) for i in range(n)], m, verts=verts, body=body)


def btan(ctrl, t):
    return (bez(*ctrl, t=min(t + 0.01, 1.0)) - bez(*ctrl, t=max(t - 0.01, 0.0))).normalized()


def brings(ctrl, rs, ts, m, th, grow, verts=18):
    for t in ts:
        r = prof(rs, t) + grow
        part("cyl", bez(*ctrl, t=t), (r, r, th), m, rot=aim(btan(ctrl, t)), verts=verts)


def walk(d0, hdg, steps, step, rng, wob=0.6):
    d = Vector(d0).normalized()
    out = [d.copy()]
    for _ in range(steps):
        up = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((0, 1, 0))
        hdg += rng.uniform(-wob, wob)
        t1 = up.cross(d).normalized()
        t2 = d.cross(t1)
        d = (d + (t1 * math.cos(hdg) + t2 * math.sin(hdg)) * step).normalized()
        out.append(d.copy())
    return out


def crack(c, r, dirs, m, w=0.03, sub=3, lift=0.15):
    """Leuchtende Riss-Roehre, die auf einem Ellipsoid entlang einer Richtungsliste liegt."""
    ds = []
    for i in range(len(dirs) - 1):
        a, b = Vector(dirs[i]), Vector(dirs[i + 1])
        for kk in range(sub):
            ds.append(a.lerp(b, kk / float(sub)))
    ds.append(Vector(dirs[-1]))
    n = len(ds)
    pts, rr = [], []
    for i, dd in enumerate(ds):
        p, nn = surf(c, r, dd)
        pts.append(p + nn * (w * lift))
        rr.append(w * (0.35 + 0.65 * math.sin(math.pi * i / max(n - 1, 1))))
    return tube(pts, rr, m, verts=6)


def cracks_on(c, r, starts, steps, step, m, w, rng, ymax=0.55, wob=0.6):
    for d0 in starts:
        out = []
        for dd in walk(d0, rng.uniform(0, 6.28), steps, step, rng, wob):
            if dd.y > ymax:
                break
            out.append(dd)
        if len(out) >= 2:
            crack(c, r, out, m, w)


def flame(base, h, w, m, rng, n=5, spread=0.45, dirv=(0, 0, 1)):
    base = Vector(base)
    dv = Vector(dirv).normalized()
    for i in range(n):
        rv = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)))
        rv = rv - dv * rv.dot(dv)
        ln = h * rng.uniform(0.55, 1.0) * (1.15 if i == 0 else 1.0)
        o = rv * w * 0.8
        tip = base + o + dv * ln + rv * (spread * ln * 0.5)
        mid = base + o + dv * ln * 0.5 + rv * (spread * ln * 0.08)
        curve3(base + o, mid, tip, [w, w * 0.75, 0.0], m, n=6, verts=6)


def spots_path(ctrl, rs, ts, mats, size):
    for i, t in enumerate(ts):
        p = bez(*ctrl, t=t)
        r = prof(rs, t)
        sz = max(0.03, size * (0.4 + 0.6 * min(1.0, r / 0.45)))
        for sx in (-1, 1):
            q = p + Vector((sx * r * 0.75, 0, r * 0.62))
            part("sphere", q, (sz * 1.3, sz * 1.5, sz * 0.7), mats[(i + (sx > 0)) % 2], rot=(0, sx * 0.85, 0), seg=8)
        if i % 2 == 0:
            part("sphere", p + Vector((0, 0, r * 0.97)), (sz * 1.4, sz * 1.7, sz * 0.7), mats[1], seg=8)



# ---------------------------------------------------------------- 1 Lavawurm
def build_lavawurm():
    begin()
    k = M()
    hide, plate, stone, lv, yl, d, bone, horn = k["wurm"], k["wurmp"], k["stone"], k["lava"], k["yellow"], k["dark"], k["bone"], k["hornd"]
    rng = random.Random(31)
    A = ((1.7, 0.9, 0.3), (1.9, 0.8, 3.9), (0.2, 0.7, 4.3), (0.0, -0.4, 3.0))
    T = ((-2.1, 1.5, 0.4), (-0.6, 2.4, 0.3), (0.9, 2.2, 0.5), (1.7, 0.9, 0.3))
    rA = [0.52, 0.64, 0.7, 0.66]
    rT = [0.14, 0.36, 0.5, 0.52]
    hc, hr = (0, -0.5, 2.95), (0.85, 0.75, 0.8)
    btube(A, rA, hide, n=18, verts=14, body=True)
    btube(T, rT, hide, n=14, verts=14, body=True)
    part("sphere", hc, hr, hide, seg=24, body=True)
    part("sphere", (0, -0.3, 2.45), (0.6, 0.55, 0.4), hide, seg=14, body=True)
    bo = group(0.04, 6500, [("CLOUDS", 0.5, 0.05), ("CLOUDS", 0.15, 0.015)], sm=2, sm2=1)
    # Stein-Sockel am Schwanzende
    part("sphere", (1.7, 0.9, 0.1), (1.1, 0.9, 0.4), stone, seg=14, body=True)
    for i in range(9):
        a = rng.uniform(0, 6.28)
        rr_ = rng.uniform(0.9, 1.5)
        s_ = rng.uniform(0.2, 0.4)
        part("sphere", (1.7 + rr_ * math.cos(a), 0.9 + rr_ * math.sin(a), 0.1), (s_, s_ * 0.9, s_ * 0.7), stone, seg=8, body=True)
    bo2 = group(0.045, 2500, [("CLOUDS", 0.3, 0.03)], sm=2, sm2=1)
    DET.append(bo2)
    # Rueckenplatten (Beulen) und Magma-Risse
    ts = [0.08 + 0.065 * i for i in range(14)]
    blobs = [plate if i % 2 == 0 else stone for i in range(14)]
    for t, a, m in zip(ts, rr(rng, 14, -1.1, 1.1), blobs):
        lava_pts(A, rA, [t], [a], m, (0.2, 0.17, 0.09))
    lava_pts(A, rA, [0.12 + 0.11 * i for i in range(8)], rr(rng, 8, -1.0, 1.0), lv, (0.2, 0.05, 0.05))
    lava_pts(T, rT, [0.2 + 0.14 * i for i in range(5)], rr(rng, 5, -1.0, 1.0), lv, (0.18, 0.05, 0.05))
    # Maul: dunkler Schlund, Glut, Kern, Zahnkranz
    spot(hc, hr, front_d(hc, hr, 0, 2.85), (0.55, 0.55, 0.2), d, sink=0.8, seg=14)
    spot(hc, hr, front_d(hc, hr, 0, 2.85), (0.46, 0.46, 0.15), lv, sink=0.6, seg=14)
    spot(hc, hr, front_d(hc, hr, 0, 2.85), (0.22, 0.22, 0.12), yl, sink=0.4, seg=12)
    pc, _ = surf(hc, hr, front_d(hc, hr, 0, 2.85))
    for ring_r, nt, ln, rad in ((0.52, 12, 0.4, 0.085), (0.3, 8, 0.28, 0.06)):
        for i in range(nt):
            a = 2 * math.pi * (i + (0.5 if ring_r < 0.4 else 0.0)) / nt
            p, _n = surf(hc, hr, front_d(hc, hr, ring_r * math.cos(a), 2.85 + ring_r * math.sin(a)))
            tip = p + (pc - p) * 0.5 + Vector((0, -ln * 0.6, 0))
            seg(p, tip, [rad, 0.0], bone, n=4, verts=6)
    for x, z, sz in ((0.55, 3.5, 0.11), (-0.55, 3.5, 0.11), (0.78, 3.2, 0.09), (-0.78, 3.2, 0.09)):
        eye(hc, hr, x, z, (sz, sz * 0.8, sz * 0.8), yl, d, sock=1.5)
    for s in (-1, 1):
        curve3((s * 0.35, -0.2, 3.65), (s * 0.75, 0.0, 4.1), (s * 0.65, 0.5, 4.75), [0.17, 0.11, 0.0], horn, n=8, verts=8)
    for i in range(4):
        y = 0.0 + i * 0.28
        seg((0, y, 3.7 - 0.02 * i), (0, y + 0.15, 4.25 - 0.1 * i), [0.12, 0.0], horn, n=3, verts=8)
    cracks_on(hc, hr, [(0.5, -0.4, 0.8), (-0.5, -0.4, 0.8), (0.0, -0.3, 1.0)], 5, 0.25, lv, 0.04, rng)
    return finish("SM_Monster_Lavawurm", -10.5, bo, tint=(0.03, 0.0, -0.02), seed=31.0, contrast=1.0, fscale=0.9)


# ---------------------------------------------------------------- 2 Feuerimp
def build_feuerimp():
    begin()
    k = M()
    hide, belly, wm, horn, lv, yl, d, bone = k["imp"], k["impb"], k["impw"], k["hornd"], k["lava"], k["yellow"], k["dark"], k["bone"]
    rng = random.Random(32)
    hc, hr = (0, -0.18, 1.9), (0.44, 0.4, 0.4)
    bc, br = (0, 0.05, 0.95), (0.5, 0.44, 0.52)
    cc, cr = (0, -0.02, 1.3), (0.46, 0.36, 0.34)
    part("sphere", bc, br, hide, seg=18, body=True)
    part("sphere", cc, cr, hide, seg=16, body=True)
    seg((0, 0, 1.45), (0, -0.1, 1.72), [0.2, 0.17], hide, n=4, verts=10, body=True)
    part("sphere", hc, hr, hide, seg=22, body=True)
    part("sphere", (0, -0.36, 1.7), (0.28, 0.2, 0.17), hide, seg=14, body=True)
    for s in (-1, 1):
        seg((s * 0.3, 0.05, 0.9), (s * 0.55, -0.35, 0.55), [0.24, 0.18], hide, n=6, verts=10, body=True)
        seg((s * 0.55, -0.35, 0.55), (s * 0.45, -0.55, 0.1), [0.17, 0.12], hide, n=6, verts=10, body=True)
        part("sphere", (s * 0.45, -0.7, 0.07), (0.16, 0.28, 0.08), hide, seg=12, body=True)
        part("sphere", (s * 0.55, 0.0, 1.38), (0.19, 0.19, 0.19), hide, seg=10, body=True)
        curve3((s * 0.4, -0.1, 1.95), (s * 0.95, -0.05, 2.0), (s * 1.15, 0.0, 2.45), [0.14, 0.1, 0.0], hide, n=7, verts=8, body=True)
    seg((0.55, 0, 1.38), (0.85, -0.15, 1.0), [0.15, 0.12], hide, n=5, verts=8, body=True)
    seg((0.85, -0.15, 1.0), (0.9, -0.6, 1.3), [0.12, 0.11], hide, n=5, verts=8, body=True)
    part("sphere", (0.9, -0.7, 1.35), (0.14, 0.14, 0.14), hide, seg=10, body=True)
    seg((-0.55, 0, 1.38), (-0.85, -0.15, 1.0), [0.15, 0.12], hide, n=5, verts=8, body=True)
    seg((-0.85, -0.15, 1.0), (-0.75, -0.6, 0.85), [0.12, 0.11], hide, n=5, verts=8, body=True)
    part("sphere", (-0.75, -0.68, 0.83), (0.14, 0.14, 0.14), hide, seg=10, body=True)
    curve3((0, 0.35, 0.85), (0, 1.1, 0.5), (0.6, 1.2, 1.5), [0.15, 0.11, 0.05], hide, n=10, verts=8, body=True)
    bo = make_body(0.026, 6500, disp=[("CLOUDS", 0.3, 0.012)], sm=2, sm2=1)
    # heller Bauch, Krallen, Augen, Hoerner
    spot(bc, br, front_d(bc, br, 0, 0.9), (0.32, 0.36, 0.14), belly, sink=0.3, seg=14)
    for s in (-1, 1):
        claws((s * 0.45, -0.88, 0.08), (0, -1, 0), 3, 0.09, 0.2, 0.035, horn, curl=0.03)
        eye(hc, hr, s * 0.16, 1.98, (0.11, 0.085, 0.07), yl, d, spin=-0.25 * s, sock=1.5)
        spot(hc, hr, front_d(hc, hr, s * 0.17, 2.1), (0.22, 0.07, 0.06), horn, spin=-0.4 * s, sink=0.3)
        curve3((s * 0.2, -0.3, 2.2), (s * 0.4, -0.35, 2.6), (s * 0.2, -0.3, 3.05), [0.12, 0.08, 0.0], horn, n=7, verts=8)
        S, E = (s * 0.3, 0.3, 1.45), (s * 1.0, 0.35, 2.15)
        wing(S, E, (s * 1.35, 0.4, 2.45), [(s * 1.7, 0.35, 2.7), (s * 1.9, 0.5, 2.0), (s * 1.5, 0.6, 1.3)], (s * 0.35, 0.3, 1.4), (s * 0.4, 0.35, 0.95), hide, wm, s, rad=(0.1, 0.075, 0.055), lift=0.2, fr=0.05, th=0.05)
    claws((-0.75, -0.8, 0.83), (0, -1, 0), 3, 0.06, 0.2, 0.03, horn, curl=0.03)
    spot(hc, hr, front_d(hc, hr, 0, 1.72), (0.3, 0.06, 0.09), d, sink=0.7, seg=10)
    spot(hc, hr, front_d(hc, hr, 0, 1.72), (0.26, 0.04, 0.08), lv, sink=0.55, seg=10)
    for i in range(8):
        x = (i - 3.5) * 0.065
        p, _ = surf(hc, hr, front_d(hc, hr, x, 1.775))
        seg((p.x, p.y, p.z + 0.01), (p.x, p.y - 0.01, p.z - 0.075), [0.028, 0.0], bone, n=3, verts=6)
        p, _ = surf(hc, hr, front_d(hc, hr, x * 0.9, 1.665))
        seg((p.x, p.y, p.z - 0.01), (p.x, p.y - 0.01, p.z + 0.06), [0.026, 0.0], bone, n=3, verts=6)
    for s in (-1, 1):
        spot(hc, hr, front_d(hc, hr, s * 0.04, 1.84), (0.025, 0.02, 0.03), d, sink=0.7, seg=6)
    # Glut-Kugel in der Hand, Schwanzspitze
    part("sphere", (0.9, -0.9, 1.5), (0.17, 0.17, 0.17), yl, seg=12)
    part("sphere", (0.6, 1.2, 1.55), (0.11, 0.11, 0.11), yl, seg=8)
    return finish("SM_Monster_Feuerimp", -7.5, bo, tint=(0.04, 0.0, -0.03), seed=32.0, contrast=1.0, fscale=1.35)


# ---------------------------------------------------------------- 3 Magmakrabbe
def build_magmakrabbe():
    begin()
    k = M()
    sh, shl, bone, lv, yl, d, horn = k["krab"], k["krabl"], k["bone"], k["lava"], k["yellow"], k["dark"], k["hornd"]
    rng = random.Random(33)
    cc, cr = (0, 0.05, 1.0), (1.2, 0.85, 0.5)
    part("sphere", cc, cr, sh, seg=26, body=True)
    part("sphere", (0, -0.55, 0.85), (0.9, 0.4, 0.3), sh, seg=16, body=True)
    part("sphere", (0, 0.05, 0.65), (1.0, 0.7, 0.35), sh, seg=16, body=True)
    bo = group(0.032, 4600, [("CLOUDS", 0.4, 0.04), ("CLOUDS", 0.12, 0.012)], sm=2, sm2=1)
    for s in (-1, 1):
        for y in (-0.35, 0.05, 0.45):
            curve3((s * 0.9, y, 0.9), (s * 2.0, y * 1.3, 1.6), (s * 2.4, y * 1.9 - 0.1, 0.0), [0.2, 0.15, 0.07], shl, n=10, verts=10, body=True)
        seg((s * 0.95, -0.5, 1.0), (s * 1.7, -1.2, 1.15), [0.27, 0.22], shl, n=6, verts=12, body=True)
        seg((s * 1.7, -1.2, 1.15), (s * 1.35, -1.9, 1.5), [0.22, 0.28], shl, n=6, verts=12, body=True)
        part("sphere", (s * 1.3, -2.05, 1.55), (0.42, 0.5, 0.36), shl, seg=16, body=True)
        curve3((s * 1.05, -2.3, 1.75), (s * 0.85, -3.0, 1.95), (s * 0.4, -3.15, 1.65), [0.23, 0.16, 0.0], shl, n=10, verts=10, body=True)
        curve3((s * 1.3, -2.3, 1.3), (s * 1.45, -3.0, 1.25), (s * 0.85, -3.25, 1.3), [0.19, 0.13, 0.0], shl, n=10, verts=10, body=True)
        seg((s * 0.3, -0.65, 1.2), (s * 0.35, -0.8, 1.7), [0.09, 0.08], shl, n=4, verts=8, body=True)
    bo2 = group(0.034, 4400, [("CLOUDS", 0.4, 0.03)], sm=2, sm2=1)
    DET.append(bo2)
    # Panzerplatten, gluehende Fugen, Augen, Maul
    scatter(cc, cr, 14, 0.15, 0.3, shl, rng, zmin=0.3, flat=0.6, seg=8)
    cracks_on(cc, cr, [(0.0, -0.1, 1), (0.3, 0.1, 1), (-0.3, 0.1, 1), (0.6, -0.4, 0.8), (-0.6, -0.4, 0.8), (0.0, 0.5, 1.0)], 6, 0.22, lv, 0.05, rng, ymax=9, wob=0.9)
    for s in (-1, 1):
        part("sphere", (s * 0.37, -0.82, 1.78), (0.17, 0.17, 0.17), yl, seg=10)
        spot((s * 1.3, -2.05, 1.55), (0.42, 0.5, 0.36), (s * 0.2, -1.0, 0.3), (0.2, 0.2, 0.1), lv, sink=0.3)
        for i in range(4):
            t = 0.3 + 0.18 * i
            seg((s * (1.05 - 0.6 * t), -2.4 - 0.8 * t, 1.7 + 0.1 * t), (s * (1.0 - 0.6 * t), -2.4 - 0.8 * t, 1.55 + 0.1 * t), [0.055, 0.0], bone, n=3, verts=6)
        for y in (-0.35, 0.05, 0.45):
            part("sphere", (s * 2.4, y * 1.9 - 0.1, 0.07), (0.13, 0.13, 0.08), horn, seg=8)
        part("sphere", (s * 0.95, -0.55, 1.05), (0.3, 0.24, 0.24), sh, seg=10)
    mc = (0, -0.55, 0.85)
    mr = (0.9, 0.4, 0.3)
    spot(mc, mr, front_d(mc, mr, 0, 0.8), (0.45, 0.12, 0.12), d, sink=0.7, seg=10)
    spot(mc, mr, front_d(mc, mr, 0, 0.8), (0.34, 0.1, 0.1), lv, sink=0.5, seg=10)
    for i in range(7):
        x = (i - 3) * 0.12
        p, _ = surf(mc, mr, front_d(mc, mr, x, 0.88))
        seg((p.x, p.y, p.z + 0.01), (p.x, p.y - 0.02, p.z - 0.09), [0.034, 0.0], bone, n=3, verts=6)
    return finish("SM_Monster_Magmakrabbe", -4.5, bo, tint=(0.03, 0.0, 0.03), seed=33.0, contrast=1.0, fscale=0.95)


# ---------------------------------------------------------------- 4 Aschegeist
def build_aschegeist():
    begin()
    k = M()
    ash, hood, lv, yl, d = k["ash"], k["hood"], k["lava"], k["yellow"], k["dark"]
    rng = random.Random(34)
    cc, cr = (0, 0.0, 3.1), (0.82, 0.55, 0.7)
    hc, hr = (0, -0.1, 4.1), (0.55, 0.56, 0.62)
    btube(((0, 0.1, 3.7), (0, 0.1, 2.4), (0, 0.0, 1.4), (0, 0.3, 0.35)), [0.5, 0.8, 0.88, 0.42], ash, n=14, verts=16, body=True)
    part("sphere", cc, cr, ash, seg=20, body=True)
    part("sphere", hc, hr, ash, seg=22, body=True)
    for s in (-1, 1):
        btube(((s * 0.8, 0.0, 3.4), (s * 1.6, 0.0, 2.8), (s * 1.4, -0.9, 2.4), (s * 0.75, -1.55, 2.9)), [0.32, 0.25, 0.15, 0.12], ash, n=10, verts=10, body=True)
        part("sphere", (s * 0.7, -1.62, 2.95), (0.16, 0.18, 0.14), ash, seg=10, body=True)
    bo = group(0.03, 5500, [("CLOUDS", 0.45, 0.07), ("CLOUDS", 0.12, 0.02)], sm=3, sm2=2)
    # Asche-Kapuze und Kragen
    part("sphere", (0, 0.14, 4.15), (0.72, 0.64, 0.76), hood, seg=22, body=True)
    curve3((0, 0.3, 4.5), (0, 0.9, 4.95), (0, 1.5, 4.4), [0.4, 0.26, 0.0], hood, n=8, verts=10, body=True)
    part("sphere", (0, 0.12, 3.62), (0.98, 0.64, 0.4), hood, seg=18, body=True)
    bo2 = group(0.03, 4000, [("CLOUDS", 0.4, 0.05)], sm=3, sm2=2)
    DET.append(bo2)
    # zerfetzter Saum
    for i in range(12):
        a = 2 * math.pi * i / 12
        sx, sy = 0.82 * math.cos(a), 0.25 + 0.72 * math.sin(a)
        L = rng.uniform(0.25, 0.5)
        curve3((sx, sy, 0.6), (sx * 1.2, sy * 1.2, 0.35), (sx * 1.35 + rng.uniform(-0.1, 0.1), sy * 1.35, 0.1 - L * 0.2), [0.18, 0.13, 0.0], ash, n=7, verts=8)
    # Gesicht: dunkle Maske mit Glut-Augen
    spot(hc, hr, front_d(hc, hr, 0, 4.1), (0.36, 0.42, 0.2), d, sink=0.7, seg=14)
    for s in (-1, 1):
        eye(hc, hr, s * 0.14, 4.17, (0.12, 0.15, 0.08), lv, d, spin=-0.2 * s, sock=1.0)
        spot(hc, hr, front_d(hc, hr, s * 0.14, 4.17), (0.05, 0.07, 0.09), yl, sink=0.2, seg=8)
    spot(hc, hr, front_d(hc, hr, 0, 3.82), (0.17, 0.03, 0.06), lv, sink=0.4, seg=8)
    # wenige Glut-Risse auf der Brust
    cracks_on(cc, cr, [(0.35, -0.5, 0.25), (-0.35, -0.5, 0.25), (0.0, -0.55, -0.45)], 5, 0.2, lv, 0.035, rng)
    for s in (-1, 1):
        claws((s * 0.7, -1.72, 2.95), (0, -1, -0.25), 4, 0.08, 0.5, 0.035, hood, curl=0.1)
    return finish("SM_Monster_Aschegeist", -1.5, bo, tint=(0.0, 0.0, 0.0), seed=34.0, contrast=1.1, fscale=0.95)


# ---------------------------------------------------------------- 5 Salamander
def build_salamander():
    begin()
    k = M()
    sal, sh, sr, horn, lv, fi, yl, d = k["sal"], k["salh"], k["salr"], k["hornd"], k["lava"], k["fire"], k["yellow"], k["dark"]
    rng = random.Random(35)
    S = ((0, -0.9, 0.72), (0, -0.2, 0.9), (0, 0.7, 0.9), (0, 1.3, 0.72))
    rS = [0.46, 0.55, 0.52, 0.42]
    Tl = ((0, 1.3, 0.72), (0, 2.3, 0.6), (1.7, 2.6, 0.3), (2.1, 1.6, 0.45))
    rT = [0.42, 0.3, 0.14, 0.0]
    hc, hr = (0, -1.35, 0.66), (0.6, 0.62, 0.32)
    ce, re = (0, -1.9, 0.58), (0.4, 0.4, 0.22)
    btube(S, rS, sal, n=14, verts=14, body=True)
    btube(Tl, rT, sal, n=16, verts=12, body=True)
    part("sphere", hc, hr, sal, seg=22, body=True)
    part("sphere", ce, re, sal, seg=16, body=True)
    for s in (-1, 1):
        seg((s * 0.45, -0.8, 0.75), (s * 1.35, -0.95, 0.55), [0.24, 0.17], sal, n=6, verts=10, body=True)
        seg((s * 1.35, -0.95, 0.55), (s * 1.5, -1.45, 0.12), [0.16, 0.13], sal, n=6, verts=10, body=True)
        part("sphere", (s * 1.5, -1.65, 0.07), (0.3, 0.3, 0.07), sal, seg=12, body=True)
        seg((s * 0.5, 0.85, 0.75), (s * 1.4, 0.9, 0.5), [0.26, 0.18], sal, n=6, verts=10, body=True)
        seg((s * 1.4, 0.9, 0.5), (s * 1.5, 0.4, 0.12), [0.17, 0.13], sal, n=6, verts=10, body=True)
        part("sphere", (s * 1.5, 0.25, 0.07), (0.3, 0.3, 0.07), sal, seg=12, body=True)
        part("sphere", (s * 0.32, -1.5, 0.86), (0.19, 0.19, 0.17), sal, seg=10, body=True)
    bo = make_body(0.03, 7000, disp=[("CLOUDS", 0.35, 0.02)], sm=2, sm2=1)
    for s in (-1, 1):
        claws((s * 1.5, -1.85, 0.07), (0, -1, 0), 4, 0.1, 0.3, 0.045, horn, curl=0.0)
        claws((s * 1.5, 0.05, 0.07), (0, -1, 0), 4, 0.1, 0.3, 0.045, horn, curl=0.0)
        part("sphere", (s * 0.32, -1.58, 0.9), (0.14, 0.1, 0.11), d, seg=10)
        part("sphere", (s * 0.32, -1.64, 0.9), (0.09, 0.065, 0.085), yl, seg=10)
        # gluehende Aussenkiemen
        for kk, (gx, gz) in enumerate(((1.0, 1.15), (1.15, 0.95), (0.95, 0.75))):
            curve3((s * 0.5, -1.3, 0.6), (s * 0.85, -1.3 - 0.1 * kk, 0.8 + 0.1 * kk), (s * gx, -1.2 - 0.1 * kk, gz), [0.08, 0.055, 0.0], fi, n=7, verts=6)
        spot(hc, hr, front_d(hc, hr, s * 0.3, 0.74), (0.11, 0.11, 0.06), sh, sink=0.3)
    # Flecken: gelb und rotbraun
    spots_path(S, rS, [0.08, 0.2, 0.32, 0.44, 0.56, 0.68, 0.8, 0.92], [sh, sr], 0.17)
    spots_path(Tl, rT, [0.1, 0.22, 0.34, 0.46, 0.58, 0.7], [sr, sh], 0.15)
    spot(hc, hr, front_d(hc, hr, 0, 0.8), (0.12, 0.14, 0.06), sr, sink=0.3)
    # Maul mit Glut
    mc = front_d(ce, re, 0, 0.5)
    spot(ce, re, mc, (0.34, 0.05, 0.05), d, sink=0.7, seg=8)
    spot(ce, re, mc, (0.28, 0.035, 0.05), lv, sink=0.5, seg=8)
    for s in (-1, 1):
        spot(ce, re, front_d(ce, re, s * 0.1, 0.62), (0.03, 0.025, 0.035), d, sink=0.7, seg=6)
    return finish("SM_Monster_Salamander", 1.5, bo, tint=(0.0, 0.0, 0.02), seed=35.0, contrast=1.0, fscale=1.2)


# ---------------------------------------------------------------- 6 Hoellenhund (dreikoepfig)
def hound_head(c, sc, yaw, phase, k):
    fur, horn, d, bone, yl, lv = k["fur"], k["hornd"], k["dark"], k["bone"], k["yellow"], k["lava"]
    cz, sy_ = math.cos(yaw), math.sin(yaw)

    def W(p):
        x, y, z = p[0] * sc, p[1] * sc, p[2] * sc
        return (c[0] + x * cz - y * sy_, c[1] + x * sy_ + y * cz, c[2] + z)

    def P(kind, p, size, m, tilt=0.0, body=False, seg_=14):
        return part(kind, W(p), (size[0] * sc, size[1] * sc, size[2] * sc), m, rot=(tilt, 0, yaw), seg=seg_, body=body)

    if phase == "body":
        P("sphere", (0, 0, 0), (0.36, 0.4, 0.32), fur, body=True, seg_=18)
        P("sphere", (0, -0.42, -0.08), (0.2, 0.34, 0.16), fur, body=True, seg_=12)
        P("sphere", (0, -0.36, -0.44), (0.15, 0.3, 0.08), fur, body=True, seg_=10)
        for e in (-1, 1):
            seg(W((e * 0.2, 0.05, -0.15)), W((e * 0.1, -0.15, -0.42)), [0.09 * sc, 0.07 * sc], fur, n=4, verts=8, body=True)
            curve3(W((e * 0.2, 0.1, 0.2)), W((e * 0.38, 0.15, 0.5)), W((e * 0.3, 0.2, 0.9)), [0.12 * sc, 0.075 * sc, 0.0], fur, n=7, verts=8, body=True)
        return
    for e in (-1, 1):
        P("sphere", (e * 0.17, -0.3, 0.1), (0.13, 0.09, 0.09), d)
        P("sphere", (e * 0.18, -0.34, 0.11), (0.085, 0.055, 0.065), yl)
        P("sphere", (e * 0.19, -0.27, 0.22), (0.15, 0.09, 0.05), horn)
        seg(W((e * 0.1, -0.62, -0.18)), W((e * 0.1, -0.65, -0.4)), [0.045 * sc, 0.0], bone, n=3, verts=6)
        seg(W((e * 0.09, -0.58, -0.4)), W((e * 0.09, -0.6, -0.24)), [0.04 * sc, 0.0], bone, n=3, verts=6)
    P("sphere", (0, -0.45, -0.3), (0.12, 0.26, 0.05), lv)
    P("sphere", (0, -0.76, -0.04), (0.08, 0.055, 0.055), d)


def build_hoellenhund():
    begin()
    k = M()
    fur, mane, horn, lv, yl, d, bone = k["fur"], k["mane"], k["hornd"], k["lava"], k["yellow"], k["dark"], k["bone"]
    rng = random.Random(36)
    cc, cr = (0, -0.35, 1.6), (0.8, 0.85, 0.8)
    HEADS = (((0, -1.55, 2.2), 1.1, 0.0), ((-1.0, -1.2, 2.05), 0.85, -0.5), ((1.0, -1.2, 2.05), 0.85, 0.5))
    part("sphere", cc, cr, fur, seg=24, body=True)
    part("sphere", (0, 0.55, 1.55), (0.7, 0.8, 0.65), fur, seg=20, body=True)
    part("sphere", (0, 1.35, 1.55), (0.72, 0.7, 0.7), fur, seg=20, body=True)
    seg((0, -0.45, 1.9), (0, -1.4, 2.2), [0.46, 0.34, 0.3], fur, n=6, verts=12, body=True)
    for s in (-1, 1):
        seg((s * 0.4, -0.4, 1.85), (s * 0.95, -1.1, 2.05), [0.4, 0.3, 0.24], fur, n=6, verts=12, body=True)
        seg((s * 0.5, -0.4, 1.45), (s * 0.55, -0.45, 0.7), [0.36, 0.24], fur, n=6, verts=12, body=True)
        seg((s * 0.55, -0.45, 0.7), (s * 0.55, -0.65, 0.12), [0.22, 0.17], fur, n=6, verts=10, body=True)
        part("sphere", (s * 0.55, -0.85, 0.07), (0.22, 0.32, 0.09), fur, seg=12, body=True)
        seg((s * 0.55, 1.3, 1.45), (s * 0.68, 1.6, 0.8), [0.4, 0.24], fur, n=6, verts=12, body=True)
        seg((s * 0.68, 1.6, 0.8), (s * 0.6, 1.25, 0.12), [0.2, 0.16], fur, n=6, verts=10, body=True)
        part("sphere", (s * 0.6, 1.05, 0.07), (0.22, 0.32, 0.09), fur, seg=12, body=True)
    curve3((0, 1.9, 1.7), (0, 2.8, 2.0), (0, 3.0, 2.9), [0.26, 0.18, 0.08], fur, n=10, verts=10, body=True)
    for c, sc, yaw in HEADS:
        hound_head(c, sc, yaw, "body", k)
    bo = make_body(0.034, 6500, disp=[("CLOUDS", 0.35, 0.03), ("CLOUDS", 0.12, 0.012)], sm=2, sm2=1)
    for c, sc, yaw in HEADS:
        hound_head(c, sc, yaw, "det", k)
    for s in (-1, 1):
        claws((s * 0.55, -1.05, 0.08), (0, -1, 0), 3, 0.1, 0.22, 0.045, horn, curl=0.03)
        claws((s * 0.6, 0.85, 0.08), (0, -1, 0), 3, 0.1, 0.22, 0.045, horn, curl=0.03)
    # rote Rueckenstacheln, Risse, Brust-Glut, Schwanzspitze
    for i, y in enumerate((-0.2, 0.3, 0.8, 1.3, 1.8)):
        seg((0, y, 2.2 - 0.04 * i), (0, y + 0.15, 2.8 - 0.05 * i), [0.15, 0.0], mane, n=4, verts=8)
    part("sphere", (0, 3.0, 2.95), (0.13, 0.13, 0.13), lv, seg=8)
    cracks_on(cc, cr, [(0.3, -0.7, 0.2), (-0.3, -0.7, 0.2), (0.7, -0.4, 0.4), (-0.7, -0.4, 0.4)], 5, 0.25, lv, 0.04, rng)
    cracks_on((0, 1.35, 1.55), (0.72, 0.7, 0.7), [(0.8, -0.3, 0.3), (-0.8, -0.3, 0.3), (0.5, 0.5, 0.8)], 5, 0.25, lv, 0.04, rng, ymax=9)
    spot(cc, cr, front_d(cc, cr, 0, 1.55), (0.2, 0.18, 0.08), lv, sink=0.3)
    spot(cc, cr, front_d(cc, cr, 0, 1.55), (0.1, 0.09, 0.08), yl, sink=0.2)
    return finish("SM_Monster_Hoellenhund", 4.5, bo, tint=(0.04, 0.0, -0.02), seed=36.0, contrast=1.0, fscale=1.0)


# ---------------------------------------------------------------- 7 Feuertitan (Boss)
def build_feuertitan():
    begin()
    k = M()
    bas, basd, horn, lv, yl, d, bone, core = k["bas"], k["basd"], k["hornd"], k["lava"], k["yellow"], k["dark"], k["bone"], k["core"]
    rng = random.Random(37)
    tc, tr = (0, 0, 3.7), (1.1, 0.75, 1.1)
    hc, hr = (0, -0.3, 5.5), (0.46, 0.42, 0.44)
    LIMBS = []
    part("sphere", tc, tr, bas, seg=26, body=True)
    part("sphere", (0, 0.05, 2.65), (0.8, 0.55, 0.5), bas, seg=18, body=True)
    seg((0, -0.05, 4.6), (0, -0.2, 5.2), [0.38, 0.32], bas, n=4, verts=12, body=True)
    part("sphere", hc, hr, bas, seg=22, body=True)
    part("sphere", (0, -0.5, 5.2), (0.36, 0.28, 0.22), bas, seg=14, body=True)
    for s in (-1, 1):
        part("sphere", (s * 1.45, 0.0, 4.4), (0.62, 0.56, 0.55), bas, seg=16, body=True)
        seg((s * 1.5, 0, 4.3), (s * 1.85, -0.2, 3.05), [0.48, 0.42], bas, n=6, verts=14, body=True)
        seg((s * 1.85, -0.2, 3.05), (s * 1.8, -0.5, 1.8), [0.44, 0.38], bas, n=6, verts=14, body=True)
        part("sphere", (s * 1.78, -0.6, 1.4), (0.52, 0.52, 0.48), bas, seg=16, body=True)
        seg((s * 0.6, 0.0, 2.6), (s * 0.7, -0.1, 1.3), [0.52, 0.42], bas, n=6, verts=14, body=True)
        seg((s * 0.7, -0.1, 1.3), (s * 0.7, -0.15, 0.25), [0.42, 0.38], bas, n=6, verts=14, body=True)
        part("sphere", (s * 0.7, -0.4, 0.18), (0.52, 0.72, 0.2), bas, seg=14, body=True)
        LIMBS += [((s * 1.5, 0, 4.3), (s * 1.85, -0.2, 3.05), [0.48, 0.42]), ((s * 1.85, -0.2, 3.05), (s * 1.8, -0.5, 1.8), [0.44, 0.38]),
                  ((s * 0.6, 0.0, 2.6), (s * 0.7, -0.1, 1.3), [0.52, 0.42]), ((s * 0.7, -0.1, 1.3), (s * 0.7, -0.15, 0.25), [0.42, 0.38])]
    bo = make_body(0.04, 6300, disp=[("CLOUDS", 0.5, 0.05), ("CLOUDS", 0.14, 0.015)], sm=2, sm2=1)
    # Basalt-Platten und Lava-Adern auf den Gliedern
    for (p1, p2, rs) in LIMBS:
        c4 = lin(p1, p2)
        lava_pts(c4, rs, [0.2, 0.5, 0.8], rr(rng, 3, -0.9, 0.9), basd, (0.3, 0.26, 0.13))
        lava_pts(c4, rs, [0.35, 0.65], rr(rng, 2, -0.8, 0.8), lv, (0.3, 0.06, 0.06))
    for s in (-1, 1):
        dome((s * 1.5, 0, 4.55), (0.88, 0.78, 0.58), basd, seg=16)
        for kk in range(3):
            seg((s * (1.25 + 0.3 * kk), -0.1, 5.0 - 0.05 * kk), (s * (1.4 + 0.35 * kk), -0.1, 5.8 - 0.15 * kk), [0.17, 0.0], horn, n=4, verts=8)
        part("sphere", (s * 1.85, -0.45, 3.05), (0.26, 0.26, 0.26), lv, seg=10)
        eye(hc, hr, s * 0.17, 5.58, (0.12, 0.075, 0.07), yl, d, spin=-0.3 * s, sock=1.4)
        spot(hc, hr, front_d(hc, hr, s * 0.18, 5.72), (0.25, 0.09, 0.08), basd, spin=-0.35 * s, sink=0.3, kind="cube", bevel=0.02)
        curve3((s * 0.3, -0.2, 5.75), (s * 0.95, -0.2, 5.85), (s * 0.9, -0.2, 6.6), [0.2, 0.13, 0.0], horn, n=9, verts=8)
        seg((s * 0.6, 0.55, 4.4), (s * 0.7, 0.85, 5.4), [0.18, 0.0], basd, n=4, verts=8)
    # Brust: Lava-Kern, Platten, Adern
    scatter(tc, tr, 12, 0.2, 0.34, basd, rng, zmin=-0.5, flat=0.5, seg=8, back=False)
    spot(tc, tr, front_d(tc, tr, 0, 3.7), (0.42, 0.46, 0.16), lv, sink=0.5, seg=14)
    spot(tc, tr, front_d(tc, tr, 0, 3.7), (0.22, 0.26, 0.12), core, sink=0.4, seg=12)
    cracks_on(tc, tr, [(0.5, -0.6, 0.4), (-0.5, -0.6, 0.4), (0.4, -0.6, -0.5), (-0.4, -0.6, -0.5), (0.0, -0.6, 0.8), (0.9, -0.2, 0.1), (-0.9, -0.2, 0.1)], 7, 0.22, lv, 0.05, rng, wob=0.8)
    cracks_on((0, 0.05, 2.65), (0.8, 0.55, 0.5), [(0.3, -0.7, 0.0), (-0.3, -0.7, 0.2)], 4, 0.25, lv, 0.045, rng)
    # Gesicht
    spot(hc, hr, front_d(hc, hr, 0, 5.15), (0.24, 0.06, 0.09), lv, sink=0.4, seg=8)
    for i in range(7):
        x = (i - 3) * 0.06
        p, _ = surf(hc, hr, front_d(hc, hr, x, 5.2))
        seg((p.x, p.y + 0.01, p.z + 0.01), (p.x, p.y - 0.02, p.z - 0.1), [0.032, 0.0], bone, n=3, verts=6)
    cracks_on(hc, hr, [(0.4, -0.7, 0.5), (-0.4, -0.7, 0.5)], 4, 0.2, lv, 0.03, rng)
    return finish("SM_Monster_Feuertitan", 7.5, bo, tint=(0.03, 0.0, 0.03), seed=37.0, contrast=1.0, fscale=0.85)


# ---------------------------------------------------------------- 8 Daemonenfuerst (Boss)
def build_daemonenfuerst():
    begin()
    k = M()
    skin, basd, horn, lv, yl, d, bone, cloak, wm, core = k["blood"], k["basd"], k["hornd"], k["lava"], k["yellow"], k["dark"], k["bone"], k["cloak"], k["wingm"], k["core"]
    rng = random.Random(38)
    tc, tr = (0, -0.05, 3.25), (0.88, 0.55, 0.7)
    hc, hr = (0, -0.15, 4.35), (0.36, 0.38, 0.4)
    part("sphere", tc, tr, skin, seg=24, body=True)
    part("sphere", (0, 0.05, 2.45), (0.5, 0.38, 0.4), skin, seg=16, body=True)
    part("sphere", (0, 0.1, 2.1), (0.58, 0.42, 0.34), skin, seg=16, body=True)
    seg((0, 0, 3.7), (0, -0.1, 4.1), [0.3, 0.22], skin, n=4, verts=12, body=True)
    part("sphere", hc, hr, skin, seg=22, body=True)
    part("sphere", (0, -0.34, 4.12), (0.23, 0.21, 0.16), skin, seg=12, body=True)
    for s in (-1, 1):
        part("sphere", (s * 1.0, 0.0, 3.6), (0.36, 0.32, 0.32), skin, seg=14, body=True)
        seg((s * 0.35, 0.1, 2.1), (s * 0.5, -0.1, 1.35), [0.33, 0.24], skin, n=6, verts=12, body=True)
        seg((s * 0.5, -0.1, 1.35), (s * 0.45, 0.35, 0.7), [0.24, 0.17], skin, n=6, verts=10, body=True)
        seg((s * 0.45, 0.35, 0.7), (s * 0.45, 0.1, 0.1), [0.16, 0.14], skin, n=6, verts=10, body=True)
    seg((1.0, 0, 3.55), (1.4, -0.3, 2.9), [0.3, 0.24], skin, n=6, verts=12, body=True)
    seg((1.4, -0.3, 2.9), (1.25, -0.9, 3.25), [0.24, 0.19], skin, n=6, verts=12, body=True)
    part("sphere", (1.25, -1.0, 3.3), (0.21, 0.21, 0.21), skin, seg=12, body=True)
    seg((-1.0, 0, 3.55), (-1.4, -0.3, 2.9), [0.3, 0.24], skin, n=6, verts=12, body=True)
    seg((-1.4, -0.3, 2.9), (-1.3, -1.0, 3.2), [0.24, 0.19], skin, n=6, verts=12, body=True)
    part("sphere", (-1.3, -1.1, 3.25), (0.19, 0.22, 0.17), skin, seg=12, body=True)
    curve3((0, 0.3, 2.1), (0, 1.2, 1.2), (0.8, 1.6, 0.4), [0.17, 0.11, 0.0], skin, n=10, verts=8, body=True)
    bo = make_body(0.03, 7500, disp=[("CLOUDS", 0.35, 0.015)], sm=2, sm2=1)
    # Hufe, Ruestung, Hoerner
    for s in (-1, 1):
        part("sphere", (s * 0.45, 0.05, 0.08), (0.19, 0.27, 0.11), basd, seg=10)
        dome((s * 1.0, 0.0, 3.8), (0.52, 0.47, 0.34), basd, seg=14)
        for kk in range(3):
            seg((s * (0.8 + 0.18 * kk), -0.05, 4.05), (s * (0.95 + 0.25 * kk), -0.05, 4.65 - 0.1 * kk), [0.1, 0.0], horn, n=4, verts=8)
        curve3((s * 0.3, -0.1, 4.5), (s * 1.05, -0.15, 4.55), (s * 0.95, -0.4, 5.45), [0.17, 0.11, 0.0], horn, n=10, verts=8)
        curve3((s * 0.15, -0.15, 4.65), (s * 0.3, -0.15, 5.0), (s * 0.2, -0.2, 5.4), [0.1, 0.065, 0.0], horn, n=6, verts=8)
        eye(hc, hr, s * 0.14, 4.43, (0.1, 0.065, 0.06), yl, d, spin=-0.35 * s, sock=1.4)
        spot(hc, hr, front_d(hc, hr, s * 0.15, 4.54), (0.21, 0.07, 0.06), basd, spin=-0.4 * s, sink=0.3)
    part("cube", (0, -0.4, 1.9), (0.3, 0.04, 0.42), basd, rot=(R(8), 0, 0), bevel=0.04)
    part("cube", (0, 0.0, 2.3), (0.56, 0.4, 0.07), basd, bevel=0.03)
    # Gesicht
    spot(hc, hr, front_d(hc, hr, 0, 4.05), (0.16, 0.05, 0.06), lv, sink=0.4, seg=8)
    for i in range(6):
        x = (i - 2.5) * 0.045
        p, _ = surf(hc, hr, front_d(hc, hr, x, 4.1))
        seg((p.x, p.y, p.z + 0.01), (p.x, p.y - 0.01, p.z - 0.08), [0.024, 0.0], bone, n=3, verts=6)
    # Flammen-Siegel auf der Brust: Ring + Dreizack-Rune
    sd = []
    for i in range(21):
        a = 2 * math.pi * i / 20
        sd.append(front_d(tc, tr, 0.4 * math.cos(a), 3.3 + 0.4 * math.sin(a)))
    crack(tc, tr, sd, lv, 0.032, sub=1)
    for pts in (((0.0, -0.28), (0.0, 0.26)), ((-0.19, 0.24), (-0.14, 0.0), (0.0, -0.12), (0.14, 0.0), (0.19, 0.24))):
        crack(tc, tr, [front_d(tc, tr, px, 3.3 + pz) for px, pz in pts], lv, 0.032, sub=4)
    spot(tc, tr, front_d(tc, tr, 0, 3.3), (0.08, 0.08, 0.08), core, sink=0.3, seg=8)
    cracks_on(tc, tr, [(0.8, -0.4, 0.5), (-0.8, -0.4, 0.5)], 4, 0.2, lv, 0.028, rng)
    # Schwert (rechts): dunkle Klinge mit Glut-Kern
    part("cube", (1.25, -1.0, 4.55), (0.1, 0.03, 1.25), basd, bevel=0.015)
    part("cube", (1.25, -1.03, 4.55), (0.04, 0.014, 1.15), lv, bevel=0.0)
    part("cube", (1.25, -1.0, 3.55), (0.42, 0.055, 0.07), horn, bevel=0.02)
    part("sphere", (1.25, -1.0, 3.0), (0.08, 0.08, 0.08), horn, seg=8)
    part("sphere", (-1.3, -1.35, 3.8), (0.26, 0.26, 0.26), yl, seg=14)
    claws((-1.3, -1.2, 3.25), (0, -1, 0.15), 4, 0.07, 0.3, 0.035, horn, curl=0.05)
    # Umhang
    la, lb = [], []
    for i in range(9):
        u = i / 8.0
        x = -1.1 + 2.2 * u
        la.append((x * 0.85, 0.42 + 0.1 * math.sin(math.pi * u), 3.95))
        lb.append((x * 1.25, 0.95, 0.6 + 0.12 * math.sin(i * 1.7)))
    sheet(la, lb, cloak, th=0.07, flip=False)
    # Fluegel mit dunkler Flughaut
    for s in (-1, 1):
        S, E, W = (s * 0.4, 0.4, 3.6), (s * 1.9, 0.4, 5.0), (s * 3.0, 0.65, 4.5)
        tips = [(s * 4.5, 0.5, 5.4), (s * 4.7, 0.7, 3.7), (s * 4.0, 0.85, 2.4), (s * 2.6, 0.95, 1.9)]
        wing(S, E, W, tips, (s * 0.5, 0.5, 3.4), (s * 0.6, 0.9, 2.0), horn, wm, s, rad=(0.22, 0.16, 0.12), lift=0.45, fr=0.1, th=0.07)
        part("sphere", W, (0.16, 0.16, 0.16), lv, seg=10)
    return finish("SM_Monster_Daemonenfuerst", 10.5, bo, tint=(0.03, 0.0, -0.02), seed=38.0, contrast=1.0, fscale=1.0)


BUILDERS = [("lavawurm", build_lavawurm), ("feuerimp", build_feuerimp), ("magmakrabbe", build_magmakrabbe), ("aschegeist", build_aschegeist),
            ("salamander", build_salamander), ("hoellenhund", build_hoellenhund), ("feuertitan", build_feuertitan), ("daemonenfuerst", build_daemonenfuerst)]
result = {}
for key, fn in BUILDERS:
    if ONLY is None or key in ONLY:
        result[key] = fn()

bpy.ops.wm.save_mainfile()
