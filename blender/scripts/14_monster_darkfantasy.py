import bpy
import bmesh
import math
import random
from mathutils import Vector, Matrix, noise

# 14_monster_darkfantasy.py - Pump & Smash: 8 Monster im Dark-Fantasy-Stil (semi-realistisch)
# Technik: ueberlappende Primitive -> join -> VOXEL remesh -> Displace (Relief) -> decimate,
# Details danach, Vertex-Farben (Fake-AO/Noise) als Color Attribute -> Base Color (exportierbar).

bpy.ops.wm.save_mainfile()
_a = bpy.context.active_object
if _a is not None and _a.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")

COL = bpy.data.collections["COL_Export"]
R = math.radians
BODY = []
DET = []
MATS = {}
TEX = {}
ONLY = None  # z.B. {"schleim", "steintroll"} zum Teil-Neubau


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


def set_smooth(ob, s=True):
    for p in ob.data.polygons:
        p.use_smooth = s


def tris(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def begin():
    BODY.clear()
    DET.clear()


def part(kind, loc, sc, m, rot=(0, 0, 0), seg=12, smooth=True, body=False, verts=8):
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=max(4, seg // 2), radius=1, location=loc)
    elif kind == "ico":
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2 if seg >= 12 else 1, radius=1, location=loc)
    elif kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=2, location=loc)
    elif kind == "cyl":
        bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=1, depth=2, location=loc)
    ob = bpy.context.active_object
    ob.scale = sc
    ob.rotation_euler = rot
    set_smooth(ob, smooth)
    ob.data.materials.append(m)
    (BODY if body else DET).append(ob)
    return ob


def limb(p1, p2, r1, r2, m, verts=10, smooth=True, body=False):
    a, b = Vector(p1), Vector(p2)
    d = b - a
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r1, radius2=r2, depth=d.length, location=(a + b) / 2)
    ob = bpy.context.active_object
    ob.rotation_euler = Vector((0, 0, 1)).rotation_difference(d).to_euler()
    set_smooth(ob, smooth)
    ob.data.materials.append(m)
    (BODY if body else DET).append(ob)
    return ob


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
    set_smooth(ob, True)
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


def spot(c, r, d, size, m, kind="sphere", spin=0.0, sink=0.3, seg=10, smooth=True):
    """Abgeflachtes Teil auf einem Ellipsoid. size = (horizontal, vertikal, normal)."""
    p, n = surf(c, r, d)
    up = Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((0, 1, 0))
    x = up.cross(n).normalized()
    y = n.cross(x)
    rot = (Matrix((x, y, n)).transposed() @ Matrix.Rotation(spin, 3, "Z")).to_euler()
    return part(kind, p - n * size[2] * sink, size, m, rot=rot, seg=seg, smooth=smooth)


def curve(c, r, xs, zf, size, m, seg=6):
    for x in xs:
        spot(c, r, front_d(c, r, x, zf(x)), size, m, seg=seg)


def scatter(c, r, n, smin, smax, m, rng, zmin=-0.1, flat=0.8, kind="sphere", seg=8, back=True, sink=0.35):
    k = 0
    while k < n:
        d = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(zmin, 1.0)))
        if d.length < 0.3:
            continue
        d.normalize()
        if (not back) and d.y > 0.4:
            continue
        s = rng.uniform(smin, smax)
        spot(c, r, d, (s, s, s * flat), m, kind=kind, seg=seg, spin=rng.uniform(0, 3), sink=sink)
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


def make_body(voxel=0.05, target=3200, smooth=True, disp=None):
    ob = join(BODY)
    bpy.ops.object.modifier_add(type="REMESH")
    mod = ob.modifiers[-1]
    mod.mode = "VOXEL"
    mod.voxel_size = voxel
    mod.adaptivity = 0.0
    bpy.ops.object.modifier_apply(modifier=mod.name)
    if disp is not None:
        for kind, scale, strength in disp:
            bpy.ops.object.modifier_add(type="DISPLACE")
            dm = ob.modifiers[-1]
            dm.texture = tex(kind, scale)
            dm.texture_coords = "LOCAL"
            dm.direction = "NORMAL"
            dm.mid_level = 0.5
            dm.strength = strength
            bpy.ops.object.modifier_apply(modifier=dm.name)
    n = tris(ob)
    if n > target:
        bpy.ops.object.modifier_add(type="DECIMATE")
        dm = ob.modifiers[-1]
        dm.ratio = max(0.02, target / float(n))
        bpy.ops.object.modifier_apply(modifier=dm.name)
    set_smooth(ob, smooth)
    ob.data.update()
    return ob


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def paint(ob, tint=(0.0, 0.0, 0.0), seed=0.0, contrast=1.0):
    """Vertex-Farben: Fake-AO (Normale, Hoehe, Kavitaet) + Noise -> Color Attribute 'Color'."""
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    zmax = max(0.1, max(v.co.z for v in bm.verts))
    vm = {}
    for f in bm.faces:
        for v in f.verts:
            vm[v.index] = f.material_index
    amps = [(m.get("vcamp", 1.0) if m else 0.0) for m in me.materials]
    off = Vector((seed * 13.1, seed * 7.7, seed * 3.3))
    flat = []
    for v in bm.verts:
        amp = amps[vm.get(v.index, 0)] if amps else 1.0
        if amp <= 0.0:
            flat += [1.0, 1.0, 1.0, 1.0]
            continue
        p = v.co
        n = v.normal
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
            cav = clamp((avg - p).dot(n) / max(ml, 1e-4) * 6.0, -1.0, 1.0)
        up = n.z * 0.5 + 0.5
        h = clamp(p.z / zmax)
        ao = 0.52 + 0.26 * up + 0.22 * h
        ao *= 1.0 - 0.5 * max(cav, 0.0)
        ao *= 1.0 + 0.3 * max(-cav, 0.0)
        n1 = noise.fractal(p * 2.2 + off, 0.5, 2.0, 3)
        n2 = noise.noise(p * 9.0 + off)
        n3 = noise.noise(p * 1.4 + off * 2.0)
        ao *= 1.0 + (0.32 * n1 + 0.1 * n2) * contrast
        val = 1.0 - amp * (1.0 - ao)
        flat += [clamp(val * (1.0 + tint[0] * n3 * 2.0)), clamp(val * (1.0 + tint[1] * n3 * 2.0)), clamp(val * (1.0 + tint[2] * n3 * 2.0)), 1.0]
    bm.free()
    for a in list(me.color_attributes):
        me.color_attributes.remove(a)
    ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
    ca.data.foreach_set("color", flat)
    me.color_attributes.active_color = ca
    me.update()


