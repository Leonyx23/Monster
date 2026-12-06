import bpy
import math
from mathutils import Euler, Vector

bpy.ops.wm.save_mainfile()
scene = bpy.context.scene
render = scene.render
vs = scene.view_settings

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

cam = bpy.data.objects.get("CAM_Reihe")
if cam is None:
    cam = bpy.data.objects.new("CAM_Reihe", bpy.data.cameras.new("CAM_Reihe"))
    bpy.data.collections["COL_Lights"].objects.link(cam)
cam.data.type = "ORTHO"
cam.data.ortho_scale = 12.6
cam.rotation_euler = Euler((math.radians(82), 0, 0), "XYZ")
forward = cam.rotation_euler.to_matrix() @ Vector((0, 0, -1))
cam.location = Vector((0.3, 0, 1.35)) - forward * 20
scene.camera = cam

monsters = {ob.name for ob in bpy.data.collections["COL_Export"].objects}
for ob in scene.objects:
    if ob.type == "MESH":
        ob.hide_render = ob.name not in monsters

render.resolution_x = 1080
render.resolution_y = 440
render.resolution_percentage = 100
render.film_transparent = True
render.image_settings.file_format = "PNG"
render.image_settings.color_mode = "RGBA"
vs.exposure = -0.3
try:
    vs.look = "AgX - Punchy"
except TypeError:
    pass

render.filepath = "C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\icons\\monster-reihe.png"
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
