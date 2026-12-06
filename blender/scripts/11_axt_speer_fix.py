import bpy
import math
from mathutils import Euler, Vector

bpy.ops.wm.save_mainfile()
scene = bpy.context.scene
render = scene.render
vs = scene.view_settings
waffen = bpy.data.collections["COL_Waffen"]

axe = waffen.objects["SM_Waffe_Axt"]
steel = bpy.data.materials["MAT_W_Stahl"]
for i, slot in enumerate(axe.material_slots):
    if slot.material is not None and slot.material.name == "MAT_W_StahlDunkel":
        axe.material_slots[i].material = steel

bolt = bpy.data.materials["MAT_W_Blitz"]
bsdf = next(n for n in bolt.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
bsdf.inputs["Base Color"].default_value = (1.0, 0.55, 0.0, 1.0)
bsdf.inputs["Emission Color"].default_value = (1.0, 0.55, 0.0, 1.0)
bsdf.inputs["Emission Strength"].default_value = 2.5
bolt.diffuse_color = (1.0, 0.55, 0.0, 1.0)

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
forward = cam.rotation_euler.to_matrix() @ Vector((0, 0, -1))
scene.camera = cam
render.resolution_x = 256
render.resolution_y = 256
render.resolution_percentage = 100
render.film_transparent = True
vs.exposure = -0.4
try:
    vs.look = "AgX - Punchy"
except TypeError:
    pass


def show_only(name):
    for ob in scene.objects:
        if ob.type == "MESH":
            ob.hide_render = ob.name != name
    cam.location = waffen.objects[name].location - forward * 8


show_only("SM_Waffe_Axt")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\axt.png"
bpy.ops.render.render(write_still=True)

show_only("SM_Waffe_Speer")
render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\waffen\\speer.png"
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
result = {"ok": True}
