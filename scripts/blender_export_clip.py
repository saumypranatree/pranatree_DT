"""Runs INSIDE Blender (background): import a Quaternius character FBX, make one action active, export USD with its skeleton
and that SkelAnimation. Used by scripts/convert_character.py.   blender --background --python <this> -- <fbx> <out.usda> <Action>"""
import sys

import bpy

src, dst, action = sys.argv[sys.argv.index("--") + 1:][:3]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=src, use_anim=True)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = next(a for a in bpy.data.actions if a.name.endswith("|" + action))
arm.animation_data.action = act
bpy.context.scene.frame_start, bpy.context.scene.frame_end = int(act.frame_range[0]), int(act.frame_range[1])
bpy.ops.wm.usd_export(filepath=dst, export_animation=True, export_materials=True, export_armatures=True,
                      selected_objects_only=False)
print("EXPORTED", dst, act.name, bpy.context.scene.frame_start, bpy.context.scene.frame_end)