def finish(name, x, body, tint=(0.0, 0.0, 0.0), seed=0.0, contrast=1.0, fscale=1.0):
    old = bpy.data.objects.get(name)
    if old is not None:
        om = old.data
        bpy.data.objects.remove(old, do_unlink=True)
        if om is not None and om.users == 0:
            bpy.data.meshes.remove(om)
    ob = join([body] + DET)
    me = ob.data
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
    paint(ob, tint, seed, contrast)
    xs = [v.co.x for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    return {"tris": tris(ob), "dims": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2), round(max(zs) - min(zs), 2)], "mats": len(me.materials)}


def dark_mat():
    return mat("MAT_DF_Dark", (0.03, 0.03, 0.03), 0.7, vc=0.0)


def pupil_glow(c, r, x, z, size, m, spin=0.0, sink=0.5):
    spot(c, r, front_d(c, r, x, z), size, m, spin=spin, sink=sink, seg=8)


# ---------------------------------------------------------------- 1 Schleim: giftiger Moorschlamm
def build_schleim():
    begin()
    ooze = mat("MAT_DF_Ooze", (0.36, 0.46, 0.14), 0.12, vc=0.9)
    scum = mat("MAT_DF_Scum", (0.5, 0.42, 0.2), 0.6)
    bone = mat("MAT_DF_Bone", (0.75, 0.68, 0.52), 0.65)
    dark = dark_mat()
    glow = mat("MAT_DF_Toxic_Glow", (0.55, 1.0, 0.1), 0.3, emit=2.5)
    c, r = (0, 0.05, 0.95), (1.15, 1.0, 0.85)
    part("sphere", (0, 0, 0.5), (1.35, 1.2, 0.5), ooze, seg=24, body=True)
    part("sphere", c, r, ooze, seg=24, body=True)
    part("sphere", (-0.1, 0, 1.7), (0.7, 0.65, 0.55), ooze, seg=20, body=True)
    part("sphere", (0.2, -0.05, 2.1), (0.4, 0.38, 0.35), ooze, seg=16, body=True)
    for x, y in ((1.0, -0.6), (-0.95, -0.65), (0.1, -0.95), (-1.15, 0.2), (1.1, 0.3), (0.5, 1.0), (-0.7, 0.9)):
        part("sphere", (x, y, 0.3), (0.5, 0.45, 0.3), ooze, seg=14, body=True)
    for (x1, y1), (x2, y2) in (((0.5, -0.55), (0.8, -0.8)), ((-0.65, -0.5), (-0.9, -0.75)), ((0.0, -0.6), (0.1, -0.95)), ((1.0, 0.1), (1.25, 0.2))):
        limb((x1, y1, 1.65), (x2, y2, 0.25), 0.2, 0.35, ooze, body=True)
    b = make_body(0.05, 3400, disp=[("CLOUDS", 0.5, 0.09)])
    # versunkene Knochen
    part("sphere", (-0.5, -0.9, 1.05), (0.3, 0.32, 0.27), bone, seg=10)
    part("sphere", (-0.5, -0.99, 0.82), (0.2, 0.15, 0.09), bone, seg=8)
    for sx in (-1, 1):
        part("sphere", (-0.5 + sx * 0.11, -1.17, 1.1), (0.075, 0.06, 0.085), dark, seg=8)
    limb((-0.5, -1.2, 0.95), (-0.5, -1.25, 0.86), 0.04, 0.02, dark, verts=4)
    limb((0.5, -0.95, 1.5), (0.95, -0.55, 2.0), 0.065, 0.08, bone, verts=6)
    part("sphere", (0.98, -0.52, 2.04), (0.1, 0.1, 0.1), bone, seg=8)
    part("sphere", (0.92, -0.58, 1.98), (0.09, 0.09, 0.09), bone, seg=8)
    for k, (a, bb, cc) in enumerate((((1.0, -0.5, 0.75), (1.25, -0.4, 1.1), (1.27, -0.05, 1.45)), ((1.05, -0.3, 0.7), (1.3, -0.1, 1.05), (1.25, 0.25, 1.35)))):
        limb(a, bb, 0.055, 0.05, bone, verts=5)
        limb(bb, cc, 0.05, 0.03, bone, verts=5)
    # Auge-Glimmen, Blasen, Schaum
    c2, r2 = (-0.1, 0, 1.7), (0.7, 0.65, 0.55)
    for sx in (-1, 1):
        pupil_glow(c2, r2, -0.1 + sx * 0.24, 1.8, (0.11, 0.07, 0.06), glow, spin=-0.4 * sx)
        spot(c2, r2, front_d(c2, r2, -0.1 + sx * 0.24, 1.93), (0.2, 0.08, 0.1), ooze, spin=-0.3 * sx, sink=0.2)
    rng = random.Random(11)
    scatter(c, r, 7, 0.09, 0.16, glow, rng, zmin=0.1, flat=0.9, seg=8, back=False)
    scatter(c, r, 7, 0.1, 0.2, ooze, rng, zmin=0.0, flat=0.9, seg=8, back=False)
    scatter(c, r, 5, 0.25, 0.4, scum, rng, zmin=0.5, flat=0.25, seg=8, kind="ico")
    return finish("SM_Monster_Schleim", -10.5, b, tint=(-0.1, 0.1, -0.25), seed=1.0)


