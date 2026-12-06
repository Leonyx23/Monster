import bpy
import bmesh
import math
from mathutils import Vector, Matrix

bpy.ops.wm.save_mainfile()
_a = bpy.context.active_object
if _a is not None and _a.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")

COL = bpy.data.collections["COL_Export"]
R = math.radians
BODY = []
DET = []


# ---------------------------------------------------------------- helpers
def mat(name, rgb, rough=0.55, emit=0.0, metal=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Emission Strength"].default_value = 0.0
    if emit > 0:
        b.inputs["Emission Color"].default_value = (*rgb, 1.0)
        b.inputs["Emission Strength"].default_value = emit
    m.diffuse_color = (*rgb, 1.0)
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
    """Flattened part on an ellipsoid surface. size = (horizontal, vertical, normal)."""
    p, n = surf(c, r, d)
    up = Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((0, 1, 0))
    x = up.cross(n).normalized()
    y = n.cross(x)
    rot = (Matrix((x, y, n)).transposed() @ Matrix.Rotation(spin, 3, "Z")).to_euler()
    return part(kind, p - n * size[2] * sink, size, m, rot=rot, seg=seg, smooth=smooth)


def curve(c, r, xs, zf, size, m):
    for x in xs:
        spot(c, r, front_d(c, r, x, zf(x)), size, m, seg=8)


M_HL = mat("MAT_V2_Eye_Highlight", (1.0, 1.0, 1.0), 0.2)
M_PUP = mat("MAT_V2_Eye_Pupil", (0.03, 0.03, 0.05), 0.2)
M_SCL = mat("MAT_V2_Eye_White", (0.97, 0.97, 0.95), 0.3)
M_MOUTH = mat("MAT_V2_Mouth_Dark", (0.12, 0.04, 0.07), 0.6)
M_BLUSH = mat("MAT_V2_Blush_Pink", (1.0, 0.45, 0.55), 0.6)
M_BONE = mat("MAT_V2_Bone_Ivory", (0.93, 0.88, 0.74), 0.5)


def eye(c, r, sclera, iris=None, pw=0.4, ph=0.4, look=(0.0, 0.0)):
    cx, cy, cz = c
    lx, lz = look[0] * r, look[1] * r
    part("sphere", (cx, cy, cz), (r, r * 0.8, r), sclera, seg=14)
    if iris is not None:
        part("sphere", (cx + lx, cy - 0.62 * r, cz + lz), (0.68 * r, 0.25 * r, 0.68 * r), iris, seg=12)
    py = cy - (0.72 if iris is not None else 0.62) * r
    part("sphere", (cx + lx, py, cz + lz), (pw * r, 0.22 * r, ph * r), M_PUP, seg=12)
    part("sphere", (cx + lx + 0.15 * r, cy - 0.9 * r, cz + lz + 0.2 * r), (0.13 * r, 0.08 * r, 0.13 * r), M_HL, seg=8)


def lid(c, r, m, tilt=0.0, off=0.0):
    dome((c[0], c[1], c[2] + off * r), (1.14 * r, 1.02 * r, 1.14 * r), m, rot=(0, tilt, 0))


def eye_on(c, r, x, z, er, sclera, iris=None, pw=0.4, ph=0.4, look=(0.0, 0.0), lidm=None, tilt=0.0, off=0.0, shift=0.04):
    p, _ = surf(c, r, front_d(c, r, x, z))
    ec = (p.x, p.y - shift, p.z)
    eye(ec, er, sclera, iris, pw, ph, look)
    if lidm is not None:
        lid(ec, er, lidm, tilt, off)


def join(obs):
    sel(obs[0])
    for o in obs:
        o.select_set(True)
    bpy.ops.object.join()
    ob = bpy.context.active_object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return ob


def make_body(voxel=0.05, target=3200, smooth=True):
    ob = join(BODY)
    bpy.ops.object.modifier_add(type="REMESH")
    mod = ob.modifiers[-1]
    mod.mode = "VOXEL"
    mod.voxel_size = voxel
    mod.adaptivity = 0.0
    bpy.ops.object.modifier_apply(modifier=mod.name)
    n = tris(ob)
    if n > target:
        bpy.ops.object.modifier_add(type="DECIMATE")
        dm = ob.modifiers[-1]
        dm.ratio = max(0.02, target / float(n))
        bpy.ops.object.modifier_apply(modifier=dm.name)
    set_smooth(ob, smooth)
    ob.data.update()
    return ob


def finish(name, x, body):
    old = bpy.data.objects.get(name)
    if old is not None:
        om = old.data
        bpy.data.objects.remove(old, do_unlink=True)
        if om is not None and om.users == 0:
            bpy.data.meshes.remove(om)
    ob = join([body] + DET)
    me = ob.data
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
    xs = [v.co.x for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    return {"tris": tris(ob), "dims": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2), round(max(zs) - min(zs), 2)]}


