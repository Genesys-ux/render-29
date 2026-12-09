import os
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import importlib

for mod_name in ("01_geometry", "02_materials_3dassets", "03_rig_kinematics", "04_camera_lighting"):
    mod = importlib.import_module(mod_name)
    mod.run()

print("ALL_4_PHASES_BUILT_SUCCESSFULLY")
