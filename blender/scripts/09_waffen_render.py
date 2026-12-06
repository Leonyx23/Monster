import bpy
import math

bpy.ops.wm.save_mainfile()
scene = bpy.context.scene
render = scene.render
waffen = bpy.data.collections["COL_Waffen"]

old = {
    "camera": scene.camera.name,
    "x": render.resolution_x,
    "y": render.resolution_y,
    "pct": render.resolution_percentage,
    "transparent": render.film_transparent,
    "hidden": {ob.name: ob.hide_render for ob in scene.objects},
}
bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
old_bg = tuple(bg.inputs["Color"].default_value)
old_strength = bg.inputs["Strength"].default_value

cam = bpy.data.objects.get("CAM_Waffe")
if cam is None:
    cam = bpy.data.objects.new("CAM_Waffe", bpy.data.cameras.new("CAM_Waffe"))
    bpy.data.collections["COL_Lights"].objects.link(cam)
cam.data.type = "ORTHO"
cam.data.ortho_scale = 2.5
cam.rotation_euler = (math.radians(90), 0, 0)
scene.camera = cam

render.resolution_x = 256
render.resolution_y = 256
render.resolution_percentage = 100
render.film_transparent = True
render.image_settings.file_format = "PNG"
render.image_settings.color_mode = "RGBA"
bg.inputs["Color"].default_value = (0.09, 0.075, 0.06, 1)
bg.inputs["Strength"].default_value = 1.0


def show_only(name):
    for ob in scene.objects:
        if ob.type == "MESH":
            ob.hide_render = ob.name != name
    target = waffen.objects[name]
    cam.location = (target.location.x, target.location.y - 8, target.location.z)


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
bg.inputs["Color"].default_value = old_bg
bg.inputs["Strength"].default_value = old_strength
render.filepath = "//render/"
bpy.ops.wm.save_mainfile()
result = {"ok": True}
