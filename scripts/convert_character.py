"""Convert one Quaternius 'Ultimate Modular Males' character FBX into the USD files the twin uses (needs Blender).

    ./scripts/kit_python.sh scripts/convert_character.py <path to Individual Characters/FBX/Casual.fbx> [Name]

Writes lowpoly/characters/<Name>.usdc        character + skeleton + the 'Walk' SkelAnimation (in place, bound to the skeleton)
       lowpoly/characters/<Name>_Idle.usdc   same export with 'Idle_Neutral' (the twin only reads its SkelAnimation)
Blender 5.x USD export gives a Z-up, metre, SkelRoot / Skeleton / SkelAnimation stage. Licence of the pack: CC0.
"""
import os
import subprocess
import sys
import tempfile

from pxr import Usd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "lowpoly", "characters")
BLENDER = os.environ.get("BLENDER", "blender")
CLIPS = (("Walk", ""), ("Idle_Neutral", "_Idle"))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    fbx = os.path.abspath(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(os.path.basename(fbx))[0]
    os.makedirs(OUT, exist_ok=True)
    for action, suffix in CLIPS:
        with tempfile.TemporaryDirectory() as tmp:
            usda = os.path.join(tmp, "clip.usda")
            subprocess.run([BLENDER, "--background", "--python", os.path.join(REPO, "scripts", "blender_export_clip.py"),
                            "--", fbx, usda, action], check=True, stdout=subprocess.DEVNULL)
            dst = os.path.join(OUT, f"{name}{suffix}.usdc")
            Usd.Stage.Open(usda).Export(dst)
            print(f"{action:13s} -> {dst} ({os.path.getsize(dst) / 1024:.0f} KB)")


main()
