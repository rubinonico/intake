"""python serve.py [--allow-upload] [--port 8765]

Starts the optional local endpoint so the drop zone on the page actually runs.
Without --allow-upload it only serves the bundled 132-document corpus.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

try:
    from intake.server import main  # noqa: E402
except ImportError as exc:
    exe = ".venv\\Scripts\\python.exe" if sys.platform == "win32" else ".venv/bin/python"
    sys.exit(f"{exc.name} is not installed for this interpreter ({sys.executable}).\n"
             f"Run it with: {exe} serve.py")

if __name__ == "__main__":
    main()
