import bpy
import math

bpy.ops.wm.save_mainfile()

COL = bpy.data.collections["COL_Export"]
R = math.radians


def mat(name):
    return bpy.data.materials[name]


def part(kind, loc, scale, material, rot=(0, 0, 0), seg=20, smooth=True, verts=None):
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=max(8, seg // 2), radius=1, location=loc, rotation=rot)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=verts or 12, radius1=1, radius2=0, depth=2, location=loc, rotation=rot)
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


# ---------- Schattendrache, überarbeitet ----------
scale_p, belly, wing = mat("MAT_Dragon_Scale_Purple"), mat("MAT_Dragon_Belly_Lilac"), mat("MAT_Dragon_Wing_Dark")
eye_m, bone = mat("MAT_Emissive_Eye_Magenta"), mat("MAT_Bone_Ivory")
P = []
P.append(part("sphere", (0, 0.2, 1.0), (0.75, 0.9, 0.7), scale_p))
P.append(part("sphere", (0, -0.42, 0.95), (0.5, 0.32, 0.55), belly))
P.append(part("sphere", (0, -0.4, 1.55), (0.3, 0.3, 0.45), scale_p, rot=(R(30), 0, 0)))
P.append(part("sphere", (0, -0.7, 1.98), (0.42, 0.42, 0.36), scale_p))
P.append(part("sphere", (0, -1.08, 1.86), (0.28, 0.32, 0.19), scale_p))
for sx in (-1, 1):
    P.append(part("cone", (sx * 0.25, -0.55, 2.35), (0.08, 0.08, 0.3), bone, rot=(R(-25), R(sx * 15), 0), verts=10))
    P.append(part("sphere", (sx * 0.21, -0.98, 2.06), (0.09, 0.06, 0.07), eye_m, seg=10))
    P.append(part("cone", (sx * 0.12, -1.3, 1.72), (0.04, 0.04, 0.07), bone, rot=(R(180), 0, 0), verts=6))
    P.append(part("cone", (sx * 0.95, 0.55, 1.95), (0.75, 0.04, 0.6), wing, rot=(0, R(sx * -20), R(sx * 25)), verts=3, smooth=False))
    P.append(part("cone", (sx * 0.65, 0.5, 1.6), (0.07, 0.07, 0.55), bone, rot=(0, R(sx * -55), 0), verts=6))
    P.append(part("sphere", (sx * 0.45, -0.05, 0.3), (0.25, 0.32, 0.3), scale_p, seg=14))
    for cx in (-0.08, 0.08):
        P.append(part("cone", (sx * 0.45 + cx, -0.38, 0.06), (0.04, 0.04, 0.08), bone, rot=(R(-80), 0, 0), verts=6))
P.append(part("cone", (0, 1.25, 0.55), (0.25, 0.25, 0.8), scale_p, rot=(R(-75), 0, 0), verts=12))
for y, z in ((-0.15, 1.72), (0.25, 1.68), (0.65, 1.5), (1.0, 1.2)):
    P.append(part("cone", (0, y, z), (0.07, 0.12, 0.16), wing, verts=6, smooth=False))
drache = finish("SM_Monster_Schattendrache", P, 4.5)
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.wm.save_mainfile()

# ---------- Export: jedes Monster einzeln, am Ursprung, +Y oben ----------
report = {}


def export_one(name):
    ob = bpy.data.objects[name]
    x = ob.location.x
    ob.location.x = 0.0
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    report[name] = {
        "tris": sum(len(p.vertices) - 2 for p in ob.data.polygons),
        "dims": [round(d, 2) for d in ob.dimensions],
        "materials": len(ob.data.materials),
        "scale": list(ob.scale),
        "min_z": round(min((ob.matrix_world @ v.co).z for v in ob.data.vertices), 3),
    }
    return ob, x


ob, x = export_one("SM_Monster_Schleim")
bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\schleim.glb", export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_cameras=False, export_lights=False)
ob.location.x = x

ob, x = export_one("SM_Monster_Pilzgolem")
bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\pilzgolem.glb", export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_cameras=False, export_lights=False)
ob.location.x = x

ob, x = export_one("SM_Monster_Steintroll")
bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\steintroll.glb", export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_cameras=False, export_lights=False)
ob.location.x = x

ob, x = export_one("SM_Monster_Schattendrache")
bpy.ops.export_scene.gltf(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\models\\schattendrache.glb", export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_cameras=False, export_lights=False)
ob.location.x = x

bpy.ops.object.select_all(action="DESELECT")
bpy.ops.wm.save_mainfile()
result = report