# ---------------------------------------------------------------- 1 Schleimklumpen
def build_schleim():
    begin()
    g = mat("MAT_V2_Slime_Green", (0.25, 0.85, 0.25), 0.4)
    shine = mat("MAT_V2_Slime_Shine", (0.8, 1.0, 0.8), 0.3)
    c, r = (0, 0, 0.95), (1.0, 0.9, 0.9)
    part("sphere", c, r, g, seg=24, body=True)
    part("sphere", (0.1, 0.05, 1.75), (0.55, 0.5, 0.4), g, seg=20, body=True)
    part("sphere", (0, 0, 0.4), (1.25, 1.1, 0.4), g, seg=24, body=True)
    for x, y, s in ((-1.1, -0.45, 0.22), (0.9, -0.8, 0.2), (0.1, -1.05, 0.17), (-0.55, -0.95, 0.15), (1.2, 0.1, 0.18)):
        part("sphere", (x, y, 0.55), (s, s, 0.55), g, seg=12, body=True)
    b = make_body(0.05, 3200)
    for sx in (-1, 1):
        eye_on(c, r, sx * 0.33, 1.62, 0.3, M_SCL, pw=0.45, ph=0.45, look=(0.1 * sx, 0.12), shift=0.08)
        spot(c, r, front_d(c, r, sx * 0.72, 1.0), (0.17, 0.12, 0.06), M_BLUSH)
    curve(c, r, [i * 0.1 for i in range(-5, 6)], lambda x: 1.0 + 0.9 * x * x, (0.08, 0.07, 0.06), M_MOUTH)
    spot(c, r, front_d(c, r, 0.2, 0.98), (0.07, 0.09, 0.04), M_SCL, kind="cube", smooth=False, seg=8)
    spot(c, r, (-0.3, -0.2, 1.0), (0.2, 0.11, 0.04), shine)
    return finish("SM_Monster_Schleim", -10.5, b)


# ---------------------------------------------------------------- 2 Pilzgolem
def build_pilz():
    begin()
    stem = mat("MAT_V2_Mushroom_Stem", (0.93, 0.84, 0.66), 0.7)
    cap = mat("MAT_V2_Mushroom_Cap", (0.85, 0.12, 0.10), 0.45)
    spotm = mat("MAT_V2_Mushroom_Spot", (0.98, 0.95, 0.88), 0.5)
    gill = mat("MAT_V2_Mushroom_Gill", (0.86, 0.72, 0.5), 0.8)
    c, r = (0, 0, 0.95), (0.62, 0.56, 0.9)
    part("sphere", c, r, stem, seg=24, body=True)
    for sx in (-1, 1):
        limb((sx * 0.5, 0, 1.15), (sx * 0.95, -0.15, 0.7), 0.2, 0.17, stem, body=True)
        part("sphere", (sx * 0.98, -0.17, 0.65), (0.2, 0.2, 0.2), stem, seg=12, body=True)
        part("sphere", (sx * 0.3, -0.1, 0.18), (0.32, 0.42, 0.18), stem, seg=14, body=True)
    b = make_body(0.045, 3000)
    dome((0, 0, 1.6), (1.25, 1.15, 0.8), cap, seg=24)
    part("cyl", (0, 0, 1.6), (1.25, 1.15, 0.05), gill, seg=24, verts=24)
    cc, cr = (0, 0, 1.6), (1.25, 1.15, 0.8)
    for d, s in (((0, -1, 0.9), 0.24), ((-0.8, -0.6, 0.8), 0.17), ((0.8, -0.5, 0.7), 0.2), ((-1, 0.2, 0.7), 0.18), ((1, 0.1, 0.8), 0.16),
                 ((0.3, 0.7, 0.9), 0.2), ((-0.5, 0.5, 1.0), 0.15), ((0, 0.05, 1.0), 0.22), ((-0.35, -0.45, 1.2), 0.14)):
        spot(cc, cr, d, (s, s, s * 0.35), spotm, seg=12)
    for sx in (-1, 1):
        eye_on(c, r, sx * 0.2, 1.2, 0.17, M_SCL, pw=0.5, ph=0.5, look=(0, -0.15), lidm=stem, tilt=0.3 * sx, off=-0.12)
        spot(c, r, front_d(c, r, sx * 0.38, 1.0), (0.1, 0.07, 0.04), M_BLUSH)
    spot(c, r, front_d(c, r, 0, 0.92), (0.08, 0.06, 0.04), M_MOUTH)
    return finish("SM_Monster_Pilzgolem", -7.5, b)


