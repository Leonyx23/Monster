import bpy
import math

bpy.ops.wm.save_mainfile()

COL = bpy.data.collections["COL_Export"]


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


def part(kind, loc, scale, material, rot=(0, 0, 0), seg=24, smooth=True):
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=max(8, seg // 2), radius=1, location=loc, rotation=rot)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=seg, radius1=1, radius2=0, depth=2, location=loc, rotation=rot)
    elif kind == "cyl":
        bpy.ops.mesh.primitive_cylinder_add(vertices=seg, radius=1, depth=2, location=loc, rotation=rot)
    elif kind == "ico":
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1, location=loc, rotation=rot)
    ob = bpy.context.active_object
    ob.scale = scale
    if smooth:
        bpy.ops.object.shade_smooth()
    ob.data.materials.append(material)
    return ob


def finish(name, parts, x_offset):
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


old = bpy.data.objects.get("SM_Monster_Schleim")
if old is not None:
    bpy.data.objects.remove(old, do_unlink=True)

green = mat("MAT_Slime_Green", (0.25, 0.85, 0.30), rough=0.25)
light = mat("MAT_Slime_Highlight", (0.70, 1.00, 0.55), rough=0.2)
white = mat("MAT_Eye_White", (0.97, 0.97, 0.95), rough=0.3)
black = mat("MAT_Eye_Pupil", (0.03, 0.03, 0.05), rough=0.2)
mouth = mat("MAT_Mouth_Dark", (0.12, 0.05, 0.08), rough=0.6)

P = []
P.append(part("sphere", (0, 0, 0.72), (1.05, 0.95, 0.75), green))          # Körper
P.append(part("sphere", (0, 0.05, 1.25), (0.55, 0.5, 0.35), green))        # Kuppel
P.append(part("sphere", (-0.35, -0.55, 1.15), (0.22, 0.12, 0.12), light))  # Glanzfleck
for sx in (-1, 1):
    P.append(part("sphere", (sx * 0.32, -0.68, 1.05), (0.24, 0.2, 0.28), white))   # Augen
    P.append(part("sphere", (sx * 0.30, -0.86, 1.02), (0.11, 0.08, 0.13), black))  # Pupillen
P.append(part("sphere", (0, -0.86, 0.62), (0.28, 0.08, 0.12), mouth))     # Mund
for i, ang in enumerate((0.3, 1.4, 2.6, 3.9, 5.1)):                          # Tropfen am Boden
    r = 0.95
    P.append(part("sphere", (math.cos(ang) * r, math.sin(ang) * r * 0.9, 0.12), (0.28, 0.28, 0.14), green, seg=16))

ob = finish("SM_Monster_Schleim", P, -4.5)
tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
bpy.ops.wm.save_mainfile()
result = {"name": ob.name, "tris": tris, "dims": [round(d, 2) for d in ob.dimensions], "materials": [m.name for m in ob.data.materials]}
