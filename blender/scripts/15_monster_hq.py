import bpy
import bmesh
import math
import random
from mathutils import Vector, Matrix, noise
from mathutils.bvhtree import BVHTree

# 15_monster_hq.py - Pump & Smash: 8 Monster, Dark-Fantasy HQ (glatter, detaillierter als v14)
# Technik: Primitive + gebogene Roehren (tube) -> join -> feines VOXEL-Remesh (0.03) -> Smooth ->
# Displace (Relief) -> Smooth -> Decimate; Details danach (abgeschrägte Platten, Hoerner, Zaehne);
# Vertex-Farben mit Raycast-AO + Kavitaet + hochfrequentem Noise; Smooth-by-Angle; Mesh-Bereinigung.
# Teil-Neubau: scene["hq_only"] = "schleim,steintroll" (Komma-Liste), leer = alle.

bpy.ops.wm.save_mainfile()
_a = bpy.context.active_object
if _a is not None and _a.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")

COL = bpy.data.collections["COL_Export"]
R = math.radians


def find_lc(lc, name):
    if lc.name == name:
        return lc
    for ch in lc.children:
        r = find_lc(ch, name)
        if r is not None:
            return r
    return None


# neue Primitive sollen in COL_Export landen (nicht in COL_Waffen); Reste frueherer Laeufe entfernen
bpy.context.view_layer.active_layer_collection = find_lc(bpy.context.view_layer.layer_collection, "COL_Export")
for _ob in list(bpy.data.objects):
    if _ob.name.startswith(("hq_tmp", "wing_tmp", "Sphere", "Cylinder", "Icosphere", "Cube")):
        _me = _ob.data
        bpy.data.objects.remove(_ob, do_unlink=True)
        if _me is not None and _me.users == 0:
            bpy.data.meshes.remove(_me)
BODY = []
DET = []
MATS = {}
TEX = {}
_o = bpy.context.scene.get("hq_only", "")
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
    me = bpy.data.meshes.new("hq_tmp")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(m)
    ob = bpy.data.objects.new("hq_tmp", me)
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
        t = bpy.data.textures.get("DF_" + key) or bpy.data.textures.new("DF_" + key, type=kind)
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
    ob.location = (x, 0, 0)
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
    return mat("MAT_DF_Dark", (0.03, 0.03, 0.03), 0.7, vc=0.0)


def eye(c, r, x, z, size, glow, dark, spin=0.0, sock=1.5, sink=0.4):
    """Tiefe dunkle Augenhoehle + leuchtendes Auge davor."""
    spot(c, r, front_d(c, r, x, z), (size[0] * sock, size[1] * sock, size[2] * 1.6), dark, spin=spin, sink=0.75, seg=10)
    spot(c, r, front_d(c, r, x, z), size, glow, spin=spin, sink=sink, seg=10)


# ---------------------------------------------------------------- 1 Schleim: giftiger Moorschlamm
def build_schleim():
    begin()
    ooze = mat("MAT_DF_Ooze", (0.34, 0.46, 0.12), 0.1, vc=0.9)
    scum = mat("MAT_DF_Scum", (0.5, 0.42, 0.2), 0.6)
    bone = mat("MAT_DF_Bone", (0.78, 0.7, 0.52), 0.6)
    dark = dark_mat()
    glow = mat("MAT_DF_Toxic_Glow", (0.5, 1.0, 0.05), 0.3, emit=2.6)
    c, r = (0, 0.05, 0.95), (1.15, 1.0, 0.85)
    part("sphere", (0, 0, 0.5), (1.35, 1.2, 0.5), ooze, seg=24, body=True)
    part("sphere", c, r, ooze, seg=24, body=True)
    part("sphere", (-0.1, 0, 1.7), (0.7, 0.65, 0.55), ooze, seg=20, body=True)
    part("sphere", (0.2, -0.05, 2.1), (0.4, 0.38, 0.35), ooze, seg=16, body=True)
    for x, y in ((1.0, -0.6), (-0.95, -0.65), (0.1, -0.95), (-1.15, 0.2), (1.1, 0.3), (0.5, 1.0), (-0.7, 0.9), (0.9, -1.0), (-0.3, -1.1)):
        part("sphere", (x, y, 0.3), (0.5, 0.45, 0.3), ooze, seg=14, body=True)
    for (x1, y1), (x2, y2) in (((0.5, -0.55), (0.8, -0.8)), ((-0.65, -0.5), (-0.9, -0.75)), ((0.0, -0.6), (0.1, -0.95)), ((1.0, 0.1), (1.25, 0.2))):
        seg((x1, y1, 1.65), (x2, y2, 0.25), [0.16, 0.2, 0.34], ooze, n=6, bend=(0.0, -0.15, 0.0), body=True)
    rng = random.Random(11)
    scatter(c, r, 12, 0.1, 0.22, ooze, rng, zmin=0.0, flat=0.9, seg=12, back=False, body=True)
    b = make_body(0.03, 10500, disp=[("CLOUDS", 0.5, 0.07), ("CLOUDS", 0.16, 0.014)])
    # Schaedel mit echten Augenhoehlen (Boolean), halb im Schleim versunken
    sk = part("sphere", (-0.5, -0.9, 1.05), (0.34, 0.34, 0.3), bone, seg=24)
    DET.remove(sk)
    cuts = []
    for s in (-1, 1):
        cuts.append(part("sphere", (-0.5 + s * 0.125, -1.17, 1.08), (0.1, 0.13, 0.1), bone, seg=14))
    cuts.append(part("sphere", (-0.5, -1.2, 0.9), (0.04, 0.09, 0.07), bone, seg=10))
    for cu in cuts:
        DET.remove(cu)
    sel(sk)
    for cu in cuts:
        md = add_mod(sk, "BOOLEAN")
        md.object = cu
        md.operation = "DIFFERENCE"
        md.solver = "EXACT"
        apply_last(sk, md)
    for cu in cuts:
        me0 = cu.data
        bpy.data.objects.remove(cu, do_unlink=True)
        bpy.data.meshes.remove(me0)
    DET.append(sk)
    part("sphere", (-0.5, -1.0, 0.82), (0.2, 0.2, 0.13), bone, seg=16)
    for s in (-1, 1):
        part("sphere", (-0.5 + s * 0.125, -1.08, 1.08), (0.075, 0.05, 0.08), dark, seg=10)
        part("sphere", (-0.5 + s * 0.125, -1.11, 1.08), (0.03, 0.02, 0.03), glow, seg=8)
    for i in range(6):
        x = -0.5 + (i - 2.5) * 0.065
        seg((x, -1.17, 0.78), (x, -1.2, 0.69), [0.028, 0.012], bone, n=3, verts=6)
    # Knochenarm mit Hand
    seg((0.5, -0.95, 1.5), (0.95, -0.55, 2.0), [0.07, 0.085], bone, n=5, verts=8)
    part("sphere", (0.98, -0.52, 2.04), (0.11, 0.11, 0.11), bone, seg=10)
    part("sphere", (0.92, -0.58, 1.98), (0.1, 0.1, 0.1), bone, seg=10)
    for a, bb, cc in (((1.0, -0.5, 0.75), (1.25, -0.4, 1.1), (1.27, -0.05, 1.45)), ((1.05, -0.3, 0.7), (1.3, -0.1, 1.05), (1.25, 0.25, 1.35))):
        curve3(a, bb, cc, [0.075, 0.065, 0.04], bone, n=6, verts=8)
    # Glimmen-Augen im Schleimkopf, Blasen, Schaum
    c2, r2 = (-0.1, 0, 1.7), (0.7, 0.65, 0.55)
    for sx in (-1, 1):
        spot(c2, r2, front_d(c2, r2, -0.1 + sx * 0.24, 1.8), (0.13, 0.085, 0.07), glow, spin=-0.4 * sx, sink=0.5, seg=10)
        spot(c2, r2, front_d(c2, r2, -0.1 + sx * 0.24, 1.95), (0.22, 0.08, 0.1), ooze, spin=-0.3 * sx, sink=0.2, seg=10)
    scatter(c, r, 8, 0.09, 0.16, glow, rng, zmin=0.1, flat=0.9, seg=14, back=False, sink=0.5)
    scatter(c, r, 5, 0.25, 0.4, scum, rng, zmin=0.5, flat=0.25, seg=8, kind="ico")
    return finish("SM_Monster_Schleim", -10.5, b, tint=(-0.1, 0.1, -0.25), seed=1.0, contrast=0.9)