# ---------------------------------------------------------------- 3 Steintroll
def build_troll():
    begin()
    rock = mat("MAT_V2_Stone_Grey", (0.48, 0.5, 0.54), 0.9)
    rock_d = mat("MAT_V2_Stone_Dark", (0.28, 0.3, 0.34), 0.9)
    moss = mat("MAT_V2_Moss", (0.3, 0.6, 0.2), 0.9)
    glow = mat("MAT_V2_Eye_Yellow_Glow", (1.0, 0.85, 0.15), 0.3, emit=3.0)
    tc, tr = (0, 0, 1.05), (0.85, 0.7, 0.8)
    hc, hr = (0, -0.2, 1.95), (0.45, 0.42, 0.4)
    part("ico", tc, tr, rock, body=True, seg=16)
    part("ico", hc, hr, rock, body=True, seg=16)
    part("ico", (0, -0.4, 1.72), (0.38, 0.22, 0.15), rock, body=True, seg=16)
    for sx in (-1, 1):
        part("ico", (sx * 0.95, 0, 1.5), (0.45, 0.4, 0.38), rock, body=True, seg=16)
        limb((sx * 1.05, 0, 1.4), (sx * 1.12, -0.1, 0.65), 0.3, 0.28, rock, body=True, verts=7)
        part("ico", (sx * 1.12, -0.2, 0.35), (0.4, 0.4, 0.35), rock, body=True, seg=16)
        part("ico", (sx * 0.4, 0, 0.3), (0.33, 0.35, 0.32), rock, body=True, seg=16)
    b = make_body(0.09, 2600, smooth=False)
    part("cube", (0, -0.55, 2.1), (0.36, 0.1, 0.07), rock_d, rot=(R(-10), 0, 0), smooth=False)
    spot(hc, hr, front_d(hc, hr, 0, 1.82), (0.26, 0.05, 0.04), M_MOUTH, kind="cube", smooth=False, seg=8)
    for sx in (-1, 1):
        p, _ = surf(hc, hr, front_d(hc, hr, sx * 0.16, 2.0))
        part("sphere", (p.x, p.y - 0.02, p.z), (0.075, 0.05, 0.065), glow, seg=10)
        p, _ = surf(hc, hr, front_d(hc, hr, sx * 0.22, 1.8))
        limb((p.x, p.y - 0.04, p.z - 0.05), (p.x + sx * 0.03, p.y - 0.08, p.z + 0.2), 0.07, 0.01, M_BONE, verts=5, smooth=False)
        spot(tc, tr, (sx * 0.4, -1, 0.3), (0.3, 0.25, 0.12), rock_d, kind="ico", smooth=False, seg=8)
        spot((sx * 0.95, 0, 1.5), (0.45, 0.4, 0.38), (sx * 0.2, 0, 1), (0.3, 0.26, 0.1), moss, kind="ico", smooth=False, seg=8)
        for dx, dy in ((0.0, 0.0), (0.12, 0.1), (-0.1, 0.12)):
            p, _ = surf((sx * 0.95, 0, 1.5), (0.45, 0.4, 0.38), (sx * 0.2 + dx, dy, 1))
            limb(p, (p.x + dx * 0.5, p.y + dy * 0.5, p.z + 0.2), 0.05, 0.0, moss, verts=4, smooth=False)
    spot(hc, hr, (0, 0, 1), (0.26, 0.22, 0.09), moss, kind="ico", smooth=False, seg=8)
    for dx in (-0.1, 0.05, 0.15):
        p, _ = surf(hc, hr, (dx, 0.05, 1))
        limb(p, (p.x + dx, p.y, p.z + 0.2), 0.05, 0.0, moss, verts=4, smooth=False)
    return finish("SM_Monster_Steintroll", -4.5, b)


