import bpy
import math

bpy.ops.wm.save_mainfile()
R = math.radians
scene = bpy.context.scene
if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")

root = bpy.data.collections["COL_PumpSmash"]
col = bpy.data.collections.get("COL_Waffen")
if col is None:
    col = bpy.data.collections.new("COL_Waffen")
    root.children.link(col)
for ob in list(col.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
layer_col = bpy.context.view_layer.layer_collection.children["COL_PumpSmash"].children["COL_Waffen"]
bpy.context.view_layer.active_layer_collection = layer_col


def mat(name, rgb, rough=0.55, metal=0.0, emit=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit > 0:
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit
    m.diffuse_color = (*rgb, 1.0)
    return m


WOOD = mat("MAT_W_Holz", (0.42, 0.24, 0.11), 0.8)
WOOD_DARK = mat("MAT_W_HolzDunkel", (0.24, 0.13, 0.06), 0.85)
WOOD_LIGHT = mat("MAT_W_HolzHell", (0.6, 0.42, 0.25), 0.75)
LEATHER = mat("MAT_W_Leder", (0.17, 0.09, 0.05), 0.7)
STEEL = mat("MAT_W_Stahl", (0.66, 0.68, 0.72), 0.28, 0.9)
STEEL_DARK = mat("MAT_W_StahlDunkel", (0.3, 0.31, 0.34), 0.4, 0.85)
GOLD = mat("MAT_W_Gold", (0.95, 0.68, 0.2), 0.32, 1.0)
EMBER = mat("MAT_W_Glut", (1.0, 0.38, 0.06), 0.4, 0.0, 4.0)
FLAME = mat("MAT_W_Flamme", (1.0, 0.72, 0.15), 0.4, 0.0, 5.0)
BOLT = mat("MAT_W_Blitz", (1.0, 0.88, 0.3), 0.4, 0.0, 4.0)
CRYSTAL = mat("MAT_W_Kristall", (0.55, 0.8, 1.0), 0.12, 0.0, 1.6)
STAR = mat("MAT_W_Stern", (1.0, 0.8, 0.3), 0.3, 0.6, 1.2)
NAVY = mat("MAT_W_Griff", (0.1, 0.12, 0.25), 0.6)


def done(ob, m, smooth=True):
    if smooth:
        bpy.ops.object.shade_smooth()
    else:
        bpy.ops.object.shade_flat()
    ob.data.materials.append(m)
    return ob


def taper(loc, r1, r2, depth, m, verts=16, rot=(0, 0, 0), flat_y=None):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    ob = bpy.context.active_object
    if flat_y is not None:
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
        ob.scale = (1, flat_y, 1)
    return done(ob, m, smooth=verts > 6)


def ball(loc, r, m, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=10, radius=r, location=loc)
    ob = bpy.context.active_object
    ob.scale = scale
    return done(ob, m)


def star(loc, r, m):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=r, location=loc)
    return done(bpy.context.active_object, m, smooth=False)


def box(loc, half, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=2, location=loc, rotation=rot)
    ob = bpy.context.active_object
    ob.scale = half
    return done(ob, m, smooth=False)


def disc(loc, r, depth, m, squash_x=1.0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=r, depth=depth, location=loc, rotation=(R(90), 0, 0))
    ob = bpy.context.active_object
    ob.scale = (squash_x, 1, 1)
    return done(ob, m)


def finish(name, parts, x):
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    ob = bpy.context.active_object
    scene.cursor.location = (0, 0, 0)
    bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.name = name
    ob.data.name = name
    ob.location = (x, 12, 1.5)
    ob.rotation_euler = (0, R(45), 0)
    return ob


made = []

# Holzknueppel
made.append(finish("SM_Waffe_Knueppel", [
    taper((0, 0, -0.85), 0.07, 0.08, 0.7, LEATHER),
    taper((0, 0, 0.3), 0.1, 0.25, 1.6, WOOD),
    ball((0, 0, 1.1), 0.25, WOOD, (1, 1, 0.55)),
    ball((0.2, 0, 0.35), 0.07, WOOD_DARK),
    ball((-0.18, 0, 0.7), 0.065, WOOD_DARK),
    ball((0.06, -0.2, 0.55), 0.06, WOOD_DARK),
], 0))

# Eisenschwert
made.append(finish("SM_Waffe_Schwert", [
    box((0, 0, 0.25), (0.12, 0.025, 0.85), STEEL),
    taper((0, 0, 1.25), 0.17, 0.0, 0.3, STEEL, verts=4, rot=(0, 0, R(45)), flat_y=0.2),
    box((0, 0, -0.65), (0.38, 0.07, 0.06), STEEL_DARK),
    taper((0, 0, -0.95), 0.06, 0.06, 0.5, LEATHER),
    ball((0, 0, -1.25), 0.1, GOLD),
], 3))

# Kriegshammer
made.append(finish("SM_Waffe_Hammer", [
    taper((0, 0, -0.3), 0.06, 0.07, 1.8, WOOD),
    taper((0, 0, -1.0), 0.078, 0.078, 0.4, LEATHER),
    box((0, 0, 0.75), (0.42, 0.22, 0.22), STEEL_DARK),
    box((0.45, 0, 0.75), (0.04, 0.25, 0.25), STEEL),
    box((-0.45, 0, 0.75), (0.04, 0.25, 0.25), STEEL),
    taper((0, 0, 1.08), 0.08, 0.0, 0.25, STEEL),
], 6))

# Flammenaxt
made.append(finish("SM_Waffe_Axt", [
    taper((0, 0, -0.2), 0.06, 0.07, 2.0, WOOD),
    box((0.2, 0, 0.65), (0.22, 0.04, 0.18), STEEL_DARK),
    disc((0.5, 0, 0.65), 0.44, 0.05, EMBER, squash_x=0.62),
    disc((0.46, 0, 0.65), 0.42, 0.075, STEEL_DARK, squash_x=0.6),
    taper((-0.18, 0, 0.65), 0.08, 0.0, 0.25, STEEL, rot=(0, R(-90), 0)),
    taper((0.55, 0, 1.12), 0.07, 0.0, 0.28, FLAME),
    taper((0.78, 0, 0.98), 0.055, 0.0, 0.22, FLAME),
    taper((0.33, 0, 1.08), 0.05, 0.0, 0.2, EMBER),
], 9))

# Donnerspeer
made.append(finish("SM_Waffe_Speer", [
    taper((0, 0, -0.2), 0.045, 0.05, 2.2, WOOD_LIGHT),
    taper((0, 0, 1.15), 0.14, 0.0, 0.45, STEEL, verts=4, rot=(0, 0, R(45)), flat_y=0.35),
    ball((0, 0, 0.9), 0.08, GOLD, (1, 1, 1.3)),
    box((0.12, 0, 0.6), (0.025, 0.03, 0.14), BOLT, rot=(0, R(35), 0)),
    box((0.05, 0, 0.37), (0.025, 0.03, 0.14), BOLT, rot=(0, R(-35), 0)),
    box((0.12, 0, 0.14), (0.025, 0.03, 0.14), BOLT, rot=(0, R(35), 0)),
], 12))

# Sternenklinge
made.append(finish("SM_Waffe_Klinge", [
    box((0, 0, 0.3), (0.11, 0.02, 0.85), CRYSTAL),
    taper((0, 0, 1.3), 0.155, 0.0, 0.3, CRYSTAL, verts=4, rot=(0, 0, R(45)), flat_y=0.17),
    box((0, 0, -0.62), (0.32, 0.06, 0.05), GOLD),
    star((0, -0.04, -0.62), 0.17, STAR),
    taper((0, 0, -0.95), 0.06, 0.06, 0.5, NAVY),
    ball((0, 0, -1.25), 0.1, GOLD),
], 15))

result = {"waffen": [(o.name, len(o.data.polygons)) for o in made]}