# ---------------------------------------------------------------- 2 Pilzgolem: verrottender Pilzriese
def build_pilz():
    begin()
    stem = mat("MAT_DF_Fungus_Flesh", (0.58, 0.5, 0.38), 0.85)
    cap = mat("MAT_DF_Cap", (0.62, 0.22, 0.15), 0.5)
    gill = mat("MAT_DF_Gills", (0.5, 0.38, 0.28), 0.9)
    shelf = mat("MAT_DF_Shelf", (0.85, 0.55, 0.22), 0.7)
    moss = mat("MAT_DF_Moss", (0.24, 0.4, 0.1), 0.95)
    pale = mat("MAT_DF_Mycelium", (0.85, 0.82, 0.7), 0.9, vc=0.6)
    glow = mat("MAT_DF_Spore_Glow", (0.2, 1.0, 0.4), 0.3, emit=2.6)
    dark = dark_mat()
    tc, tr = (0, 0, 1.4), (0.72, 0.56, 0.85)
    part("sphere", tc, tr, stem, seg=24, body=True)
    part("sphere", (0, -0.1, 0.95), (0.68, 0.6, 0.55), stem, seg=20, body=True)
    part("sphere", (0, 0.0, 2.3), (0.5, 0.45, 0.3), stem, seg=14, body=True)
    for sx in (-1, 1):
        seg((sx * 0.38, 0, 1.0), (sx * 0.42, -0.05, 0.3), [0.4, 0.34, 0.34], stem, n=5, body=True)
        part("sphere", (sx * 0.42, -0.18, 0.2), (0.4, 0.52, 0.2), stem, seg=14, body=True)
        part("sphere", (sx * 0.72, 0.0, 2.0), (0.34, 0.34, 0.32), stem, seg=14, body=True)
        seg((sx * 0.75, 0, 1.95), (sx * 1.0, -0.2, 1.2), [0.27, 0.3, 0.24], stem, n=5, body=True)
        seg((sx * 1.0, -0.2, 1.2), (sx * 1.05, -0.5, 0.55), [0.24, 0.27, 0.3], stem, n=5, body=True)
        part("sphere", (sx * 1.07, -0.55, 0.42), (0.36, 0.34, 0.3), stem, seg=14, body=True)
        for k in (-1, 0, 1):
            part("sphere", (sx * 1.07 + k * 0.17, -0.8, 0.34), (0.11, 0.13, 0.1), stem, seg=10, body=True)
        # Gesichtsplastik: Brauen, Wangen, Nase (verschmolzen)
        spot(tc, tr, front_d(tc, tr, sx * 0.23, 2.13), (0.22, 0.075, 0.09), stem, spin=0.45 * sx, sink=0.1, seg=12, body=True)
        spot(tc, tr, front_d(tc, tr, sx * 0.34, 1.74), (0.17, 0.12, 0.1), stem, sink=0.2, seg=12, body=True)
    spot(tc, tr, front_d(tc, tr, 0, 1.9), (0.09, 0.17, 0.1), stem, sink=0.2, seg=12, body=True)
    rng = random.Random(5)
    scatter(tc, tr, 14, 0.05, 0.11, stem, rng, zmin=-0.1, flat=0.7, seg=10, body=True)
    b = make_body(0.03, 9500, disp=[("CLOUDS", 0.45, 0.09), ("CLOUDS", 0.14, 0.014)])
    # Hut: eigener Remesh mit Beulen
    cc, cr = (0, 0.05, 2.6), (1.3, 1.18, 0.78)
    n0 = len(DET)
    dome(cc, cr, cap, seg=28)
    part("cyl", (0, 0.05, 2.6), (1.28, 1.14, 0.05), gill, seg=20, verts=28)
    cobs = DET[n0:]
    del DET[n0:]
    capo = make_body(0.035, 4500, disp=[("CLOUDS", 0.4, 0.08), ("VORONOI", 0.22, 0.03)], objs=cobs)
    me = capo.data
    while len(me.materials) < 2:
        me.materials.append(gill)
    for p in me.polygons:
        p.material_index = 1 if p.normal.z < -0.35 else 0
    DET.append(capo)
    scatter(cc, cr, 9, 0.12, 0.22, pale, rng, zmin=0.35, flat=0.35, seg=16, sink=0.5)
    scatter(cc, cr, 4, 0.1, 0.15, glow, rng, zmin=0.3, flat=0.6, seg=12, sink=0.5)
    scatter(cc, cr, 3, 0.2, 0.3, moss, rng, zmin=0.4, flat=0.2, seg=8, kind="ico")
    # Gesicht
    for sx in (-1, 1):
        eye(tc, tr, sx * 0.23, 2.0, (0.15, 0.1, 0.08), glow, dark, spin=0.2 * sx, sock=1.35)
    spot(tc, tr, front_d(tc, tr, 0, 1.6), (0.3, 0.07, 0.08), dark, seg=10, sink=0.7)
    for x in (-0.18, -0.09, 0.0, 0.09, 0.18):
        p, _ = surf(tc, tr, front_d(tc, tr, x, 1.64))
        seg((p.x, p.y - 0.01, p.z), (p.x, p.y - 0.03, p.z - 0.09), [0.028, 0.0], pale, n=3, verts=6)
    # Baumpilze, Moos, Myzel
    for d, s, m in (((0.95, 0.0, 0.35), 0.34, shelf), ((-0.95, 0.2, 0.0), 0.3, shelf), ((0.9, 0.55, -0.2), 0.26, pale), ((-0.85, -0.45, 0.45), 0.25, shelf),
                    ((0.7, -0.7, 0.8), 0.2, pale), ((0.0, 1.0, 0.3), 0.32, shelf), ((-0.5, 0.9, 0.0), 0.26, pale), ((0.35, 0.9, -0.3), 0.28, shelf)):
        spot(tc, tr, d, (s, 0.07, s * 0.85), m, seg=12, sink=0.45)
    for d, c0, r0 in (((-0.8, -0.2, 0.2), tc, tr), ((0.6, 0.2, 1.0), tc, tr), ((0.0, 0.85, 0.5), tc, tr)):
        spot(c0, r0, d, (0.32, 0.26, 0.08), moss, kind="ico", seg=8)
    for sx in (-1, 1):
        spot((sx * 0.75, 0, 2.0), (0.34, 0.34, 0.32), (sx * 0.3, 0.0, 1.0), (0.26, 0.22, 0.08), moss, kind="ico", seg=8)
        spot((sx * 1.07, -0.55, 0.42), (0.36, 0.34, 0.3), (sx * 0.8, -0.2, 0.5), (0.15, 0.06, 0.15), shelf, seg=10)
    return finish("SM_Monster_Pilzgolem", -7.5, b, tint=(0.15, 0.0, -0.1), seed=2.0, fscale=0.92)


