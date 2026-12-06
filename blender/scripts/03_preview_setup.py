import bpy
import math

bpy.ops.wm.save_mainfile()
scene = bpy.context.scene
lights = bpy.data.collections["COL_Lights"]


def light(name, kind, energy, loc, rot, color=(1, 1, 1)):
    ob = bpy.data.objects.get(name)
    if ob is None:
        data = bpy.data.lights.new(name, kind)
        ob = bpy.data.objects.new(name, data)
        lights.objects.link(ob)
    ob.data.energy = energy
    ob.data.color = color
    ob.location = loc
    ob.rotation_euler = [math.radians(a) for a in rot]
    return ob


light("LGT_Key_Main", "SUN", 3.5, (3, -6, 8), (50, 0, 20))
light("LGT_Fill_Soft", "SUN", 1.2, (-6, -4, 4), (65, 0, -50), (0.8, 0.85, 1.0))
light("LGT_Rim_Back", "SUN", 2.0, (0, 6, 5), (-60, 0, 180), (1.0, 0.9, 0.8))

cam = bpy.data.objects.get("CAM_Preview")
if cam is None:
    cam = bpy.data.objects.new("CAM_Preview", bpy.data.cameras.new("CAM_Preview"))
    lights.objects.link(cam)
cam.location = (0, -15, 3.2)
cam.rotation_euler = (math.radians(83), 0, 0)
cam.data.lens = 35
scene.camera = cam

world = scene.world or bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.08, 0.07, 0.14, 1)
bg.inputs["Strength"].default_value = 1.0

engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
for e in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    if e in engines:
        try:
            scene.render.engine = e
            break
        except TypeError:
            pass
scene.render.resolution_x = 1280
scene.render.resolution_y = 560
scene.render.resolution_percentage = 100
bpy.ops.wm.save_mainfile()
result = {"engine": scene.render.engine, "engines": engines}
