import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
_ACCOUNT_DIR = str(Path(__file__).resolve().parents[1] / "account")
if _ACCOUNT_DIR not in sys.path:
    sys.path.insert(0, _ACCOUNT_DIR)