# ---------------------------------------------------------------- 2 Pilzgolem: verrottender Pilzriese
def build_pilz():
    begin()
    stem = mat("MAT_DF_Fungus_Flesh", (0.56, 0.49, 0.38), 0.85)
    cap = mat("MAT_DF_Cap", (0.62, 0.22, 0.15), 0.5)
    gill = mat("MAT_DF_Gills", (0.5, 0.38, 0.28), 0.9)
    shelf = mat("MAT_DF_Shelf", (0.85, 0.55, 0.22), 0.7)
    moss = mat("MAT_DF_Moss", (0.24, 0.4, 0.1), 0.95)
    pale = mat("MAT_DF_Mycelium", (0.85, 0.82, 0.7), 0.9, vc=0.6)
    glow = mat("MAT_DF_Spore_Glow", (0.45, 1.0, 0.65), 0.3, emit=2.5)
    dark = dark_mat()
    tc, tr = (0, 0, 1.4), (0.72, 0.56, 0.85)
    part("sphere", tc, tr, stem, seg=24, body=True)
    part("sphere", (0, -0.1, 0.95), (0.68, 0.6, 0.55), stem, seg=20, body=True)
    part("sphere", (0, 0.0, 2.3), (0.5, 0.45, 0.3), stem, seg=14, body=True)
    for sx in (-1, 1):
        limb((sx * 0.38, 0, 1.0), (sx * 0.42, -0.05, 0.3), 0.4, 0.34, stem, body=True)
        part("sphere", (sx * 0.42, -0.18, 0.2), (0.4, 0.52, 0.2), stem, seg=14, body=True)
        part("sphere", (sx * 0.72, 0.0, 2.0), (0.34, 0.34, 0.32), stem, seg=14, body=True)
        limb((sx * 0.75, 0, 1.95), (sx * 1.0, -0.2, 1.2), 0.28, 0.24, stem, body=True)
        limb((sx * 1.0, -0.2, 1.2), (sx * 1.05, -0.5, 0.55), 0.24, 0.3, stem, body=True)
        part("sphere", (sx * 1.07, -0.55, 0.42), (0.34, 0.32, 0.3), stem, seg=14, body=True)
    b = make_body(0.05, 3300, disp=[("CLOUDS", 0.45, 0.1)])
    cc, cr = (0, 0.05, 2.6), (1.3, 1.18, 0.78)
    dome(cc, cr, cap, rot=(-0.3, 0, 0), seg=20)
    part("cyl", (0, 0.05, 2.6), (1.28, 1.14, 0.04), gill, rot=(-0.3, 0, 0), seg=20, verts=20)
    rng = random.Random(5)
    scatter(cc, cr, 9, 0.12, 0.24, pale, rng, zmin=0.35, flat=0.35, seg=8)
    scatter(cc, cr, 5, 0.1, 0.16, glow, rng, zmin=0.3, flat=0.6, seg=8)
    scatter(cc, cr, 3, 0.2, 0.3, moss, rng, zmin=0.4, flat=0.2, seg=8, kind="ico")
    # Gesicht
    for sx in (-1, 1):
        pupil_glow(tc, tr, sx * 0.22, 2.0, (0.11, 0.075, 0.07), glow, sink=0.5)
        spot(tc, tr, front_d(tc, tr, sx * 0.22, 2.1), (0.2, 0.09, 0.1), stem, spin=0.4 * sx, sink=0.2)
    spot(tc, tr, front_d(tc, tr, 0, 1.68), (0.26, 0.05, 0.05), dark, seg=8, spin=0.0)
    for x in (-0.12, 0.0, 0.12):
        spot(tc, tr, front_d(tc, tr, x, 1.66), (0.025, 0.045, 0.03), pale, seg=6)
    # Baumpilze, Moos, Myzel
    for d, s, m in (((0.95, 0.0, 0.35), 0.34, shelf), ((-0.95, 0.2, 0.0), 0.3, shelf), ((0.9, 0.55, -0.2), 0.26, pale), ((-0.85, -0.45, 0.45), 0.25, shelf),
                    ((0.7, -0.7, 0.8), 0.2, pale), ((0.0, 1.0, 0.3), 0.32, shelf), ((-0.5, 0.9, 0.0), 0.26, pale), ((0.35, 0.9, -0.3), 0.28, shelf)):
        spot(tc, tr, d, (s, 0.065, s * 0.85), m, seg=10, sink=0.45)
    spot(tc, tr, (-0.8, -0.2, 0.2), (0.3, 0.25, 0.07), moss, kind="ico", seg=8)
    spot(tc, tr, (0.6, 0.2, 1.0), (0.3, 0.25, 0.07), moss, kind="ico", seg=8)
    spot(tc, tr, (0.0, 0.85, 0.5), (0.35, 0.3, 0.07), moss, kind="ico", seg=8)
    for sx in (-1, 1):
        spot((sx * 0.75, 0, 2.0), (0.34, 0.34, 0.32), (sx * 0.3, 0.0, 1.0), (0.25, 0.22, 0.07), moss, kind="ico", seg=8)
        spot((sx * 1.07, -0.55, 0.42), (0.34, 0.32, 0.3), (sx * 0.8, -0.2, 0.5), (0.14, 0.05, 0.14), shelf, seg=8)
    for i in range(5):
        a = math.radians(205 + i * 32)
        px, py = 1.15 * math.cos(a), 0.05 + 1.05 * math.sin(a)
        limb((px, py, 2.45), (px * 1.02, py * 1.02, 2.1 - 0.15 * rng.random()), 0.03, 0.0, pale, verts=4)
    for sx in (-1, 1):
        for k in range(3):
            limb((sx * (1.0 + 0.08 * k), -0.4 - 0.1 * k, 1.1 - 0.05 * k), (sx * (1.06 + 0.1 * k), -0.45 - 0.1 * k, 0.65 - 0.1 * k), 0.025, 0.0, pale, verts=4)
    return finish("SM_Monster_Pilzgolem", -7.5, b, tint=(0.15, 0.0, -0.1), seed=2.0, fscale=0.92)


