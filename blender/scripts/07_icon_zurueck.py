import bpy

scene = bpy.context.scene
scene.camera = bpy.data.objects["CAM_Preview"]
for ob in bpy.data.collections["COL_Export"].objects:
    ob.hide_render = False
bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.08, 0.07, 0.14, 1)
scene.render.resolution_x = 1280
scene.render.resolution_y = 560
bpy.ops.wm.save_mainfile()
result = {"camera": scene.camera.name}