# ---------------------------------------------------------------- 3 Steintroll: Basalt-Koloss
def build_troll():
    begin()
    rock = mat("MAT_DF_Basalt", (0.31, 0.3, 0.32), 0.92)
    plate = mat("MAT_DF_Basalt_Plate", (0.44, 0.41, 0.36), 0.88)
    moss = mat("MAT_DF_Moss", (0.24, 0.4, 0.1), 0.95)
    glow = mat("MAT_DF_Troll_Eye", (1.0, 0.3, 0.0), 0.3, emit=2.6)
    bone = mat("MAT_DF_Bone", (0.78, 0.7, 0.52), 0.6)
    dark = dark_mat()
    tc, tr = (0, 0.05, 1.55), (1.0, 0.8, 0.85)
    hc, hr = (0, -0.55, 2.25), (0.42, 0.4, 0.38)
    part("sphere", tc, tr, rock, body=True, seg=24)
    part("sphere", (0, 0.1, 0.95), (0.75, 0.65, 0.5), rock, body=True, seg=20)
    part("sphere", hc, hr, rock, body=True, seg=20)
    part("sphere", (0, -0.72, 1.98), (0.4, 0.3, 0.2), rock, body=True, seg=16)
    part("sphere", (0, 0.5, 2.0), (0.8, 0.6, 0.5), rock, body=True, seg=20)
    spot(hc, hr, front_d(hc, hr, 0, 2.36), (0.42, 0.11, 0.1), rock, sink=0.1, seg=14, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 1.1, 0, 2.1), (0.58, 0.52, 0.46), rock, body=True, seg=20)
        part("sphere", (sx * 1.2, 0.1, 2.45), (0.34, 0.3, 0.26), rock, body=True, seg=14)
        seg((sx * 1.15, 0, 1.9), (sx * 1.3, -0.2, 1.0), [0.38, 0.46, 0.4], rock, n=6, body=True)
        part("sphere", (sx * 1.35, -0.3, 0.55), (0.52, 0.5, 0.46), rock, body=True, seg=20)
        for k in (-1, 0, 1):
            part("sphere", (sx * 1.35 + k * 0.2, -0.65, 0.5), (0.17, 0.17, 0.15), rock, body=True, seg=10)
        seg((sx * 0.45, 0.05, 0.95), (sx * 0.5, -0.05, 0.3), [0.4, 0.46, 0.4], rock, n=5, body=True)
        part("sphere", (sx * 0.5, -0.2, 0.2), (0.46, 0.58, 0.22), rock, body=True, seg=16)
        spot(hc, hr, front_d(hc, hr, sx * 0.24, 2.08), (0.13, 0.12, 0.1), rock, sink=0.2, seg=10, body=True)
    rng = random.Random(9)
    for k in range(6):
        p, n = surf((0, 0.5, 2.0), (0.8, 0.6, 0.5), (rng.uniform(-0.6, 0.6), rng.uniform(0.1, 0.5), 1.0))
        seg(p - n * 0.1, p + n * rng.uniform(0.35, 0.55), [0.15, 0.0], rock, n=4, verts=8, body=True)
    b = make_body(0.035, 11000, disp=[("CLOUDS", 0.55, 0.2), ("VORONOI", 0.34, 0.1), ("CLOUDS", 0.12, 0.02)], sm=3)
    # Gesicht: tiefe Hoehlen, leuchtende Augen, Hauer
    for sx in (-1, 1):
        eye(hc, hr, sx * 0.17, 2.24, (0.14, 0.085, 0.07), glow, dark, spin=-0.25 * sx, sock=1.45)
        curve3((sx * 0.2, -0.78, 1.85), (sx * 0.3, -0.88, 2.2), (sx * 0.24, -0.78, 2.55), [0.08, 0.065, 0.0], bone, n=8, verts=8)
        curve3((sx * 0.3, -0.5, 2.6), (sx * 0.45, -0.5, 2.85), (sx * 0.34, -0.45, 3.1), [0.11, 0.07, 0.0], rock, n=6, verts=8)
    spot(hc, hr, front_d(hc, hr, 0, 2.02), (0.2, 0.045, 0.05), dark, seg=10, sink=0.6)
    for k in range(4):
        x = (k - 1.5) * 0.09
        p, _ = surf(hc, hr, front_d(hc, hr, x, 2.04))
        seg((p.x, p.y, p.z + 0.02), (p.x, p.y - 0.01, p.z - 0.06), [0.026, 0.0], bone, n=3, verts=6)
    # Platten (flache, gerundete Steinschilde), Risse mit Lava, Moos
    for d, s, sp in (((0.6, -1.0, -0.1), (0.3, 0.22, 0.09), 0.3), ((-0.6, -1.0, -0.15), (0.3, 0.24, 0.09), -0.4), ((0.0, -1.0, -0.5), (0.34, 0.22, 0.08), 0.0),
                     ((1.0, -0.2, 0.2), (0.3, 0.26, 0.08), 0.8), ((-1.0, -0.1, 0.2), (0.3, 0.26, 0.08), -0.7), ((0.0, 1.0, 0.5), (0.45, 0.35, 0.09), 0.2), ((0.5, 0.8, 0.0), (0.36, 0.28, 0.09), 0.5), ((-0.5, 0.8, -0.1), (0.36, 0.28, 0.09), -0.5)):
        spot(tc, tr, d, s, plate, kind="sphere", spin=sp, sink=0.45, seg=14)
    for sx in (-1, 1):
        spot((sx * 1.1, 0, 2.1), (0.58, 0.52, 0.46), (sx * 0.35, 0, 1), (0.3, 0.26, 0.09), plate, kind="sphere", spin=0.3 * sx, seg=14, sink=0.45)
        spot((sx * 1.35, -0.3, 0.55), (0.52, 0.5, 0.46), (sx * 0.3, -1, 0.3), (0.18, 0.14, 0.06), plate, kind="sphere", seg=12)
        spot((sx * 0.5, 0.05, 0.95), (0.4, 0.4, 0.4), (sx * 0.6, -1, 0.0), (0.18, 0.18, 0.06), plate, kind="sphere", seg=12)
        spot((sx * 1.1, 0, 2.1), (0.58, 0.52, 0.46), (sx * 0.1, 0.2, 1), (0.34, 0.3, 0.08), moss, kind="ico", seg=8)
    for k, (x, z, sp) in enumerate(((-0.45, 1.5, 0.5), (0.3, 1.2, -0.4), (0.55, 1.75, 0.8), (-0.2, 1.0, 0.0), (0.0, 1.9, 1.1))):
        spot(tc, tr, front_d(tc, tr, x, z), (0.03, 0.2, 0.04), glow, spin=sp, sink=0.35, seg=8)
    spot(tc, tr, (0, 0.9, 0.6), (0.5, 0.4, 0.08), moss, kind="ico", seg=8)
    spot(hc, hr, (0.1, 0.2, 1), (0.26, 0.22, 0.08), moss, kind="ico", seg=8)
    for k in range(8):
        p, n = surf(tc, tr, (rng.uniform(-0.7, 0.7), rng.uniform(0.3, 1.0), rng.uniform(0.3, 1.0)))
        seg(p, p + Vector((0, 0.1, 0.25)) + n * 0.08, [0.05, 0.0], moss, n=3, verts=6)
    return finish("SM_Monster_Steintroll", -4.5, b, tint=(0.0, 0.03, -0.05), seed=3.0, contrast=1.2, fscale=0.88)