# ---------------------------------------------------------------- 3 Steintroll: Basalt-Koloss
def build_troll():
    begin()
    rock = mat("MAT_DF_Basalt", (0.3, 0.3, 0.32), 0.95)
    plate = mat("MAT_DF_Basalt_Plate", (0.42, 0.4, 0.36), 0.92)
    moss = mat("MAT_DF_Moss", (0.24, 0.4, 0.1), 0.95)
    glow = mat("MAT_DF_Troll_Eye", (1.0, 0.4, 0.03), 0.3, emit=3.0)
    bone = mat("MAT_DF_Bone", (0.75, 0.68, 0.52), 0.65)
    dark = dark_mat()
    tc, tr = (0, 0.05, 1.55), (1.0, 0.8, 0.85)
    hc, hr = (0, -0.55, 2.25), (0.42, 0.4, 0.38)
    part("ico", tc, tr, rock, body=True, seg=16)
    part("ico", (0, 0.1, 0.95), (0.75, 0.65, 0.5), rock, body=True, seg=16)
    part("ico", hc, hr, rock, body=True, seg=16)
    part("ico", (0, -0.7, 1.98), (0.4, 0.3, 0.2), rock, body=True, seg=16)
    part("ico", (0, 0.5, 2.0), (0.8, 0.6, 0.5), rock, body=True, seg=16)
    for sx in (-1, 1):
        part("ico", (sx * 1.05, 0, 2.05), (0.55, 0.5, 0.45), rock, body=True, seg=16)
        limb((sx * 1.1, 0, 1.9), (sx * 1.3, -0.2, 1.0), 0.4, 0.42, rock, body=True, verts=7)
        part("ico", (sx * 1.35, -0.3, 0.5), (0.5, 0.5, 0.45), rock, body=True, seg=16)
        limb((sx * 0.45, 0.05, 0.9), (sx * 0.5, -0.05, 0.3), 0.42, 0.4, rock, body=True, verts=7)
        part("ico", (sx * 0.5, -0.2, 0.2), (0.44, 0.55, 0.22), rock, body=True, seg=16)
    b = make_body(0.08, 3300, smooth=False, disp=[("CLOUDS", 0.6, 0.16), ("VORONOI", 0.35, 0.09)])
    part("cube", (0, -0.84, 2.45), (0.4, 0.1, 0.08), rock, rot=(R(-12), 0, 0), smooth=False)
    spot(hc, hr, front_d(hc, hr, 0, 2.05), (0.24, 0.05, 0.05), dark, kind="cube", smooth=False, seg=8)
    for sx in (-1, 1):
        p, _ = surf(hc, hr, front_d(hc, hr, sx * 0.17, 2.3))
        part("sphere", (p.x, p.y - 0.01, p.z), (0.11, 0.06, 0.075), glow, seg=8)
        p, _ = surf(hc, hr, front_d(hc, hr, sx * 0.2, 2.02))
        limb((p.x, p.y - 0.02, p.z - 0.02), (p.x + sx * 0.03, p.y - 0.12, p.z + 0.32), 0.07, 0.0, bone, verts=5, smooth=False)
        limb((sx * 0.22, -0.45, 2.55), (sx * 0.34, -0.4, 2.98), 0.11, 0.0, rock, verts=5, smooth=False)
    # Platten, Risse, Moos
    rng = random.Random(9)
    for d, s, sp in (((0.55, -1.0, 0.45), (0.42, 0.3, 0.11), 0.3), ((-0.55, -1.0, 0.3), (0.4, 0.3, 0.11), -0.4), ((0.0, -1.0, -0.3), (0.45, 0.3, 0.1), 0.0),
                     ((1.0, -0.2, 0.45), (0.4, 0.32, 0.1), 0.8), ((-1.0, -0.1, 0.4), (0.38, 0.3, 0.1), -0.7), ((0.0, 1.0, 0.5), (0.5, 0.4, 0.1), 0.2), ((0.5, 0.8, 0.0), (0.4, 0.3, 0.1), 0.5), ((-0.5, 0.8, -0.1), (0.4, 0.3, 0.1), -0.5)):
        spot(tc, tr, d, s, plate, kind="cube", spin=sp, smooth=False, sink=0.35)
    for sx in (-1, 1):
        spot((sx * 1.05, 0, 2.05), (0.55, 0.5, 0.45), (sx * 0.35, 0, 1), (0.34, 0.3, 0.1), plate, kind="cube", spin=0.3 * sx, smooth=False)
        spot((sx * 1.35, -0.3, 0.5), (0.5, 0.5, 0.45), (sx * 0.3, -1, 0.3), (0.2, 0.15, 0.08), plate, kind="cube", smooth=False)
        spot((sx * 0.5, 0.05, 0.9), (0.42, 0.4, 0.4), (sx * 0.6, -1, 0.0), (0.2, 0.2, 0.08), plate, kind="cube", smooth=False)
    for k in range(6):
        d = (rng.uniform(-0.7, 0.7), -1.0, rng.uniform(-0.2, 0.7))
        spot(tc, tr, d, (0.025, 0.2, 0.03), dark, kind="cube", spin=rng.uniform(-1.2, 1.2), smooth=False, sink=0.3)
    for sx in (-1, 1):
        spot((sx * 1.05, 0, 2.05), (0.55, 0.5, 0.45), (sx * 0.1, 0.2, 1), (0.34, 0.3, 0.08), moss, kind="ico", smooth=False, seg=8)
    spot(tc, tr, (0, 0.9, 0.6), (0.5, 0.4, 0.08), moss, kind="ico", smooth=False, seg=8)
    spot(hc, hr, (0.1, 0.2, 1), (0.26, 0.22, 0.08), moss, kind="ico", smooth=False, seg=8)
    for k in range(7):
        p, n = surf(tc, tr, (rng.uniform(-0.7, 0.7), rng.uniform(0.3, 1.0), rng.uniform(0.3, 1.0)))
        limb(p, p + Vector((0, 0.1, 0.25)) + n * 0.08, 0.05, 0.0, moss, verts=4, smooth=False)
    for k in range(5):
        p, n = surf((0, 0.5, 2.0), (0.8, 0.6, 0.5), (rng.uniform(-0.5, 0.5), 0.2, 1.0))
        limb(p - n * 0.05, p + n * rng.uniform(0.3, 0.45), 0.13, 0.0, rock, verts=5, smooth=False)
    return finish("SM_Monster_Steintroll", -4.5, b, tint=(0.0, 0.03, -0.05), seed=3.0, contrast=1.2, fscale=0.88)