# ---------------------------------------------------------------- 4 Glutkaefer
def build_kaefer():
    begin()
    shell = mat("MAT_V2_Beetle_Shell", (0.16, 0.10, 0.19), 0.45)
    horn = mat("MAT_V2_Beetle_Horn", (0.85, 0.32, 0.1), 0.5)
    ember = mat("MAT_V2_Ember_Orange", (1.0, 0.45, 0.05), 0.4, emit=2.5)
    iris = mat("MAT_V2_Beetle_Iris", (1.0, 0.8, 0.2), 0.4)
    sc, sr = (0, 0.2, 0.95), (1.0, 1.25, 0.8)
    hc, hr = (0, -1.2, 1.0), (0.6, 0.55, 0.5)
    part("sphere", sc, sr, shell, seg=24, body=True)
    part("sphere", hc, hr, shell, seg=20, body=True)
    for sx in (-1, 1):
        for y in (-0.6, 0.2, 1.0):
            limb((sx * 0.8, y, 0.95), (sx * 1.3, y, 0.55), 0.13, 0.11, shell, body=True)
            limb((sx * 1.3, y, 0.55), (sx * 1.45, y, 0.08), 0.11, 0.08, shell, body=True)
            part("sphere", (sx * 1.45, y, 0.1), (0.13, 0.15, 0.1), shell, seg=10, body=True)
    b = make_body(0.045, 3200)
    for sx in (-1, 1):
        eye_on(hc, hr, sx * 0.3, 1.3, 0.3, M_SCL, iris=iris, pw=0.28, ph=0.28, look=(-0.15 * sx, 0.15 * sx), shift=0.1)
        limb((sx * 0.2, -1.35, 1.45), (sx * 0.5, -1.5, 2.0), 0.04, 0.035, shell)
        part("sphere", (sx * 0.5, -1.5, 2.02), (0.09, 0.09, 0.09), ember, seg=10)
        limb((sx * 0.2, -1.65, 0.8), (sx * 0.05, -1.95, 0.65), 0.1, 0.02, horn, verts=6)
    limb((0, -1.4, 1.5), (0, -1.75, 1.75), 0.08, 0.02, horn, verts=6)
    for y in (-0.8, -0.35, 0.1, 0.55, 1.0):
        spot(sc, sr, (0, y - 0.2, 1.5), (0.06, 0.22, 0.04), ember, seg=8)
    for sx in (-1, 1):
        for x, y, sp in ((0.35, -0.5, 0.8), (0.4, 0.2, -0.8), (0.65, 0.7, 0.9), (0.2, -0.1, 0.0)):
            spot(sc, sr, (sx * x, y - 0.2, 1.3), (0.05, 0.2, 0.04), ember, spin=sp * sx, seg=8)
    return finish("SM_Monster_Glutkaefer", -1.5, b)


