import bpy
import math
from mathutils import Euler, Vector

bpy.ops.wm.save_mainfile()
scene = bpy.context.scene
render = scene.render
vs = scene.view_settings
waffen = bpy.data.collections["COL_Waffen"]


def setmat(name, rgb=None, rough=None, metal=None, emit=None):
    m = bpy.data.materials[name]
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    if rgb is not None:
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        m.diffuse_color = (*rgb, 1.0)
        if emit:
            bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
    if rough is not None:
        bsdf.inputs["Roughness"].default_value = rough
    if metal is not None:
        bsdf.inputs["Metallic"].default_value = metal
    if emit is not None:
        bsdf.inputs["Emission Strength"].default_value = emit


setmat("MAT_W_Holz", (0.3, 0.14, 0.05), 0.75)
setmat("MAT_W_HolzDunkel", (0.15, 0.07, 0.03), 0.8)
setmat("MAT_W_HolzHell", (0.42, 0.25, 0.11), 0.7)
setmat("MAT_W_Leder", (0.11, 0.05, 0.025), 0.6)
setmat("MAT_W_Stahl", (0.5, 0.52, 0.56), 0.32, 0.55)
setmat("MAT_W_StahlDunkel", (0.2, 0.21, 0.23), 0.42, 0.5)
setmat("MAT_W_Gold", (0.85, 0.52, 0.1), 0.3, 0.7)
setmat("MAT_W_Glut", (1.0, 0.25, 0.02), 0.4, 0.0, 1.6)
setmat("MAT_W_Flamme", (1.0, 0.5, 0.05), 0.4, 0.0, 2.0)
setmat("MAT_W_Blitz", (1.0, 0.75, 0.1), 0.4, 0.0, 1.8)
setmat("MAT_W_Kristall", (0.3, 0.6, 0.95), 0.15, 0.0, 0.7)
setmat("MAT_W_Stern", (1.0, 0.7, 0.2), 0.3, 0.5, 0.6)
setmat("MAT_W_Griff", (0.06, 0.07, 0.16), 0.55)

old = {
    "camera": scene.camera.name,
    "x": render.resolution_x,
    "y": render.resolution_y,
    "pct": render.resolution_percentage,
    "transparent": render.film_transparent,
    "hidden": {ob.name: ob.hide_render for ob in scene.objects},
    "exposure": vs.exposure,
    "look": vs.look,
}

cam = bpy.data.objects["CAM_Waffe"]
cam.data.type = "ORTHO"
cam.data.ortho_scale = 2.6
cam.rotation_euler = Euler((math.radians(78), 0, math.radians(14)), "XYZ")
forward = cam.rotation_euler.to_matrix() @ Vector((0, 0, -1))
scene.camera = cam

render.resolution_x = 256
render.resolution_y = 256
render.resolution_percentage = 100
render.film_transparent = True
render.image_settings.file_format = "PNG"
render.image_settings.color_mode = "RGBA"
vs.exposure = -0.4
try:
    vs.look = "AgX - Punchy"
except TypeError:
    pass


def show_only(name):
    for ob in scene.objects:
        if ob.type == "MESH":
            ob.hide_render = ob.name != name
    target = waffen.objects[name]
    cam.location = target.location - forward * 8


show_only("SM_Waffe_Knueppel")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\knueppel.png"
bpy.ops.render.render(write_still=True)

show_only("SM_Waffe_Schwert")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\schwert.png"
bpy.ops.render.render(write_still=True)

show_only("SM_Waffe_Hammer")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\hammer.png"
bpy.ops.render.render(write_still=True)

show_only("SM_Waffe_Axt")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\axt.png"
bpy.ops.render.render(write_still=True)

show_only("SM_Waffe_Speer")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\speer.png"
bpy.ops.render.render(write_still=True)

show_only("SM_Waffe_Klinge")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\klinge.png"
bpy.ops.render.render(write_still=True)

for ob in scene.objects:
    if ob.name in old["hidden"]:
        ob.hide_render = old["hidden"][ob.name]
scene.camera = bpy.data.objects[old["camera"]]
render.resolution_x = old["x"]
render.resolution_y = old["y"]
render.resolution_percentage = old["pct"]
render.film_transparent = old["transparent"]
vs.exposure = old["exposure"]
vs.look = old["look"]
render.filepath = "//render/"
bpy.ops.wm.save_mainfile()
result = {"look": vs.look}