# ---------------------------------------------------------------- 4 Glutkaefer: Magma-Kaefer
def build_kaefer():
    begin()
    shell = mat("MAT_DF_Chitin", (0.2, 0.19, 0.23), 0.3, metal=0.2, vc=0.85)
    horn = mat("MAT_DF_Chitin_Horn", (0.42, 0.18, 0.08), 0.45, vc=0.9)
    ember = mat("MAT_DF_Magma", (1.0, 0.2, 0.0), 0.4, emit=2.2)
    dark = dark_mat()
    sc, sr = (0, 0.55, 1.4), (1.05, 1.4, 0.95)
    hc, hr = (0, -1.55, 0.95), (0.5, 0.5, 0.42)
    part("sphere", sc, sr, shell, seg=24, body=True)
    part("sphere", (0, -0.85, 1.1), (0.8, 0.7, 0.58), shell, seg=20, body=True)
    part("sphere", hc, hr, shell, seg=20, body=True)
    for sx in (-1, 1):
        for y in (-0.75, 0.15, 1.05):
            limb((sx * 0.75, y, 1.1), (sx * 1.35, y - 0.1, 1.5), 0.2, 0.17, shell, body=True)
            limb((sx * 1.35, y - 0.1, 1.5), (sx * 1.65, y - 0.05, 0.08), 0.17, 0.09, shell, body=True)
            part("sphere", (sx * 1.68, y - 0.08, 0.08), (0.16, 0.2, 0.08), shell, seg=8, body=True)
    b = make_body(0.045, 3500, disp=[("CLOUDS", 0.3, 0.05)])
    # Horn und Mandibeln
    limb((0, -1.55, 1.1), (0, -1.95, 1.85), 0.16, 0.11, horn, verts=8)
    limb((0, -1.95, 1.85), (0, -1.75, 2.45), 0.11, 0.03, horn, verts=7)
    for sx in (-1, 1):
        limb((sx * 0.2, -1.95, 0.8), (sx * 0.5, -2.3, 0.65), 0.12, 0.09, horn, verts=6)
        limb((sx * 0.5, -2.3, 0.65), (sx * 0.2, -2.65, 0.6), 0.09, 0.015, horn, verts=6)
        limb((sx * 0.2, -1.8, 1.45), (sx * 0.55, -2.0, 2.15), 0.04, 0.025, shell, verts=5)
        pupil_glow(hc, hr, sx * 0.3, 1.1, (0.1, 0.07, 0.07), ember, spin=0.5 * sx, sink=0.5)
        spot(hc, hr, front_d(hc, hr, sx * 0.3, 1.22), (0.2, 0.07, 0.12), shell, spin=0.4 * sx, sink=0.2)
        for y in (-0.75, 0.15, 1.05):
            part("sphere", (sx * 1.35, y - 0.1, 1.5), (0.16, 0.16, 0.16), ember, seg=8)
            limb((sx * 1.55, y - 0.07, 0.8), (sx * 1.7, y - 0.07, 1.1), 0.06, 0.0, horn, verts=4, smooth=False)
    part("sphere", (0, -2.1, 0.7), (0.1, 0.12, 0.07), ember, seg=8)
    # Magma-Risse auf den Fluegeldecken und am Halsschild
    for z in (1.3, 1.1, 0.9, 0.7, 0.5):
        spot(sc, sr, (0, -1.0, z), (0.04, 0.045, 0.14), ember, seg=6, sink=0.5)
    for sx in (-1, 1):
        for x, z, sp, ln in ((0.3, 1.2, 0.5, 0.16), (0.5, 0.9, -0.6, 0.18), (0.7, 1.1, 0.9, 0.15), (0.35, 0.6, 0.2, 0.15), (0.8, 0.6, -0.3, 0.14), (0.55, 1.35, 1.1, 0.13), (0.9, 0.85, 0.7, 0.12)):
            spot(sc, sr, (sx * x, -1.0, z), (0.05, ln * 1.3, 0.05), ember, spin=sp * sx, seg=6, sink=0.5)
        spot((0, -0.85, 1.1), (0.8, 0.7, 0.58), (sx * 0.45, -0.5, 0.6), (0.04, 0.16, 0.04), ember, spin=0.5 * sx, seg=6, sink=0.5)
        spot((0, -0.85, 1.1), (0.8, 0.7, 0.58), (sx * 0.15, -0.5, 1.0), (0.04, 0.14, 0.04), ember, spin=-0.5 * sx, seg=6, sink=0.5)
        limb((sx * 0.6, 1.5, 1.3), (sx * 0.75, 1.95, 1.0), 0.13, 0.0, horn, verts=5, smooth=False)
    return finish("SM_Monster_Glutkaefer", -1.5, b, tint=(0.0, -0.02, 0.05), seed=4.0, contrast=0.7, fscale=0.95)


# ---------------------------------------------------------------- 5 Moorkroete: Riesenkroete
def build_kroete():
    begin()
    skin = mat("MAT_DF_Toad_Skin", (0.5, 0.5, 0.2), 0.28)
    wart = mat("MAT_DF_Toad_Wart", (0.34, 0.28, 0.12), 0.5)
    belly = mat("MAT_DF_Toad_Belly", (0.8, 0.74, 0.5), 0.45)
    eyem = mat("MAT_DF_Toad_Eye", (0.9, 0.6, 0.1), 0.3, emit=1.2)
    moss = mat("MAT_DF_Moss", (0.24, 0.4, 0.1), 0.95)
    dark = dark_mat()
    tc, tr = (0, 0.1, 1.0), (1.35, 1.15, 0.95)
    hc, hr = (0, -0.65, 1.25), (1.15, 0.8, 0.55)
    part("sphere", tc, tr, skin, seg=24, body=True)
    part("sphere", hc, hr, skin, seg=24, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 0.58, -0.75, 1.75), (0.32, 0.3, 0.27), skin, seg=14, body=True)
        part("sphere", (sx * 0.85, -0.1, 1.5), (0.42, 0.5, 0.3), skin, seg=14, body=True)
        part("sphere", (sx * 1.1, 0.5, 0.65), (0.6, 0.9, 0.65), skin, seg=16, body=True)
        part("sphere", (sx * 1.2, -0.3, 0.12), (0.5, 0.65, 0.12), skin, seg=14, body=True)
        for dx in (-0.28, 0, 0.28):
            part("sphere", (sx * 1.2 + dx, -0.9, 0.1), (0.1, 0.14, 0.09), skin, seg=8, body=True)
        limb((sx * 0.85, -0.6, 1.1), (sx * 1.0, -1.0, 0.2), 0.3, 0.22, skin, body=True)
        part("sphere", (sx * 1.0, -1.1, 0.12), (0.3, 0.35, 0.12), skin, seg=12, body=True)
        for dx in (-0.2, 0, 0.2):
            part("sphere", (sx * 1.0 + dx, -1.4, 0.09), (0.07, 0.12, 0.07), skin, seg=8, body=True)
    b = make_body(0.05, 3200, disp=[("CLOUDS", 0.4, 0.09), ("VORONOI", 0.25, 0.04)])
    pm = dark_mat()
    for sx in (-1, 1):
        c = (sx * 0.58, -0.95, 1.78)
        part("sphere", c, (0.17, 0.12, 0.15), eyem, seg=10)
        part("sphere", (c[0], c[1] - 0.09, c[2]), (0.1, 0.04, 0.025), pm, seg=8)
        dome((c[0], c[1] + 0.02, c[2] + 0.01), (0.22, 0.2, 0.2), skin, rot=(0.0, 0.0, 0), seg=10)
        spot((sx * 0.58, -0.75, 1.75), (0.32, 0.3, 0.27), (sx * 0.2, -0.5, 1.0), (0.2, 0.05, 0.1), wart, spin=-0.5 * sx, sink=0.3, seg=8)
    curve(hc, hr, [i * 0.17 for i in range(-5, 6)], lambda x: 1.15 - 0.2 * (x / 0.85) ** 2 + 0.0, (0.07, 0.05, 0.04), dark, seg=6)
    spot(hc, hr, (0, -1, -0.75), (0.55, 0.3, 0.13), belly)
    rng = random.Random(21)
    scatter(tc, tr, 26, 0.07, 0.15, wart, rng, zmin=0.0, flat=0.8, seg=8)
    scatter(hc, hr, 8, 0.06, 0.11, wart, rng, zmin=0.2, flat=0.8, seg=8, back=False)
    for sx in (-1, 1):
        scatter((sx * 1.1, 0.5, 0.65), (0.6, 0.9, 0.65), 5, 0.07, 0.12, wart, rng, zmin=0.0, flat=0.8, seg=8)
        spot((sx * 0.85, -0.1, 1.5), (0.42, 0.5, 0.3), (sx * 0.4, -0.2, 1.0), (0.2, 0.2, 0.08), wart, seg=8)
    scatter(tc, tr, 3, 0.35, 0.5, moss, rng, zmin=0.5, flat=0.18, kind="ico", seg=8)
    spot(tc, tr, (0.2, 0.6, 0.7), (0.4, 0.3, 0.07), wart, kind="ico", seg=8)
    return finish("SM_Monster_Moorkroete", 1.5, b, tint=(0.05, 0.05, -0.2), seed=5.0, contrast=1.1)