# ---------------------------------------------------------------- 5 Moorkroete
def build_kroete():
    begin()
    olive = mat("MAT_V2_Toad_Olive", (0.42, 0.5, 0.17), 0.6)
    wart = mat("MAT_V2_Toad_Wart", (0.27, 0.33, 0.1), 0.7)
    lidm = mat("MAT_V2_Toad_Lid", (0.3, 0.37, 0.12), 0.6)
    throat = mat("MAT_V2_Toad_Throat", (0.78, 0.78, 0.45), 0.6)
    eyem = mat("MAT_V2_Toad_Eye", (0.95, 0.88, 0.45), 0.3)
    tc, tr = (0, 0.15, 0.95), (1.2, 1.05, 0.85)
    hc, hr = (0, -0.5, 1.35), (1.05, 0.7, 0.5)
    part("sphere", tc, tr, olive, seg=24, body=True)
    part("sphere", hc, hr, olive, seg=24, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 0.5, -0.55, 1.8), (0.33, 0.3, 0.28), olive, seg=14, body=True)
        part("sphere", (sx * 0.95, 0.45, 0.55), (0.5, 0.75, 0.55), olive, seg=16, body=True)
        part("sphere", (sx * 1.05, -0.45, 0.12), (0.45, 0.55, 0.12), olive, seg=14, body=True)
        for dx in (-0.25, 0, 0.25):
            part("sphere", (sx * 1.05 + dx, -0.95, 0.1), (0.1, 0.12, 0.1), olive, seg=8, body=True)
        limb((sx * 0.7, -0.6, 1.1), (sx * 0.8, -0.9, 0.2), 0.22, 0.18, olive, body=True)
        part("sphere", (sx * 0.8, -1.0, 0.12), (0.28, 0.32, 0.12), olive, seg=12, body=True)
    b = make_body(0.05, 3000)
    ec, er = (0, -0.55, 1.8), (1.0, 1.0, 1.0)
    for sx in (-1, 1):
        c = (sx * 0.5, -0.74, 1.85)
        eye(c, 0.24, eyem, pw=0.5, ph=0.17, look=(0, -0.1))
        lid(c, 0.24, lidm, tilt=-0.28 * sx, off=0.0)
    curve(hc, hr, [i * 0.15 for i in range(-5, 6)], lambda x: 1.18 - 0.22 * (x / 0.75) ** 2, (0.07, 0.06, 0.05), M_MOUTH)
    spot(hc, hr, (0, -1, -0.8), (0.5, 0.26, 0.12), throat)
    for d, s in (((0.5, 0.3, 1), 0.14), ((-0.5, 0.3, 1), 0.12), ((0.9, 0.2, 0.5), 0.13), ((-0.9, 0.2, 0.5), 0.14), ((0, 0.8, 0.7), 0.15),
                 ((0.6, 0.9, 0.4), 0.12), ((-0.6, 0.9, 0.4), 0.13), ((0, 0.2, 1.2), 0.12), ((0.25, -0.1, 1.2), 0.1), ((-0.3, 0.0, 1.1), 0.09)):
        spot(tc, tr, d, (s, s, s * 0.75), wart, seg=8)
    for sx in (-1, 1):
        spot(hc, hr, (sx * 0.35, -0.4, 1), (0.08, 0.08, 0.06), wart, seg=8)
        spot(hc, hr, front_d(hc, hr, sx * 0.9, 1.5), (0.09, 0.08, 0.06), wart, seg=8)
    return finish("SM_Monster_Moorkroete", 1.5, b)