# ---------------------------------------------------------------- 4 Glutkaefer: Magma-Kaefer
def build_kaefer():
    begin()
    shell = mat("MAT_DF_Chitin", (0.2, 0.19, 0.23), 0.3, metal=0.2, vc=0.85)
    horn = mat("MAT_DF_Chitin_Horn", (0.45, 0.2, 0.09), 0.45, vc=0.9)
    ember = mat("MAT_DF_Magma", (1.0, 0.12, 0.0), 0.4, emit=2.4)
    dark = dark_mat()
    sc, sr = (0, 0.55, 1.4), (1.05, 1.4, 0.95)
    hc, hr = (0, -1.55, 0.95), (0.55, 0.52, 0.45)
    part("sphere", sc, sr, shell, seg=28, body=True)
    part("sphere", (0, -0.85, 1.1), (0.82, 0.72, 0.6), shell, seg=24, body=True)
    part("sphere", hc, hr, shell, seg=24, body=True)
    for sx in (-1, 1):
        for y in (-0.75, 0.15, 1.05):
            seg((sx * 0.75, y, 1.05), (sx * 1.45, y - 0.1, 1.65), [0.26, 0.3, 0.24], shell, n=5, body=True)
            part("sphere", (sx * 1.45, y - 0.1, 1.65), (0.27, 0.27, 0.27), shell, seg=14, body=True)
            seg((sx * 1.45, y - 0.1, 1.65), (sx * 1.78, y - 0.05, 0.12), [0.22, 0.2, 0.1], shell, n=6, bend=(sx * 0.1, 0, 0.0), body=True)
            part("sphere", (sx * 1.8, y - 0.06, 0.1), (0.2, 0.26, 0.1), shell, seg=10, body=True)
        part("sphere", (sx * 0.55, -1.75, 1.2), (0.2, 0.22, 0.18), shell, seg=12, body=True)
    for k in range(4):
        part("sphere", (0, -0.2 + k * 0.5, 2.3 - 0.1 * k), (0.12, 0.1, 0.05), shell, seg=8, body=True)
    b = make_body(0.03, 10500, disp=[("CLOUDS", 0.3, 0.05), ("VORONOI", 0.14, 0.012)])
    # Horn und Mandibeln
    curve3((0, -1.55, 1.15), (0, -2.1, 1.7), (0, -1.8, 2.55), [0.19, 0.14, 0.02], horn, n=10, verts=10)
    for sx in (-1, 1):
        curve3((sx * 0.22, -1.95, 0.8), (sx * 0.75, -2.35, 0.7), (sx * 0.28, -2.75, 0.6), [0.14, 0.11, 0.0], horn, n=9, verts=8)
        for k in range(3):
            seg((sx * (0.3 + 0.1 * k), -2.3 - 0.12 * k, 0.72), (sx * (0.18 + 0.05 * k), -2.35 - 0.12 * k, 0.9 + 0.04 * k), [0.04, 0.0], horn, n=3, verts=6)
        curve3((sx * 0.2, -1.85, 1.45), (sx * 0.7, -2.1, 2.1), (sx * 0.9, -1.9, 2.7), [0.045, 0.03, 0.01], shell, n=8, verts=6)
        eye(hc, hr, sx * 0.3, 1.1, (0.12, 0.085, 0.08), ember, dark, spin=0.5 * sx, sock=1.4)
        spot(hc, hr, front_d(hc, hr, sx * 0.3, 1.26), (0.22, 0.09, 0.12), shell, spin=0.4 * sx, sink=0.2, seg=10)
        for y in (-0.75, 0.15, 1.05):
            part("sphere", (sx * 1.45, y - 0.1, 1.65), (0.2, 0.2, 0.2), ember, seg=10)
            curve3((sx * 1.72, y - 0.06, 0.45), (sx * 1.95, y - 0.06, 0.2), (sx * 1.82, y - 0.06, 0.0), [0.07, 0.05, 0.0], horn, n=5, verts=6)
            seg((sx * 1.2, y - 0.08, 1.7), (sx * 1.3, y - 0.08, 2.1), [0.07, 0.0], horn, n=3, verts=6)
    part("sphere", (0, -2.1, 0.7), (0.12, 0.14, 0.08), ember, seg=10)
    # Magma-Risse auf Fluegeldecken, Halsschild, Kopf
    for z in (1.3, 1.1, 0.9, 0.7, 0.5):
        spot(sc, sr, (0, -1.0, z), (0.05, 0.05, 0.16), ember, seg=8, sink=0.5)
    for sx in (-1, 1):
        for x, z, sp, ln in ((0.3, 1.2, 0.5, 0.18), (0.5, 0.9, -0.6, 0.2), (0.7, 1.1, 0.9, 0.17), (0.35, 0.6, 0.2, 0.17), (0.8, 0.6, -0.3, 0.16), (0.55, 1.35, 1.1, 0.14), (0.9, 0.85, 0.7, 0.14)):
            spot(sc, sr, (sx * x, -1.0, z), (0.055, ln * 1.4, 0.06), ember, spin=sp * sx, seg=8, sink=0.75)
        for xx, zz, sp in ((0.45, 0.6, 0.5), (0.15, 1.0, -0.5), (0.55, 1.15, 0.2)):
            spot((0, -0.85, 1.1), (0.82, 0.72, 0.6), (sx * xx, -0.5, zz), (0.05, 0.2, 0.05), ember, spin=sp * sx, seg=8, sink=0.75)
        spot(hc, hr, front_d(hc, hr, sx * 0.12, 1.35), (0.04, 0.16, 0.04), ember, spin=0.4 * sx, seg=8, sink=0.5)
        curve3((sx * 0.6, 1.5, 1.3), (sx * 0.8, 1.9, 1.3), (sx * 0.75, 2.15, 0.85), [0.15, 0.1, 0.0], horn, n=7, verts=8)
    spot((0, -0.85, 1.1), (0.82, 0.72, 0.6), (0, -0.6, -0.1), (0.35, 0.06, 0.07), ember, seg=10, sink=0.5)
    return finish("SM_Monster_Glutkaefer", -1.5, b, tint=(0.0, -0.02, 0.05), seed=4.0, contrast=0.7, fscale=0.95)


