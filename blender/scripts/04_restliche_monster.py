import bpy
import math

bpy.ops.wm.save_mainfile()

COL = bpy.data.collections["COL_Export"]
R = math.radians


def mat(name, rgb, rough=0.55, emit=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    if emit > 0:
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit
    m.diffuse_color = (*rgb, 1.0)
    return m


def part(kind, loc, scale, material, rot=(0, 0, 0), seg=20, smooth=True, verts=None):
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=max(8, seg // 2), radius=1, location=loc, rotation=rot)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=verts or 12, radius1=1, radius2=0, depth=2, location=loc, rotation=rot)
    elif kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=2, location=loc, rotation=rot)
    elif kind == "ico":
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1, location=loc, rotation=rot)
    ob = bpy.context.active_object
    ob.scale = scale
    if smooth:
        bpy.ops.object.shade_smooth()
    else:
        bpy.ops.object.shade_flat()
    ob.data.materials.append(material)
    return ob


def finish(name, parts, x_offset):
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    ob = bpy.context.active_object
    ob.name = name
    ob.data.name = name
    bpy.context.scene.cursor.location = (0, 0, 0)
    bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    COL.objects.link(ob)
    ob.location.x = x_offset
    return ob


def stats(ob):
    return {"tris": sum(len(p.vertices) - 2 for p in ob.data.polygons), "dims": [round(d, 2) for d in ob.dimensions]}


out = {}
eye_black = mat("MAT_Eye_Pupil", (0.03, 0.03, 0.05), rough=0.2)
mouth = mat("MAT_Mouth_Dark", (0.12, 0.05, 0.08), rough=0.6)
bone = mat("MAT_Bone_Ivory", (0.92, 0.88, 0.75), rough=0.5)

# ---------- Pilzgolem ----------
cap = mat("MAT_Mushroom_Cap_Red", (0.85, 0.12, 0.10), rough=0.45)
spot = mat("MAT_Mushroom_Spot_White", (0.97, 0.95, 0.90), rough=0.5)
stem = mat("MAT_Mushroom_Stem_Beige", (0.93, 0.84, 0.66), rough=0.7)
gill = mat("MAT_Mushroom_Gill_Cream", (0.88, 0.78, 0.60), rough=0.8)
brown = mat("MAT_Wood_Brown", (0.40, 0.25, 0.15), rough=0.8)
P = []
P.append(part("sphere", (0, 0, 0.82), (0.55, 0.5, 0.72), stem))
P.append(part("sphere", (0, 0, 1.55), (1.0, 0.95, 0.5), cap))
P.append(part("sphere", (0, 0, 1.40), (0.88, 0.83, 0.12), gill))
for th, ph, s in ((R(-90), R(55), 0.17), (R(-40), R(40), 0.14), (R(-140), R(42), 0.15), (R(20), R(60), 0.16),
                  (R(160), R(60), 0.16), (R(90), R(45), 0.15), (R(-90), R(15), 0.13), (R(-15), R(75), 0.12), (R(-165), R(75), 0.12)):
    x, y, z = math.cos(th) * math.sin(ph) * 1.0, math.sin(th) * math.sin(ph) * 0.95, math.cos(ph) * 0.5
    P.append(part("sphere", (x, y, 1.55 + z), (s, s, s * 0.6), spot, seg=12))
for sx in (-1, 1):
    P.append(part("sphere", (sx * 0.19, -0.47, 1.0), (0.08, 0.05, 0.12), eye_black, seg=12))
    P.append(part("cube", (sx * 0.2, -0.5, 1.16), (0.12, 0.03, 0.025), brown, rot=(0, R(sx * 22), 0), smooth=False))
    P.append(part("sphere", (sx * 0.62, -0.08, 0.85), (0.17, 0.17, 0.32), stem, rot=(0, R(sx * 40), 0), seg=14))
    P.append(part("sphere", (sx * 0.26, -0.08, 0.1), (0.22, 0.28, 0.12), brown, seg=14))
P.append(part("sphere", (0, -0.5, 0.74), (0.17, 0.05, 0.07), mouth, seg=12))
ob = finish("SM_Monster_Pilzgolem", P, -1.5)
out["pilzgolem"] = stats(ob)

