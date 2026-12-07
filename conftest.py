"""Make ``import loan_assistant`` work when pytest is started from the repository root without installing the package."""
import sys
from pathlib import Path

ROOT = str(Path(__file__).resolve().parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
