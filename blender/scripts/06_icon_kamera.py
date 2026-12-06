import bpy
import math

bpy.ops.wm.save_mainfile()
scene = bpy.context.scene
helpers = bpy.data.collections["COL_Lights"]

cam = bpy.data.objects.get("CAM_Icon")
if cam is None:
    cam = bpy.data.objects.new("CAM_Icon", bpy.data.cameras.new("CAM_Icon"))
    helpers.objects.link(cam)
slime = bpy.data.objects["SM_Monster_Schleim"]
cam.location = (slime.location.x + 0.9, -4.6, 1.75)
cam.rotation_euler = (math.radians(86), 0, math.radians(11))
cam.data.lens = 50
scene.camera = cam

for ob in bpy.data.collections["COL_Export"].objects:
    ob.hide_render = ob.name != "SM_Monster_Schleim"

bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.32, 0.17, 0.75, 1)
bg.inputs["Strength"].default_value = 1.0
scene.render.resolution_x = 512
scene.render.resolution_y = 512
result = {"camera": scene.camera.name}