# ---------------------------------------------------------------- 6 Eisgeist
def build_geist():
    begin()
    ice = mat("MAT_V2_Ice_Body", (0.62, 0.9, 1.0), 0.35)
    icicle = mat("MAT_V2_Ice_Spike", (0.85, 0.97, 1.0), 0.25)
    glow = mat("MAT_V2_Ice_Eye_Glow", (0.2, 0.6, 1.0), 0.3, emit=2.5)
    blush = mat("MAT_V2_Ice_Blush", (0.45, 0.72, 1.0), 0.5)
    c, r = (0, 0, 1.35), (0.85, 0.8, 0.75)
    part("sphere", c, r, ice, seg=24, body=True)
    part("sphere", (0, 0.05, 0.9), (0.65, 0.6, 0.55), ice, seg=20, body=True)
    for p, rad in (((0, 0.15, 0.5), 0.4), ((0.18, 0.28, 0.32), 0.3), ((0.4, 0.35, 0.17), 0.2), ((0.62, 0.35, 0.1), 0.1)):
        part("sphere", p, (rad, rad, rad), ice, seg=14, body=True)
    for sx in (-1, 1):
        limb((sx * 0.7, -0.2, 1.4), (sx * 1.1, -0.45, 1.0), 0.17, 0.11, ice, body=True)
        part("sphere", (sx * 1.12, -0.47, 0.98), (0.15, 0.15, 0.15), ice, seg=10, body=True)
    b = make_body(0.045, 3200)
    for sx in (-1, 1):
        eye_on(c, r, sx * 0.33, 1.5, 0.27, M_SCL, iris=glow, pw=0.35, ph=0.35, look=(0, 0.05), shift=0.06)
        spot(c, r, front_d(c, r, sx * 0.55, 1.1), (0.14, 0.1, 0.05), blush)
    spot(c, r, front_d(c, r, 0, 1.0), (0.1, 0.12, 0.05), M_MOUTH)
    for x, h in ((-0.5, 0.32), (-0.25, 0.45), (0, 0.55), (0.25, 0.45), (0.5, 0.32)):
        p, n = surf(c, r, (x, 0.0, 1.0))
        limb(p - n * 0.05, p + Vector((x * 0.5, 0, 0)) + n * h, 0.1, 0.0, icicle, verts=5, smooth=False)
    return finish("SM_Monster_Eisgeist", 4.5, b)


# ---------------------------------------------------------------- 7 Schattendrache
def wing(sx, m):
    pts = [(0.7, 0.55, 1.7), (1.5, 0.7, 2.55), (2.5, 0.9, 2.9), (2.05, 0.85, 2.2), (2.55, 0.9, 1.9), (1.95, 0.85, 1.65), (1.7, 0.85, 1.2)]
    verts = [(sx * x, y, z) for x, y, z in pts]
    faces = [(0, i, i + 1) if sx > 0 else (0, i + 1, i) for i in range(1, 6)]
    me = bpy.data.meshes.new("wing_tmp")
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new("wing_tmp", me)
    COL.objects.link(ob)
    sel(ob)
    bpy.ops.object.modifier_add(type="SOLIDIFY")
    sm = ob.modifiers[-1]
    sm.thickness = 0.05
    sm.offset = 0.0
    bpy.ops.object.modifier_apply(modifier=sm.name)
    set_smooth(ob, False)
    ob.data.materials.append(m)
    DET.append(ob)


