#!/usr/bin/env bash
# Builds StampMaker.zip for sharing. From WSL:  bash make-release.sh
# It holds the program and README only: no stamp list, cache or make_* scripts.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

python3 - <<'PY'
import glob
import zipfile

files = sorted(f for f in glob.glob("*.py") + glob.glob("*.pyw") if not f.startswith("make_"))
files.append("README.md")
with zipfile.ZipFile("StampMaker.zip", "w", zipfile.ZIP_DEFLATED) as out:
    for name in files:
        out.write(name, "StampMaker/" + name)
        print("  " + name)
print(f"StampMaker.zip: {len(files)} files")
PY