# ---------------------------------------------------------------- 6 Eisgeist: Frost-Wraith
def build_geist():
    begin()
    robe = mat("MAT_DF_Wraith_Robe", (0.36, 0.47, 0.56), 0.5, emit=0.22, ecol=(0.4, 0.7, 1.0))
    void = mat("MAT_DF_Wraith_Void", (0.01, 0.02, 0.04), 0.4, vc=0.0)
    ice = mat("MAT_DF_Ice", (0.6, 0.8, 0.95), 0.12, emit=0.7, ecol=(0.3, 0.75, 1.0), vc=0.6)
    eye = mat("MAT_DF_Wraith_Eye", (0.2, 0.75, 1.0), 0.3, emit=3.5)
    rng = random.Random(3)
    c = (0, 0, 1.8)
    part("sphere", c, (0.58, 0.42, 0.75), robe, seg=22, body=True)
    part("sphere", (0, 0, 2.3), (0.78, 0.36, 0.3), robe, seg=20, body=True)
    limb((0, 0.05, 1.7), (0, 0.1, 0.4), 0.55, 0.85, robe, verts=16, body=True)
    part("sphere", (0, -0.05, 2.55), (0.44, 0.47, 0.5), robe, seg=20, body=True)
    limb((0, 0.2, 2.9), (0, 0.65, 2.6), 0.28, 0.02, robe, verts=10, body=True)
    for i in range(11):
        a = i * 2 * math.pi / 11
        ln = rng.uniform(0.0, 0.5)
        sx, sy = math.cos(a), math.sin(a)
        limb((sx * 0.5, sy * 0.45 + 0.08, 0.9), (sx * (0.85 + 0.1 * rng.random()), sy * (0.75 + 0.1 * rng.random()) + 0.1, ln), 0.2, 0.0, robe, verts=6, body=True)
    for sx in (-1, 1):
        limb((sx * 0.62, 0, 2.3), (sx * 0.95, -0.4, 1.75), 0.15, 0.1, robe, body=True)
        limb((sx * 0.95, -0.4, 1.75), (sx * 0.9, -1.0, 1.55), 0.1, 0.07, robe, body=True)
    b = make_body(0.045, 3600, disp=[("CLOUDS", 0.45, 0.06)])
    part("sphere", (0, -0.36, 2.47), (0.27, 0.16, 0.33), void, seg=12)
    for sx in (-1, 1):
        part("sphere", (sx * 0.11, -0.53, 2.53), (0.08, 0.05, 0.05), eye, seg=8)
        for k in range(3):
            limb((sx * 0.9 + (k - 1) * 0.07 * sx, -1.02, 1.56), (sx * 0.9 + (k - 1) * 0.12 * sx, -1.42, 1.4 - 0.05 * k), 0.035, 0.0, ice, verts=5)
    # Eiskristalle
    for p0, p1, r1 in (((0.55, 0.0, 2.45), (0.85, -0.05, 3.2), 0.13), ((0.6, 0.15, 2.4), (1.15, 0.1, 2.95), 0.1), ((0.62, -0.15, 2.4), (1.3, -0.15, 2.55), 0.09),
                       ((-0.55, 0.0, 2.45), (-0.9, -0.05, 3.15), 0.13), ((-0.6, 0.15, 2.4), (-1.15, 0.1, 2.85), 0.1), ((-0.62, -0.15, 2.4), (-1.3, -0.1, 2.5), 0.09),
                       ((0.0, 0.3, 2.9), (0.15, 0.45, 3.35), 0.1), ((0.0, 0.3, 2.3), (-0.2, 0.7, 2.9), 0.11), ((0.15, 0.2, 1.9), (0.5, 0.65, 2.3), 0.09),
                       ((-0.3, -0.1, 3.0), (-0.45, -0.25, 3.35), 0.07), ((0.3, -0.1, 3.0), (0.45, -0.25, 3.3), 0.07)):
        limb(p0, p1, r1, 0.0, ice, verts=5, smooth=False)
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
    ob = bpy.data.objects.new("wing_tmp", me)
    COL.objects.link(ob)
    sel(ob)
    bpy.ops.object.modifier_add(type="SOLIDIFY")
    sm = ob.modifiers[-1]
    sm.thickness = 0.04
    sm.offset = 0.0
    bpy.ops.object.modifier_apply(modifier=sm.name)
    set_smooth(ob, False)
    ob.data.materials.append(m)
    DET.append(ob)
    for a, b2, r1, r2 in ((S, W, 0.1, 0.06), (W, T1, 0.06, 0.02), (W, T2, 0.055, 0.02), (W, T3, 0.05, 0.02)):
        limb((sx * a.x, a.y, a.z), (sx * b2.x, b2.y, b2.z), r1, r2, bone, verts=6)
    limb((sx * W.x, W.y, W.z), (sx * (W.x + 0.1), W.y - 0.2, W.z + 0.35), 0.05, 0.0, bone, verts=5)