# ---------------------------------------------------------------- 5 Moorkroete: Riesenkroete
def build_kroete():
    begin()
    skin = mat("MAT_DF_Toad_Skin", (0.5, 0.5, 0.2), 0.28)
    wart = mat("MAT_DF_Toad_Wart", (0.34, 0.28, 0.12), 0.5)
    belly = mat("MAT_DF_Toad_Belly", (0.8, 0.74, 0.5), 0.45)
    eyem = mat("MAT_DF_Toad_Eye", (0.95, 0.65, 0.1), 0.3, emit=1.6)
    moss = mat("MAT_DF_Moss", (0.24, 0.4, 0.1), 0.95)
    dark = dark_mat()
    tc, tr = (0, 0.1, 1.0), (1.35, 1.15, 0.95)
    hc, hr = (0, -0.65, 1.25), (1.15, 0.8, 0.55)
    part("sphere", tc, tr, skin, seg=28, body=True)
    part("sphere", hc, hr, skin, seg=28, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 0.58, -0.75, 1.75), (0.32, 0.3, 0.27), skin, seg=16, body=True)
        part("sphere", (sx * 0.85, -0.1, 1.5), (0.42, 0.5, 0.3), skin, seg=16, body=True)
        part("sphere", (sx * 1.1, 0.5, 0.65), (0.6, 0.9, 0.65), skin, seg=18, body=True)
        part("sphere", (sx * 1.2, -0.3, 0.12), (0.5, 0.65, 0.12), skin, seg=14, body=True)
        for dx in (-0.28, 0, 0.28):
            seg((sx * 1.2 + dx, -0.7, 0.1), (sx * 1.2 + dx * 1.3, -1.0, 0.08), [0.11, 0.09], skin, n=4, verts=8, body=True)
        seg((sx * 0.85, -0.6, 1.1), (sx * 1.0, -1.0, 0.2), [0.3, 0.3, 0.22], skin, n=5, body=True)
        part("sphere", (sx * 1.0, -1.1, 0.12), (0.3, 0.35, 0.12), skin, seg=12, body=True)
        for dx in (-0.2, 0, 0.2):
            seg((sx * 1.0 + dx * 0.6, -1.15, 0.1), (sx * 1.0 + dx * 1.3, -1.45, 0.08), [0.085, 0.07], skin, n=4, verts=8, body=True)
            part("sphere", (sx * 1.0 + dx * 1.3, -1.47, 0.09), (0.08, 0.09, 0.07), skin, seg=8, body=True)
        part("sphere", (sx * 0.95, 0.15, 1.75), (0.3, 0.45, 0.18), skin, seg=14, body=True)
        # Augenlider-Wulst
        part("sphere", (sx * 0.58, -0.82, 1.9), (0.3, 0.26, 0.14), skin, seg=14, body=True)
    rng = random.Random(21)
    scatter(tc, tr, 36, 0.06, 0.14, skin, rng, zmin=0.0, flat=0.8, seg=10, body=True)
    scatter(hc, hr, 10, 0.05, 0.1, skin, rng, zmin=0.2, flat=0.8, seg=10, back=False, body=True)
    for sx in (-1, 1):
        scatter((sx * 1.1, 0.5, 0.65), (0.6, 0.9, 0.65), 6, 0.06, 0.11, skin, rng, zmin=0.0, flat=0.8, seg=10, body=True)
    b = make_body(0.03, 10500, disp=[("CLOUDS", 0.4, 0.07), ("VORONOI", 0.2, 0.025)])
    for sx in (-1, 1):
        c = (sx * 0.58, -0.97, 1.78)
        part("sphere", c, (0.17, 0.12, 0.16), eyem, seg=14)
        part("sphere", (c[0], c[1] - 0.1, c[2]), (0.028, 0.03, 0.13), dark, seg=8)
        dome((c[0], c[1] + 0.02, c[2] + 0.01), (0.22, 0.2, 0.2), skin, seg=14)
        spot((sx * 0.58, -0.75, 1.75), (0.32, 0.3, 0.27), (sx * 0.2, -0.5, 1.0), (0.2, 0.05, 0.1), wart, spin=-0.5 * sx, sink=0.3, seg=8)
        spot((sx * 0.85, -0.1, 1.5), (0.42, 0.5, 0.3), (sx * 0.4, -0.2, 1.0), (0.2, 0.2, 0.08), wart, seg=8)
    pts = [(x, -1.36 + 0.0 * x, 1.13 - 0.2 * (x / 0.85) ** 2 - 0.0) for x in [i * 0.17 for i in range(-5, 6)]]
    pts = [Vector(front_d(hc, hr, p[0], p[2])) + Vector(hc) for p in pts]
    tube(pts, [0.035] * len(pts), dark, verts=6)
    scatter(tc, tr, 3, 0.35, 0.5, moss, rng, zmin=0.5, flat=0.18, kind="ico", seg=8)
    spot(tc, tr, (0.2, 0.6, 0.7), (0.4, 0.3, 0.07), wart, kind="ico", seg=8)
    scatter(tc, tr, 14, 0.07, 0.14, wart, rng, zmin=0.1, flat=0.6, seg=8)
    return finish("SM_Monster_Moorkroete", 1.5, b, tint=(0.05, 0.05, -0.2), seed=5.0, contrast=1.1)