# ---------- Steintroll (kantig, flach schattiert) ----------
rock = mat("MAT_Stone_Grey", (0.45, 0.47, 0.50), rough=0.9)
rock_dark = mat("MAT_Stone_Dark", (0.30, 0.31, 0.34), rough=0.9)
moss = mat("MAT_Moss_Green", (0.30, 0.55, 0.20), rough=0.9)
glow = mat("MAT_Emissive_Eye_Yellow", (1.0, 0.85, 0.15), rough=0.3, emit=4.0)
P = []
P.append(part("ico", (0, 0, 1.05), (0.9, 0.7, 0.85), rock, smooth=False))
P.append(part("ico", (0, -0.22, 1.95), (0.42, 0.4, 0.38), rock, smooth=False))
P.append(part("cube", (0, -0.55, 2.08), (0.34, 0.1, 0.07), rock_dark, rot=(R(-10), 0, 0), smooth=False))
for sx in (-1, 1):
    P.append(part("sphere", (sx * 0.15, -0.58, 1.97), (0.07, 0.05, 0.06), glow, seg=10))
    P.append(part("cone", (sx * 0.12, -0.56, 1.8), (0.045, 0.045, 0.08), bone, verts=6, smooth=False))
    P.append(part("ico", (sx * 0.95, -0.05, 1.3), (0.3, 0.3, 0.45), rock, rot=(0, R(sx * 15), 0), smooth=False))
    P.append(part("ico", (sx * 1.05, -0.25, 0.55), (0.4, 0.4, 0.36), rock_dark, smooth=False))
    P.append(part("ico", (sx * 0.4, 0.0, 0.3), (0.3, 0.32, 0.32), rock_dark, smooth=False))
    P.append(part("ico", (sx * 0.55, 0.05, 1.72), (0.38, 0.32, 0.12), moss, smooth=False))
P.append(part("ico", (0, 0.1, 2.25), (0.25, 0.22, 0.08), moss, smooth=False))
ob = finish("SM_Monster_Steintroll", P, 1.5)
out["steintroll"] = stats(ob)

# ---------- Schattendrache (Boss) ----------
scale_p = mat("MAT_Dragon_Scale_Purple", (0.36, 0.14, 0.58), rough=0.4)
belly = mat("MAT_Dragon_Belly_Lilac", (0.65, 0.48, 0.80), rough=0.5)
wing = mat("MAT_Dragon_Wing_Dark", (0.18, 0.06, 0.32), rough=0.5)
eye_m = mat("MAT_Emissive_Eye_Magenta", (1.0, 0.2, 0.6), rough=0.3, emit=5.0)
P = []
P.append(part("sphere", (0, 0.2, 1.0), (0.75, 0.95, 0.7), scale_p))
P.append(part("sphere", (0, -0.28, 0.95), (0.5, 0.45, 0.58), belly))
P.append(part("sphere", (0, -0.4, 1.55), (0.3, 0.3, 0.45), scale_p, rot=(R(30), 0, 0)))
P.append(part("sphere", (0, -0.7, 1.95), (0.45, 0.5, 0.38), scale_p))
P.append(part("sphere", (0, -1.12, 1.84), (0.3, 0.33, 0.2), scale_p))
for sx in (-1, 1):
    P.append(part("cone", (sx * 0.25, -0.5, 2.35), (0.08, 0.08, 0.3), bone, rot=(R(-25), R(sx * 15), 0), verts=10))
    P.append(part("sphere", (sx * 0.2, -1.03, 2.03), (0.08, 0.05, 0.06), eye_m, seg=10))
    P.append(part("cone", (sx * 0.12, -1.35, 1.7), (0.04, 0.04, 0.07), bone, rot=(R(180), 0, 0), verts=6))
    P.append(part("cone", (sx * 1.05, 0.45, 1.75), (1.1, 0.05, 0.85), wing, rot=(0, R(sx * -30), R(sx * 15)), verts=3, smooth=False))
    P.append(part("sphere", (sx * 0.45, -0.05, 0.3), (0.25, 0.32, 0.3), scale_p, seg=14))
    for cx in (-0.08, 0.08):
        P.append(part("cone", (sx * 0.45 + cx, -0.38, 0.06), (0.04, 0.04, 0.08), bone, rot=(R(-80), 0, 0), verts=6))
P.append(part("cone", (0, 1.25, 0.55), (0.25, 0.25, 0.8), scale_p, rot=(R(-75), 0, 0), verts=12))
for i, (y, z) in enumerate(((-0.15, 1.72), (0.25, 1.68), (0.65, 1.5), (1.0, 1.2))):
    P.append(part("cone", (0, y, z), (0.07, 0.12, 0.16), wing, verts=6, smooth=False))
ob = finish("SM_Monster_Schattendrache", P, 4.5)
out["schattendrache"] = stats(ob)

bpy.ops.object.select_all(action="DESELECT")
bpy.ops.wm.save_mainfile()
result = out