def build_drache():
    begin()
    scale = mat("MAT_DF_Dragon_Scale", (0.3, 0.26, 0.36), 0.45)
    belly = mat("MAT_DF_Dragon_Belly", (0.5, 0.42, 0.5), 0.55)
    wing_m = mat("MAT_DF_Dragon_Wing", (0.24, 0.17, 0.3), 0.6)
    bone = mat("MAT_DF_Dragon_Bone", (0.42, 0.38, 0.34), 0.5)
    eyeg = mat("MAT_DF_Dragon_Eye", (1.0, 0.08, 0.02), 0.3, emit=2.5)
    dark = dark_mat()
    tc, tr = (0, 0.1, 1.8), (0.72, 0.6, 0.85)
    hc, hr = (0, -1.3, 3.05), (0.36, 0.5, 0.3)
    part("sphere", tc, tr, scale, seg=24, body=True)
    part("sphere", (0, 0.55, 1.2), (0.6, 0.78, 0.65), scale, seg=20, body=True)
    limb((0, -0.2, 2.1), (0, -0.55, 2.75), 0.4, 0.28, scale, body=True)
    limb((0, -0.55, 2.75), (0, -0.95, 3.0), 0.28, 0.25, scale, body=True)
    part("sphere", hc, hr, scale, seg=20, body=True)
    part("sphere", (0, -1.75, 2.95), (0.22, 0.42, 0.19), scale, seg=16, body=True)
    part("sphere", (0, -1.55, 2.72), (0.18, 0.4, 0.1), scale, seg=12, body=True)
    for sx in (-1, 1):
        limb((sx * 0.5, 0.5, 1.4), (sx * 0.72, 0.05, 0.95), 0.4, 0.28, scale, body=True)
        limb((sx * 0.72, 0.05, 0.95), (sx * 0.62, 0.55, 0.3), 0.24, 0.12, scale, body=True)
        part("sphere", (sx * 0.62, 0.05, 0.1), (0.28, 0.55, 0.1), scale, seg=12, body=True)
        limb((sx * 0.62, -0.05, 2.1), (sx * 0.85, -0.45, 1.5), 0.2, 0.14, scale, body=True)
        limb((sx * 0.85, -0.45, 1.5), (sx * 0.75, -0.95, 1.25), 0.14, 0.1, scale, body=True)
        part("sphere", (sx * 0.75, -1.05, 1.2), (0.15, 0.2, 0.1), scale, seg=10, body=True)
    limb((0, 0.95, 1.0), (0.4, 1.5, 0.5), 0.4, 0.26, scale, body=True)
    limb((0.4, 1.5, 0.5), (1.2, 1.85, 0.2), 0.26, 0.15, scale, body=True)
    limb((1.2, 1.85, 0.2), (2.0, 1.6, 0.1), 0.15, 0.03, scale, body=True)
    b = make_body(0.05, 3800, disp=[("CLOUDS", 0.4, 0.07), ("VORONOI", 0.18, 0.025)])
    for sx in (-1, 1):
        for dx in (-0.2, 0, 0.2):
            limb((sx * 0.62 + dx, -0.4, 0.1), (sx * 0.62 + dx * 1.3, -0.72, 0.06), 0.06, 0.0, bone, verts=5, smooth=False)
            limb((sx * 0.75 + dx * 0.5, -1.18, 1.17), (sx * 0.75 + dx * 0.9, -1.45, 1.0), 0.045, 0.0, bone, verts=5, smooth=False)
        limb((sx * 0.22, -1.15, 3.2), (sx * 0.45, -0.85, 3.65), 0.1, 0.07, bone, verts=6)
        limb((sx * 0.45, -0.85, 3.65), (sx * 0.5, -0.4, 3.7), 0.07, 0.0, bone, verts=6)
        pupil_glow(hc, hr, sx * 0.2, 3.1, (0.07, 0.03, 0.045), eyeg, spin=-0.5 * sx, sink=0.5)
        spot(hc, hr, front_d(hc, hr, sx * 0.2, 3.2), (0.17, 0.08, 0.09), scale, spin=-0.45 * sx, sink=0.2)
        spot((0, -1.75, 2.95), (0.22, 0.42, 0.19), (sx * 0.1, -1, 0.3), (0.035, 0.03, 0.03), dark, seg=6)
        wing(sx, wing_m, bone)
    curve((0, -1.75, 2.95), (0.22, 0.42, 0.19), [i * 0.06 for i in range(-3, 4)], lambda x: 2.76 + 0.0 * x, (0.04, 0.04, 0.03), dark, seg=6)
    for x in (-0.14, -0.07, 0.07, 0.14):
        limb((x, -1.95, 2.8), (x * 1.05, -1.97, 2.64), 0.025, 0.0, bone, verts=4, smooth=False)
    for k in (-0.6, -0.3, 0.0, 0.3, 0.55):
        spot(tc, tr, front_d(tc, tr, 0, 1.8 + k * 0.8), (0.4 - 0.12 * abs(k), 0.1, 0.07), belly, seg=8)
    for p in ((0, -0.85, 3.3), (0, -0.5, 2.95), (0, -0.1, 2.55), (0, 0.4, 2.35), (0, 0.8, 1.75), (0, 1.1, 1.3), (0.2, 1.65, 0.55)):
        limb((p[0], p[1], p[2] - 0.15), (p[0], p[1] + 0.12, p[2] + 0.3), 0.08, 0.0, bone, verts=5, smooth=False)
    for sx in (-1, 1):
        for z in (2.05, 1.75, 1.45):
            part("sphere", (sx * 0.5, -0.32, z), (0.22, 0.04, 0.045), bone, rot=(0, 0.3 * sx, 0), seg=8)
    return finish("SM_Monster_Schattendrache", 7.5, b, tint=(0.08, -0.05, 0.1), seed=7.0, contrast=1.0, fscale=0.9)