# ---------------------------------------------------------------- 6 Eisgeist: Frost-Wraith
def build_geist():
    begin()
    robe = mat("MAT_DF_Wraith_Robe", (0.14, 0.22, 0.32), 0.5, emit=0.2, ecol=(0.2, 0.55, 1.0))
    void = mat("MAT_DF_Wraith_Void", (0.005, 0.01, 0.02), 0.4, vc=0.0)
    ice = mat("MAT_DF_Ice", (0.45, 0.68, 0.88), 0.12, emit=0.9, ecol=(0.2, 0.65, 1.0), vc=0.6)
    eye_m = mat("MAT_DF_Wraith_Eye", (0.05, 0.6, 1.0), 0.3, emit=2.6)
    rng = random.Random(3)
    c = (0, 0, 1.8)
    part("sphere", c, (0.58, 0.42, 0.75), robe, seg=24, body=True)
    part("sphere", (0, 0, 2.3), (0.78, 0.36, 0.3), robe, seg=24, body=True)
    seg((0, 0.05, 1.7), (0, 0.1, 0.4), [0.55, 0.7, 0.85], robe, n=6, verts=18, body=True)
    part("sphere", (0, -0.05, 2.55), (0.46, 0.5, 0.52), robe, seg=24, body=True)
    curve3((0, 0.2, 2.95), (0, 0.55, 2.95), (0, 0.8, 2.3), [0.3, 0.2, 0.02], robe, n=8, verts=12, body=True)
    for i in range(16):
        a = i * 2 * math.pi / 16
        ln = rng.uniform(0.0, 0.55)
        sx, sy = math.cos(a), math.sin(a)
        curve3((sx * 0.5, sy * 0.45 + 0.08, 1.0), (sx * 0.8, sy * 0.7 + 0.1, 0.55), (sx * (0.95 + 0.1 * rng.random()), sy * (0.8 + 0.1 * rng.random()) + 0.1, ln), [0.2, 0.14, 0.0], robe, n=6, verts=8, body=True)
    for sx in (-1, 1):
        seg((sx * 0.62, 0, 2.3), (sx * 0.95, -0.4, 1.75), [0.17, 0.12, 0.1], robe, n=5, body=True)
        seg((sx * 0.95, -0.4, 1.75), (sx * 0.9, -1.0, 1.55), [0.1, 0.09, 0.07], robe, n=5, body=True)
        part("sphere", (sx * 0.9, -1.02, 1.52), (0.11, 0.13, 0.08), robe, seg=10, body=True)
    b = make_body(0.03, 9500, disp=[("CLOUDS", 0.45, 0.05), ("CLOUDS", 0.14, 0.012)])
    # Gesicht: tiefe Leere, grosse Augen
    part("sphere", (0, -0.45, 2.58), (0.33, 0.2, 0.3), void, seg=16)
    for sx in (-1, 1):
        part("sphere", (sx * 0.13, -0.63, 2.6), (0.15, 0.045, 0.05), eye_m, seg=12, rot=(0, 0.5 * sx, 0))
        part("sphere", (sx * 0.13, -0.67, 2.6), (0.07, 0.03, 0.025), mat("MAT_DF_Wraith_Core", (0.5, 0.95, 1.0), 0.3, emit=3.0), seg=8, rot=(0, 0.5 * sx, 0))
        for k in range(4):
            seg((sx * 0.9 + (k - 1.5) * 0.045 * sx, -1.08, 1.52), (sx * 0.9 + (k - 1.5) * 0.09 * sx, -1.45, 1.38 - 0.04 * k), [0.03, 0.0], ice, n=4, verts=6)
    # Eiskristalle: sechskantige Spitzen
    for p0, p1, r1 in (((0.55, 0.0, 2.45), (0.85, -0.05, 3.2), 0.14), ((0.6, 0.15, 2.4), (1.15, 0.1, 2.95), 0.11), ((0.62, -0.15, 2.4), (1.3, -0.15, 2.55), 0.1),
                       ((-0.55, 0.0, 2.45), (-0.9, -0.05, 3.15), 0.14), ((-0.6, 0.15, 2.4), (-1.15, 0.1, 2.85), 0.11), ((-0.62, -0.15, 2.4), (-1.3, -0.1, 2.5), 0.1),
                       ((0.0, 0.3, 2.9), (0.15, 0.45, 3.35), 0.11), ((0.0, 0.3, 2.3), (-0.2, 0.7, 2.9), 0.12), ((0.15, 0.2, 1.9), (0.5, 0.65, 2.3), 0.1),
                       ((-0.3, -0.1, 3.0), (-0.45, -0.25, 3.35), 0.08), ((0.3, -0.1, 3.0), (0.45, -0.25, 3.3), 0.08)):
        a0, a1 = Vector(p0), Vector(p1)
        tube([a0, a0 + (a1 - a0) * 0.8, a1], [r1 * 0.9, r1, 0.0], ice, verts=6)
    return finish("SM_Monster_Eisgeist", 4.5, b, tint=(-0.04, 0.0, 0.05), seed=6.0, contrast=0.7, fscale=0.92)


# ---------------------------------------------------------------- 7 Schattendrache (Boss)
def wing(sx, m, bone):
    S, W = Vector((0.5, 0.35, 2.2)), Vector((1.45, 0.3, 3.1))
    T1, T2, T3 = Vector((2.1, 0.35, 3.2)), Vector((2.05, 0.5, 2.3)), Vector((1.6, 0.55, 1.6))
    B = Vector((0.45, 0.55, 1.5))
    m12, m23, m3b = (T1 + T2) / 2, (T2 + T3) / 2, (T3 + B) / 2
    m12 = m12 + (W - m12) * 0.28
    m23 = m23 + (W - m23) * 0.28
    m3b = m3b + (W - m3b) * 0.15
    pts = [S, W, T1, m12, T2, m23, T3, m3b, B]
    verts = [(sx * p.x, p.y, p.z) for p in pts]
    tr = [(1, 2, 3), (1, 3, 4), (1, 4, 5), (1, 5, 6), (1, 6, 7), (1, 7, 8), (1, 8, 0)]
    faces = [(a, b, c) if sx > 0 else (a, c, b) for a, b, c in tr]
    me = bpy.data.meshes.new("wing_tmp")
    me.from_pydata(verts, [], faces)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=3, use_grid_fill=True)
    for v in bm.verts:
        v.co.y += 0.07 * math.sin(v.co.x * 4.0 * sx) * math.cos(v.co.z * 3.0)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("wing_tmp", me)
    COL.objects.link(ob)
    sel(ob)
    md = add_mod(ob, "SOLIDIFY")
    md.thickness = 0.035
    md.offset = 0.0
    apply_last(ob, md)
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.materials.append(m)
    DET.append(ob)
    # Knochen mit Gelenken
    for a, b2, r1, r2 in ((S, W, 0.11, 0.07), (W, T1, 0.065, 0.02), (W, T2, 0.06, 0.02), (W, T3, 0.055, 0.02)):
        pa, pb = Vector((sx * a.x, a.y, a.z)), Vector((sx * b2.x, b2.y, b2.z))
        seg(pa, pb, [r1, r1 * 0.8, r2], bone, n=6, verts=8, bend=(0, -0.05, 0.08))
    part("sphere", (sx * W.x, W.y, W.z), (0.1, 0.1, 0.1), bone, seg=10)
    curve3((sx * W.x, W.y, W.z), (sx * (W.x + 0.05), W.y - 0.25, W.z + 0.2), (sx * (W.x + 0.2), W.y - 0.35, W.z + 0.55), [0.06, 0.04, 0.0], bone, n=6, verts=6)