def build_drache():
    begin()
    sc_m = mat("MAT_V2_Dragon_Scale", (0.38, 0.15, 0.6), 0.45)
    belly = mat("MAT_V2_Dragon_Belly", (0.72, 0.52, 0.86), 0.5)
    wing_m = mat("MAT_V2_Dragon_Wing", (0.24, 0.08, 0.4), 0.5)
    dark = mat("MAT_V2_Dragon_Dark", (0.15, 0.05, 0.28), 0.5)
    eye_g = mat("MAT_V2_Dragon_Eye_Glow", (1.0, 0.2, 0.65), 0.3, emit=3.0)
    tc, tr = (0, 0.2, 1.05), (0.95, 0.8, 0.95)
    hc, hr = (0, -0.35, 2.1), (0.7, 0.65, 0.55)
    sn, snr = (0, -0.9, 1.95), (0.4, 0.45, 0.28)
    part("sphere", tc, tr, sc_m, seg=24, body=True)
    part("sphere", hc, hr, sc_m, seg=20, body=True)
    part("sphere", sn, snr, sc_m, seg=16, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 0.75, 0.0, 0.5), (0.42, 0.6, 0.5), sc_m, seg=16, body=True)
        part("sphere", (sx * 0.6, -0.8, 0.12), (0.35, 0.5, 0.13), sc_m, seg=12, body=True)
        limb((sx * 0.75, -0.35, 1.6), (sx * 0.85, -0.8, 0.85), 0.2, 0.16, sc_m, body=True)
        part("sphere", (sx * 0.87, -0.88, 0.78), (0.2, 0.2, 0.2), sc_m, seg=10, body=True)
    limb((0, 0.8, 0.7), (0.5, 1.5, 0.3), 0.4, 0.22, sc_m, body=True)
    limb((0.5, 1.5, 0.3), (1.0, 1.8, 0.15), 0.22, 0.1, sc_m, body=True)
    b = make_body(0.05, 2800)
    for sx in (-1, 1):
        for dx in (-0.2, 0, 0.2):
            limb((sx * 0.6 + dx, -1.15, 0.12), (sx * 0.6 + dx, -1.4, 0.08), 0.07, 0.0, M_BONE, verts=6, smooth=False)
        limb((sx * 0.4, -0.25, 2.5), (sx * 0.72, 0.15, 3.0), 0.16, 0.0, M_BONE, verts=7)
        eye_on(hc, hr, sx * 0.3, 2.3, 0.2, eye_g, pw=0.13, ph=0.68, lidm=dark, tilt=-0.35 * sx, off=0.3, shift=0.06)
        spot(sn, snr, (sx * 0.12, -1, 0.2), (0.04, 0.035, 0.03), M_MOUTH, seg=8)
        limb((sx * 0.2, -1.25, 1.88), (sx * 0.2, -1.27, 1.7), 0.04, 0.0, M_BONE, verts=5, smooth=False)
        wing(sx, wing_m)
        limb((sx * 0.7, 0.55, 1.7), (sx * 1.5, 0.7, 2.55), 0.09, 0.07, dark)
        limb((sx * 1.5, 0.7, 2.55), (sx * 2.5, 0.9, 2.9), 0.07, 0.03, dark, verts=6)
        limb((sx * 1.5, 0.7, 2.55), (sx * 2.55, 0.9, 1.9), 0.06, 0.03, dark, verts=6)
        limb((sx * 1.5, 0.7, 2.55), (sx * 1.7, 0.85, 1.2), 0.06, 0.03, dark, verts=6)
    curve(sn, snr, [i * 0.1 for i in range(-3, 4)], lambda x: 1.85 - 0.1 * (x / 0.3) ** 2, (0.06, 0.05, 0.04), M_MOUTH)
    for k in (-0.45, -0.2, 0.05, 0.3, 0.55):
        spot(tc, tr, front_d(tc, tr, 0, 1.05 + k * 0.9), (0.42 - 0.12 * abs(k), 0.13, 0.1), belly, kind="sphere", seg=10)
    for dz, h in ((1.2, 0.35), (0.7, 0.32), (0.2, 0.28)):
        p, n = surf(tc, tr, (0, 1.0, dz))
        limb(p - n * 0.05, p + n * h, 0.13, 0.0, dark, verts=5, smooth=False)
    p, n = surf(hc, hr, (0, 0.5, 0.9))
    limb(p - n * 0.05, p + n * 0.28, 0.1, 0.0, dark, verts=5, smooth=False)
    limb((1.0, 1.8, 0.15), (1.4, 1.95, 0.3), 0.12, 0.0, dark, verts=5, smooth=False)
    return finish("SM_Monster_Schattendrache", 7.5, b)


