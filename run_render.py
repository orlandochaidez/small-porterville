#!/usr/bin/env python3
"""Run render.js with the Google 3D Tiles key as a surrogate, never printing it."""
import os
import subprocess
import sys

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import dynamic_credential_entry

entry = dynamic_credential_entry("custom.google-3d-tiles", "access_token")
surrogate = str(entry["surrogate"]).strip()
env = dict(os.environ)
env["GOOGLE_3D_TILES_KEY"] = surrogate
result = subprocess.run(
    ["node", "render.js"] + sys.argv[1:],
    cwd=os.path.dirname(os.path.abspath(__file__)),
    env=env,
)
raise SystemExit(result.returncode)