def build_drache():
    begin()
    scale = mat("MAT_DF_Dragon_Scale", (0.3, 0.26, 0.38), 0.42)
    belly = mat("MAT_DF_Dragon_Belly", (0.52, 0.43, 0.5), 0.55)
    wing_m = mat("MAT_DF_Dragon_Wing", (0.26, 0.17, 0.32), 0.55)
    bone = mat("MAT_DF_Dragon_Bone", (0.5, 0.45, 0.38), 0.5)
    eyeg = mat("MAT_DF_Dragon_Eye", (1.0, 0.06, 0.0), 0.3, emit=2.6)
    dark = dark_mat()
    tc, tr = (0, 0.1, 1.8), (0.72, 0.6, 0.85)
    hc, hr = (0, -1.3, 3.05), (0.36, 0.5, 0.3)
    part("sphere", tc, tr, scale, seg=28, body=True)
    part("sphere", (0, 0.55, 1.2), (0.6, 0.78, 0.65), scale, seg=22, body=True)
    seg((0, -0.2, 2.1), (0, -0.55, 2.75), [0.4, 0.32, 0.28], scale, n=5, body=True)
    seg((0, -0.55, 2.75), (0, -0.95, 3.0), [0.28, 0.27, 0.25], scale, n=5, body=True)
    part("sphere", hc, hr, scale, seg=24, body=True)
    part("sphere", (0, -1.75, 2.95), (0.22, 0.42, 0.19), scale, seg=18, body=True)
    part("sphere", (0, -1.55, 2.72), (0.18, 0.4, 0.1), scale, seg=14, body=True)
    for sx in (-1, 1):
        seg((sx * 0.5, 0.5, 1.4), (sx * 0.72, 0.05, 0.95), [0.4, 0.42, 0.28], scale, n=5, body=True)
        seg((sx * 0.72, 0.05, 0.95), (sx * 0.62, 0.55, 0.3), [0.25, 0.2, 0.12], scale, n=5, body=True)
        part("sphere", (sx * 0.62, 0.05, 0.1), (0.28, 0.55, 0.1), scale, seg=14, body=True)
        seg((sx * 0.62, -0.05, 2.1), (sx * 0.85, -0.45, 1.5), [0.2, 0.22, 0.14], scale, n=5, body=True)
        seg((sx * 0.85, -0.45, 1.5), (sx * 0.75, -0.95, 1.25), [0.14, 0.15, 0.1], scale, n=5, body=True)
        part("sphere", (sx * 0.75, -1.05, 1.2), (0.15, 0.2, 0.1), scale, seg=10, body=True)
        # Brauenwulst, Kieferknochen
        spot(hc, hr, front_d(hc, hr, sx * 0.2, 3.25), (0.17, 0.09, 0.07), scale, spin=-0.45 * sx, sink=0.1, seg=12, body=True)
        part("sphere", (sx * 0.25, -1.1, 2.9), (0.12, 0.3, 0.14), scale, seg=10, body=True)
    curve3((0, 0.95, 1.0), (0.2, 1.55, 0.7), (0.45, 1.5, 0.5), [0.4, 0.34, 0.26], scale, n=5, body=True)
    curve3((0.4, 1.5, 0.5), (1.0, 1.95, 0.35), (1.3, 1.85, 0.2), [0.26, 0.2, 0.14], scale, n=6, body=True)
    curve3((1.2, 1.85, 0.2), (2.0, 1.8, 0.2), (2.4, 1.3, 0.12), [0.14, 0.09, 0.02], scale, n=8, body=True)
    b = make_body(0.03, 11500, disp=[("CLOUDS", 0.4, 0.06), ("VORONOI", 0.16, 0.02)])
    for sx in (-1, 1):
        for dx in (-0.2, 0, 0.2):
            curve3((sx * 0.62 + dx, -0.4, 0.12), (sx * 0.62 + dx * 1.2, -0.62, 0.14), (sx * 0.62 + dx * 1.4, -0.78, 0.04), [0.07, 0.05, 0.0], bone, n=5, verts=6)
            curve3((sx * 0.75 + dx * 0.5, -1.18, 1.2), (sx * 0.75 + dx * 0.8, -1.38, 1.2), (sx * 0.75 + dx * 1.0, -1.5, 1.0), [0.05, 0.04, 0.0], bone, n=5, verts=6)
        curve3((sx * 0.22, -1.1, 3.2), (sx * 0.5, -0.9, 3.75), (sx * 0.62, -0.1, 3.7), [0.12, 0.09, 0.0], bone, n=10, verts=8)
        curve3((sx * 0.3, -1.0, 3.12), (sx * 0.4, -0.8, 3.3), (sx * 0.4, -0.5, 3.3), [0.07, 0.05, 0.0], bone, n=6, verts=6)
        eye(hc, hr, sx * 0.2, 3.1, (0.12, 0.055, 0.06), eyeg, dark, spin=-0.5 * sx, sock=1.4, sink=0.4)
        spot((0, -1.75, 2.95), (0.22, 0.42, 0.19), (sx * 0.1, -1, 0.3), (0.04, 0.03, 0.03), dark, seg=8)
        wing(sx, wing_m, bone)
    mp = [(0.0, -2.15, 2.75 - 0.0 * k) for k in range(1)]
    spot((0, -1.75, 2.95), (0.22, 0.42, 0.19), (0, -1, -0.55), (0.17, 0.05, 0.03), dark, seg=8, sink=0.5)
    for x in (-0.14, -0.07, 0.07, 0.14):
        seg((x, -2.0, 2.82), (x * 1.05, -2.03, 2.62), [0.03, 0.0], bone, n=3, verts=6)
    for x in (-0.12, 0.0, 0.12):
        seg((x, -1.95, 2.72), (x, -1.99, 2.84), [0.025, 0.0], bone, n=3, verts=6)
    for k in (-0.6, -0.3, 0.0, 0.3, 0.55):
        spot(tc, tr, front_d(tc, tr, 0, 1.8 + k * 0.8), (0.4 - 0.12 * abs(k), 0.1, 0.07), belly, seg=10)
    for p in ((0, -0.85, 3.3), (0, -0.5, 2.95), (0, -0.1, 2.55), (0, 0.4, 2.35), (0, 0.8, 1.75), (0, 1.1, 1.3), (0.2, 1.65, 0.55)):
        curve3((p[0], p[1], p[2] - 0.15), (p[0], p[1] + 0.02, p[2] + 0.12), (p[0], p[1] + 0.14, p[2] + 0.32), [0.09, 0.06, 0.0], bone, n=5, verts=6)
    for sx in (-1, 1):
        for z in (2.05, 1.75, 1.45):
            part("sphere", (sx * 0.5, -0.32, z), (0.22, 0.04, 0.045), bone, rot=(0, 0.3 * sx, 0), seg=10)
    return finish("SM_Monster_Schattendrache", 7.5, b, tint=(0.08, -0.05, 0.1), seed=7.0, contrast=1.0, fscale=0.98)


