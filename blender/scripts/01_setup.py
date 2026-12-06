import bpy

info = {"filepath_before": bpy.data.filepath, "objects_before": [o.name for o in bpy.data.objects]}

# Nur die leere Standardszene aufräumen (Würfel, Licht, Kamera der Startdatei)
if bpy.data.filepath == "":
    for name in ("Cube", "Light", "Camera"):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            bpy.data.objects.remove(ob, do_unlink=True)

scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

root = bpy.data.collections.get("COL_PumpSmash")
if root is None:
    root = bpy.data.collections.new("COL_PumpSmash")
    scene.collection.children.link(root)
for sub in ("COL_Export", "COL_Lights"):
    if bpy.data.collections.get(sub) is None:
        root.children.link(bpy.data.collections.new(sub))

bpy.ops.wm.save_as_mainfile(filepath="C:\\Users\\bindl\\OneDrive\\Dokumente\\Anatomie app\\Liegestuetz-Spiel\\blender\\monster.blend")

info["filepath_after"] = bpy.data.filepath
info["collections"] = [c.name for c in bpy.data.collections]
result = info