# ---------------------------------------------------------------- 8 Schmiedegolem
def build_golem():
    begin()
    iron = mat("MAT_V2_Iron_Body", (0.2, 0.21, 0.26), 0.5, metal=0.5)
    plate = mat("MAT_V2_Iron_Plate", (0.1, 0.1, 0.13), 0.5, metal=0.5)
    rivet = mat("MAT_V2_Rivet", (0.55, 0.55, 0.6), 0.35, metal=0.8)
    fire = mat("MAT_V2_Furnace_Fire", (1.0, 0.4, 0.05), 0.4, emit=2.8)
    eye_g = mat("MAT_V2_Golem_Eye_Glow", (1.0, 0.5, 0.1), 0.3, emit=2.5)
    leather = mat("MAT_V2_Leather", (0.5, 0.3, 0.14), 0.8)
    tc, tr = (0, 0, 1.45), (1.0, 0.75, 0.9)
    part("sphere", tc, tr, iron, seg=24, body=True)
    part("sphere", (0, 0, 0.95), (0.8, 0.62, 0.5), iron, seg=20, body=True)
    for sx in (-1, 1):
        part("sphere", (sx * 1.05, 0, 2.0), (0.5, 0.45, 0.45), iron, seg=16, body=True)
        limb((sx * 1.15, 0, 1.9), (sx * 1.35, -0.2, 1.1), 0.4, 0.34, iron, body=True)
        part("sphere", (sx * 1.4, -0.28, 0.7), (0.55, 0.55, 0.55), iron, seg=18, body=True)
        limb((sx * 0.5, 0, 0.95), (sx * 0.55, -0.05, 0.3), 0.4, 0.36, iron, body=True)
        part("sphere", (sx * 0.55, -0.2, 0.2), (0.45, 0.6, 0.2), iron, seg=14, body=True)
    b = make_body(0.05, 3000)
    # anvil head
    part("cube", (0, -0.1, 2.3), (0.55, 0.38, 0.07), plate, smooth=False)
    part("cube", (0, -0.1, 2.45), (0.32, 0.3, 0.14), plate, smooth=False)
    part("cube", (0, -0.1, 2.78), (0.8, 0.42, 0.2), plate, smooth=False)
    limb((0.75, -0.1, 2.8), (1.35, -0.1, 2.72), 0.19, 0.04, plate, verts=8)
    for sx in (-1, 1):
        c = (sx * 0.3, -0.5, 2.78)
        eye(c, 0.17, eye_g, pw=0.5, ph=0.5, look=(0, -0.05))
        lid(c, 0.17, plate, tilt=-0.3 * sx, off=0.2)
        for dx, dz in ((sx * 0.7, 2.9), (sx * 0.7, 2.68)):
            part("sphere", (dx, -0.52, dz), (0.04, 0.04, 0.04), rivet, seg=8)
    # furnace chest
    spot(tc, tr, front_d(tc, tr, 0, 1.55), (0.45, 0.38, 0.1), fire)
    for dx in (-0.2, 0, 0.2):
        spot(tc, tr, front_d(tc, tr, dx, 1.55), (0.035, 0.36, 0.12), plate, sink=0.1, seg=8)
    for i in range(8):
        a = i * math.pi / 4
        spot(tc, tr, front_d(tc, tr, 0.58 * math.cos(a), 1.55 + 0.52 * math.sin(a)), (0.06, 0.06, 0.05), rivet, seg=8)
    for sx in (-1, 1):
        for d in ((0.2, 0.3, 1), (-0.2, 0.3, 1), (0.0, -0.3, 1)):
            spot((sx * 1.05, 0, 2.0), (0.5, 0.45, 0.45), (d[0] + sx * 0.3, d[1], d[2]), (0.07, 0.07, 0.06), rivet, seg=8)
        for dx in (-0.3, -0.1, 0.1, 0.3):
            spot((sx * 1.4, -0.28, 0.7), (0.55, 0.55, 0.55), (dx, -1, 0.35), (0.11, 0.11, 0.1), plate, seg=8)
    # apron
    part("cube", (0, -0.69, 0.75), (0.42, 0.05, 0.45), leather, rot=(0.2, 0, 0), smooth=False)
    part("cube", (0, -0.8, 1.2), (0.45, 0.08, 0.07), leather, smooth=False)
    part("cube", (0.18, -0.74, 0.55), (0.12, 0.04, 0.1), plate, rot=(0.2, 0, 0), smooth=False)
    return finish("SM_Monster_Schmiedegolem", 10.5, b)


result = {}
result["SM_Monster_Schleim"] = build_schleim()
result["SM_Monster_Pilzgolem"] = build_pilz()
result["SM_Monster_Steintroll"] = build_troll()
result["SM_Monster_Glutkaefer"] = build_kaefer()
result["SM_Monster_Moorkroete"] = build_kroete()
result["SM_Monster_Eisgeist"] = build_geist()
result["SM_Monster_Schattendrache"] = build_drache()
result["SM_Monster_Schmiedegolem"] = build_golem()

bpy.ops.wm.save_mainfile()