# ---------------------------------------------------------------- 8 Schmiedegolem (Boss)
def build_golem():
    begin()
    iron = mat("MAT_DF_Iron", (0.36, 0.36, 0.4), 0.5, metal=0.7, vc=0.95)
    plate = mat("MAT_DF_Iron_Plate", (0.2, 0.19, 0.21), 0.5, metal=0.7)
    rust = mat("MAT_DF_Rust", (0.55, 0.28, 0.14), 0.8, metal=0.3)
    rivet = mat("MAT_DF_Rivet", (0.7, 0.5, 0.25), 0.35, metal=0.9, vc=0.5)
    fire = mat("MAT_DF_Furnace", (1.0, 0.15, 0.0), 0.4, emit=2.4)
    leather = mat("MAT_DF_Leather", (0.34, 0.21, 0.13), 0.9)
    dark = dark_mat()
    tc, tr = (0, 0, 1.75), (0.98, 0.78, 0.9)
    part("sphere", tc, tr, iron, seg=28, body=True)
    part("sphere", (0, 0, 1.2), (0.82, 0.66, 0.5), iron, seg=22, body=True)
    part("sphere", (0, 0, 0.9), (0.8, 0.62, 0.35), iron, seg=20, body=True)
    part("sphere", (0, -0.05, 2.5), (0.42, 0.37, 0.32), iron, seg=16, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 1.1, 0, 2.3), (0.52, 0.48, 0.46), iron, seg=20, body=True)
        seg((sx * 1.15, 0, 2.2), (sx * 1.3, -0.15, 1.4), [0.34, 0.4, 0.36], iron, n=6, body=True)
        seg((sx * 1.3, -0.15, 1.4), (sx * 1.35, -0.4, 0.75), [0.36, 0.38, 0.5], iron, n=6, body=True)
        part("sphere", (sx * 1.35, -0.45, 0.5), (0.54, 0.5, 0.48), iron, seg=20, body=True)
        for k in (-1, 0, 1):
            part("sphere", (sx * 1.35 + k * 0.2, -0.85, 0.52), (0.16, 0.14, 0.15), iron, seg=10, body=True)
        seg((sx * 0.5, 0, 1.0), (sx * 0.55, -0.05, 0.35), [0.46, 0.5, 0.44], iron, n=5, body=True)
        part("sphere", (sx * 0.55, -0.2, 0.22), (0.5, 0.7, 0.25), iron, seg=16, body=True)
    b = make_body(0.035, 11000, disp=[("CLOUDS", 0.5, 0.04), ("VORONOI", 0.2, 0.012)])
    # Amboss-Kopf: Helm mit Taille, Schlagflaeche, Horn, Augenschlitz
    part("cube", (0, -0.08, 2.72), (0.5, 0.38, 0.14), plate, bevel=0.07, bseg=3)
    part("cube", (0, -0.1, 2.97), (0.34, 0.3, 0.16), plate, bevel=0.07, bseg=3)
    part("cube", (0, -0.1, 3.2), (0.95, 0.52, 0.17), plate, bevel=0.08, bseg=3, rot=(R(-6), 0, 0))
    curve3((0.85, -0.1, 3.2), (1.45, -0.1, 3.18), (1.85, -0.1, 3.0), [0.26, 0.17, 0.02], plate, n=9, verts=10)
    part("cube", (0, -0.58, 2.98), (0.55, 0.06, 0.1), plate, bevel=0.04, bseg=2)
    for sx in (-1, 1):
        part("cube", (sx * 0.28, -0.66, 3.0), (0.22, 0.03, 0.05), fire, rot=(0, -0.3 * sx, 0), bevel=0.02, bseg=2)
        part("sphere", (sx * 0.82, -0.55, 3.2), (0.045, 0.04, 0.045), rivet, seg=8)
        part("sphere", (sx * 0.5, -0.58, 3.2), (0.045, 0.04, 0.045), rivet, seg=8)
    # Schmelzofen
    spot(tc, tr, front_d(tc, tr, 0, 1.75), (0.45, 0.4, 0.12), fire, kind="cube", bevel=0.08, bseg=3)
    for dx in (-0.2, 0, 0.2):
        spot(tc, tr, front_d(tc, tr, dx, 1.75), (0.03, 0.4, 0.14), plate, kind="cube", sink=0.1, bevel=0.012, bseg=2)
    spot(tc, tr, front_d(tc, tr, 0, 1.75), (0.55, 0.5, 0.06), plate, kind="cube", sink=0.5, bevel=0.03, bseg=2)
    for i in range(10):
        a = i * math.pi / 5
        spot(tc, tr, front_d(tc, tr, 0.64 * math.cos(a), 1.75 + 0.6 * math.sin(a)), (0.055, 0.055, 0.05), rivet, seg=8)
    for sx in (-1, 1):
        for z, ln in ((1.2, 0.28), (1.65, 0.22), (2.1, 0.2)):
            spot(tc, tr, front_d(tc, tr, sx * 0.82, z), (0.035, ln, 0.045), fire, seg=8, sink=0.4)
        # Schulterplatte (Pauldron) mit Dornen
        spot((sx * 1.1, 0, 2.3), (0.52, 0.48, 0.46), (sx * 0.3, -0.1, 1.0), (0.46, 0.42, 0.12), plate, kind="cube", spin=0.3 * sx, bevel=0.1, bseg=3)
        spot((sx * 1.1, 0, 2.3), (0.52, 0.48, 0.46), (sx * 0.3, -0.1, 1.0), (0.38, 0.34, 0.06), rust, kind="cube", spin=0.3 * sx, bevel=0.05, bseg=2, sink=-0.8)
        for k in range(3):
            p, n = surf((sx * 1.1, 0, 2.3), (0.52, 0.48, 0.46), (sx * (0.5 + 0.2 * k), -0.2 + 0.2 * k, 0.9))
            seg(p, p + n * 0.3 + Vector((sx * 0.08, 0, 0.0)), [0.08, 0.0], rivet, n=4, verts=8)
        spot((sx * 1.1, 0, 2.3), (0.52, 0.48, 0.46), (sx * 0.9, -0.3, 0.2), (0.04, 0.3, 0.04), fire, seg=8)
        for d in ((0.25, -0.1, 1), (-0.1, 0.35, 1), (0.1, -0.4, 1)):
            spot((sx * 1.1, 0, 2.3), (0.52, 0.48, 0.46), (d[0] + sx * 0.3, d[1], d[2]), (0.06, 0.06, 0.05), rivet, seg=8)
        part("sphere", (sx * 1.3, -0.2, 1.4), (0.2, 0.2, 0.2), fire, seg=10)
        part("sphere", (sx * 0.55, -0.1, 0.6), (0.17, 0.2, 0.13), fire, seg=10)
        # Gauntlet-Bandagen, Knoechel
        for dz in (0.0, 0.2):
            part("cube", (sx * 1.33, -0.38 - dz * 0.1, 1.0 - dz), (0.5, 0.48, 0.07), rust, bevel=0.035, bseg=2)
        for dx in (-0.2, 0.0, 0.2):
            spot((sx * 1.35, -0.45, 0.5), (0.54, 0.5, 0.48), (dx, -1, 0.3), (0.1, 0.1, 0.09), plate, seg=10)
        spot((sx * 0.55, -0.2, 0.22), (0.5, 0.7, 0.25), (0, -1, 0.1), (0.3, 0.1, 0.08), plate, kind="cube", bevel=0.04)
        spot((sx * 1.35, -0.4, 0.95), (0.5, 0.5, 0.5), (sx * 0.2, -1, 0), (0.2, 0.25, 0.1), rust, kind="cube", bevel=0.04)
    # Schornstein
    seg((0.8, 0.45, 2.8), (0.8, 0.45, 3.5), [0.15, 0.15, 0.13], plate, n=3, verts=10)
    part("cyl", (0.8, 0.45, 3.52), (0.21, 0.21, 0.05), rust, seg=10, verts=12)
    part("sphere", (0.8, 0.45, 3.55), (0.14, 0.14, 0.04), fire, seg=10)
    # Schuerze, Guertel
    part("cube", (0, -0.7, 0.88), (0.45, 0.05, 0.45), leather, rot=(0.15, 0, 0), bevel=0.04)
    part("cube", (0, -0.62, 1.38), (0.7, 0.07, 0.07), leather, bevel=0.03)
    part("cube", (0.18, -0.76, 0.7), (0.12, 0.04, 0.1), rivet, rot=(0.15, 0, 0), bevel=0.02)
    return finish("SM_Monster_Schmiedegolem", 10.5, b, tint=(0.05, 0.0, -0.05), seed=8.0, contrast=0.8, fscale=0.97, sharp=45)


BUILDERS = [("schleim", build_schleim), ("pilzgolem", build_pilz), ("steintroll", build_troll), ("glutkaefer", build_kaefer),
            ("moorkroete", build_kroete), ("eisgeist", build_geist), ("schattendrache", build_drache), ("schmiedegolem", build_golem)]
result = {}
for key, fn in BUILDERS:
    if ONLY is None or key in ONLY:
        result[key] = fn()

bpy.ops.wm.save_mainfile()
