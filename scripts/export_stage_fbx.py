"""Export the supermarket USD stage as ONE FBX for Unity. Runs INSIDE Blender (background); the USD is only read.

    blender --background --python scripts/export_stage_fbx.py -- <stage.usd> <out_dir> [name]

Writes  <out_dir>/<name>.fbx  and  <out_dir>/Textures/  (the textures the materials use, referenced by relative path).

What it does
  * imports the meshes + materials (UsdPreviewSurface -> Principled BSDF), no lights / cameras;
  * copies the textures the materials use into <out_dir>/Textures and points the materials at the copies;
  * unit conversion: the stage is in centimetres (metersPerUnit 0.01) -> metres: the 0.01 scale of the importer's "Root" is baked into
    the meshes and the grouping empties are removed, so the FBX has flat, metre-sized objects (UnitScaleFactor 100 matches the values);
  * renames the materials (the stage names every one "UnrealMaterial") after their object: <object>_<slot>;
  * exports with Unity's axes (Y up, -Z forward), baked into the vertices (no 90 degree rotation on import), scale 1.

What an FBX cannot carry (re-assign in Unity): normal / roughness / metallic / emissive maps (FBX keeps base colour +
transparency), the light rigs, the camera, USD instancing (there is none in this stage), the SkelAnimation of figures.
"""
import os
import sys
import time

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
src, out_dir = argv[0], argv[1]
name = argv[2] if len(argv) > 2 else os.path.splitext(os.path.basename(src))[0]
tex_dir = os.path.join(out_dir, "Textures")
os.makedirs(tex_dir, exist_ok=True)
fbx = os.path.join(out_dir, name + ".fbx")

t0 = time.time()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.usd_import(
    filepath=src,
    import_cameras=False, import_lights=False, import_curves=False, import_volumes=False,
    import_meshes=True, import_materials=True, import_usd_preview=True, read_mesh_uvs=True,
    import_textures_mode="IMPORT_COPY", import_textures_dir=tex_dir,   # (only matters for packed textures)
    apply_unit_conversion_scale=True, scale=1.0, import_visible_only=False,
)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
print(f"IMPORTED {len(meshes)} meshes, {len(bpy.data.materials)} materials, {len(bpy.data.images)} images in {time.time() - t0:.0f}s")

# The USD importer puts every object under an empty "Root" scaled 0.01 (the stage is in cm) and keeps the mesh data in cm. Bake that
# scale into the meshes and drop the empties, so the FBX holds plain metre-sized objects with no scaled parent (what Unity wants:
# UnitScaleFactor 100 = "1 unit = 1 m" then agrees with the stored values). Positions are kept; the grouping empties are dropped.
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.make_single_user(object=False, obdata=True)          # transform_apply needs single-user mesh data
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
for o in [o for o in bpy.data.objects if o.type == "EMPTY"]:
    bpy.data.objects.remove(o)
print(f"FLATTENED {len(meshes)} meshes (scale baked, parents removed)")

# Blender keeps the textures where the USD found them (Assets/...). Copy every image the materials use into <out_dir>/Textures and
# point the materials there, so the FBX + Textures folder can be dropped into a Unity project on their own.
import shutil

copied, missing, total_mb = 0, 0, 0.0
for img in bpy.data.images:
    if not img.filepath or img.packed_file is not None:
        continue
    srcp = bpy.path.abspath(img.filepath)
    if not os.path.isfile(srcp):
        missing += 1
        continue
    dstp = os.path.join(tex_dir, os.path.basename(srcp))
    if not os.path.exists(dstp):
        shutil.copy2(srcp, dstp)
        copied += 1
        total_mb += os.path.getsize(dstp) / 1e6
    img.filepath = dstp
print(f"TEXTURES copied {copied} ({total_mb:.0f} MB), missing {missing}")

renamed = 0
for o in meshes:                                   # "UnrealMaterial", "UnrealMaterial.001", ... -> "<object>_<slot>"
    for i, slot in enumerate(o.material_slots):
        m = slot.material
        if m is not None and m.users == 1 and m.name.startswith("UnrealMaterial"):
            m.name = f"{o.name}_{i}"
            renamed += 1
print(f"RENAMED {renamed} materials")

t1 = time.time()
bpy.ops.export_scene.fbx(
    filepath=fbx, object_types={"MESH"}, use_selection=False,
    axis_forward="-Z", axis_up="Y", global_scale=1.0, apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL",
    bake_space_transform=True, use_space_transform=True, mesh_smooth_type="FACE",
    path_mode="RELATIVE", embed_textures=False, add_leaf_bones=False, bake_anim=False,
)
print(f"EXPORTED {fbx} ({os.path.getsize(fbx) / 1e6:.1f} MB) in {time.time() - t1:.0f}s; total {time.time() - t0:.0f}s")
