import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# reuse the helpers of the python/ tests (committed model, replay window bank)
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "python" / "data"), str(ROOT / "python" / "tests")]