# ---------------------------------------------------------------- 8 Schmiedegolem (Boss)
def build_golem():
    begin()
    iron = mat("MAT_DF_Iron", (0.34, 0.34, 0.37), 0.5, metal=0.75, vc=0.95)
    plate = mat("MAT_DF_Iron_Plate", (0.2, 0.19, 0.2), 0.55, metal=0.7)
    rust = mat("MAT_DF_Rust", (0.55, 0.28, 0.14), 0.8, metal=0.3)
    rivet = mat("MAT_DF_Rivet", (0.7, 0.5, 0.25), 0.35, metal=0.9, vc=0.5)
    fire = mat("MAT_DF_Furnace", (1.0, 0.2, 0.0), 0.4, emit=2.5)
    leather = mat("MAT_DF_Leather", (0.34, 0.21, 0.13), 0.9)
    dark = dark_mat()
    tc, tr = (0, 0, 1.75), (0.98, 0.78, 0.9)
    part("sphere", tc, tr, iron, seg=24, body=True)
    part("sphere", (0, 0, 1.2), (0.82, 0.66, 0.5), iron, seg=20, body=True)
    part("sphere", (0, 0, 0.9), (0.8, 0.62, 0.35), iron, seg=18, body=True)
    part("sphere", (0, -0.05, 2.5), (0.4, 0.35, 0.3), iron, seg=14, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 1.1, 0, 2.3), (0.5, 0.46, 0.46), iron, seg=16, body=True)
        limb((sx * 1.15, 0, 2.2), (sx * 1.3, -0.15, 1.4), 0.36, 0.34, iron, body=True)
        limb((sx * 1.3, -0.15, 1.4), (sx * 1.35, -0.4, 0.75), 0.34, 0.42, iron, body=True)
        part("sphere", (sx * 1.35, -0.45, 0.5), (0.5, 0.46, 0.46), iron, seg=16, body=True)
        limb((sx * 0.5, 0, 1.0), (sx * 0.55, -0.05, 0.35), 0.46, 0.43, iron, body=True)
        part("sphere", (sx * 0.55, -0.2, 0.22), (0.5, 0.7, 0.25), iron, seg=14, body=True)
    b = make_body(0.05, 3200, disp=[("CLOUDS", 0.5, 0.05), ("VORONOI", 0.2, 0.02)])
    # Amboss-Kopf
    part("cube", (0, -0.1, 2.68), (0.55, 0.4, 0.16), plate, smooth=False)
    part("cube", (0, -0.1, 2.98), (0.92, 0.5, 0.22), plate, smooth=False)
    limb((0.9, -0.1, 3.0), (1.5, -0.1, 2.9), 0.22, 0.04, plate, verts=8)
    for sx in (-1, 1):
        part("cube", (sx * 0.3, -0.63, 3.1), (0.27, 0.04, 0.05), dark, rot=(0, -0.3 * sx, 0), smooth=False)
        part("sphere", (sx * 0.3, -0.62, 2.95), (0.15, 0.04, 0.045), fire, seg=8)
        part("cube", (sx * 0.85, -0.5, 2.98), (0.04, 0.03, 0.04), rivet, smooth=False)
    # Schmelzofen
    spot(tc, tr, front_d(tc, tr, 0, 1.75), (0.45, 0.4, 0.12), fire)
    for dx in (-0.2, 0, 0.2):
        spot(tc, tr, front_d(tc, tr, dx, 1.75), (0.03, 0.4, 0.14), plate, sink=0.1, seg=8)
    for i in range(10):
        a = i * math.pi / 5
        spot(tc, tr, front_d(tc, tr, 0.62 * math.cos(a), 1.75 + 0.58 * math.sin(a)), (0.055, 0.055, 0.05), rivet, seg=6)
    for sx in (-1, 1):
        for z, ln in ((1.2, 0.28), (1.65, 0.22), (2.1, 0.2)):
            spot(tc, tr, front_d(tc, tr, sx * 0.82, z), (0.03, ln, 0.04), fire, spin=0.0, seg=6, sink=0.4)
        spot((sx * 1.1, 0, 2.3), (0.5, 0.46, 0.46), (sx * 0.3, -0.1, 1.0), (0.42, 0.38, 0.12), rust, kind="cube", spin=0.3 * sx, smooth=False)
        spot((sx * 1.1, 0, 2.3), (0.5, 0.46, 0.46), (sx * 0.9, -0.3, 0.2), (0.04, 0.3, 0.04), fire, seg=6)
        for d in ((0.25, -0.1, 1), (-0.1, 0.35, 1), (0.1, -0.4, 1)):
            spot((sx * 1.1, 0, 2.3), (0.5, 0.46, 0.46), (d[0] + sx * 0.3, d[1], d[2]), (0.06, 0.06, 0.05), rivet, seg=6)
        part("sphere", (sx * 1.3, -0.2, 1.4), (0.18, 0.18, 0.18), fire, seg=8)
        part("sphere", (sx * 0.55, -0.1, 0.6), (0.16, 0.2, 0.12), fire, seg=8)
        for dx in (-0.3, -0.1, 0.1, 0.3):
            spot((sx * 1.35, -0.45, 0.5), (0.5, 0.46, 0.46), (dx, -1, 0.35), (0.1, 0.1, 0.09), plate, seg=8)
        spot((sx * 0.55, -0.2, 0.22), (0.5, 0.7, 0.25), (0, -1, 0.1), (0.3, 0.1, 0.08), plate, kind="cube", smooth=False)
        spot((sx * 1.35, -0.4, 0.95), (0.5, 0.5, 0.5), (sx * 0.2, -1, 0), (0.2, 0.25, 0.1), rust, kind="cube", smooth=False)
    # Schornstein
    part("cyl", (0.8, 0.45, 3.0), (0.14, 0.14, 0.5), plate, seg=10, verts=8)
    part("cyl", (0.8, 0.45, 3.52), (0.2, 0.2, 0.05), rust, seg=10, verts=8)
    part("sphere", (0.8, 0.45, 3.55), (0.13, 0.13, 0.03), fire, seg=8)
    # Schuerze, Guertel
    part("cube", (0, -0.7, 0.88), (0.45, 0.05, 0.45), leather, rot=(0.15, 0, 0), smooth=False)
    part("cube", (0, -0.62, 1.38), (0.7, 0.07, 0.07), leather, smooth=False)
    part("cube", (0.18, -0.76, 0.7), (0.12, 0.04, 0.1), rivet, rot=(0.15, 0, 0), smooth=False)
    return finish("SM_Monster_Schmiedegolem", 10.5, b, tint=(0.05, 0.0, -0.05), seed=8.0, contrast=0.8, fscale=0.9)


BUILDERS = [("schleim", build_schleim), ("pilzgolem", build_pilz), ("steintroll", build_troll), ("glutkaefer", build_kaefer),
            ("moorkroete", build_kroete), ("eisgeist", build_geist), ("schattendrache", build_drache), ("schmiedegolem", build_golem)]
result = {}
for key, fn in BUILDERS:
    if ONLY is None or key in ONLY:
        result[key] = fn()

bpy.ops.wm.save_mainfile()
