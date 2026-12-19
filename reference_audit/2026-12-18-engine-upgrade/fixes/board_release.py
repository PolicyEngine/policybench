"""Apply the installed audit's exact conventions for the strict #196 sweep.

The generic sweep copies this adapter and the sales-tax file to a temporary
directory. Resolve the builder from the checkout and require its audit pins
before importing it, then recheck each inherited support file.
"""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import policybench

ROOT = Path(policybench.__file__).resolve().parents[1]
AUDIT = ROOT / "reference_audit/2026-12-18-engine-upgrade"
sidecar = AUDIT / "reference-build/reference_outputs.csv.meta.json"
revision = json.loads(sidecar.read_text())["revisions"][-1]
builder = AUDIT / "scripts/build_references_upgrade.py"
for path, field in (
    (builder, "builder_sha256"),
    (AUDIT / "scripts/board_exclusions.py", "importer_sha256"),
):
    if hashlib.sha256(path.read_bytes()).hexdigest() != revision["provenance"][field]:
        raise ValueError(f"{path} differs from the reference build")

spec = importlib.util.spec_from_file_location("board_release_builder", builder)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
base = module.load_base()
if revision["fix_modules"] != module.fix_module_pins(base.meta, module.FIXES):
    raise ValueError("the strict sweep needs the reference build's fixes")
tables = Path(__file__).with_name(module.SALES_TAX_TABLES)
if module.sha256(tables) != module.sha256(module.SALES_TAX_SOURCE):
    raise ValueError("the strict sweep needs the pinned sales-tax tables")
reform = module.ported_reform(module.FIXES)
