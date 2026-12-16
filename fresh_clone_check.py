"""G2: a fresh clone installs and runs in two commands, in a throwaway directory, on this OS.

  python fresh_clone_check.py [--keep]

Clones HEAD (not the working tree) into a temp dir, builds a venv, installs `requirements.txt`,
runs `run_demo.py`, and asserts the demo prints PASS with the expected counts. Exits 0 only if the
whole path works from committed files alone.

One OS is all this can prove. The repository is checked on Windows here; the other OS is
`.github/workflows/verify.yml`, which runs the same work on `ubuntu-latest`.
"""
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WANT = ("8 documents · 7 filed · 1 needs a human", "PASS")


def run(cmd, cwd, timeout=1800):
    t0 = time.time()
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return r, time.time() - t0


def main():
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                           capture_output=True, text=True).stdout.strip()
    if dirty:
        print("note: the working tree has uncommitted changes, so this tests HEAD, not them")

    tmp = Path(tempfile.mkdtemp(prefix="intake-clone-"))
    dest = tmp / "intake"
    kept = "--keep" in sys.argv
    try:
        r, dt = run(["git", "clone", "--quiet", str(ROOT), str(dest)], cwd=tmp)
        if r.returncode:
            print("FAIL clone:", r.stderr.strip()[:300])
            return 1
        print(f"clone                 ok  {dt:5.1f}s  {len(list(dest.rglob('*')))} paths")

        venv = dest / ".venv"
        r, dt = run([sys.executable, "-m", "venv", str(venv)], cwd=dest)
        if r.returncode:
            print("FAIL venv:", r.stderr.strip()[:300])
            return 1
        py = venv / ("Scripts" if sys.platform == "win32" else "bin") / "python"
        print(f"venv                  ok  {dt:5.1f}s  {py.name}")

        r, dt = run([str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                     "-r", "requirements.txt"], cwd=dest)
        if r.returncode:
            print("FAIL install:", (r.stderr or r.stdout).strip()[-500:])
            return 1
        print(f"pip install           ok  {dt:5.1f}s")

        r, dt = run([str(py), "run_demo.py"], cwd=dest)
        if r.returncode:
            print("FAIL run_demo:", (r.stderr or r.stdout).strip()[-500:])
            return 1
        missing = [w for w in WANT if w not in r.stdout]
        if missing:
            print("FAIL run_demo output is missing:", missing)
            print(r.stdout)
            return 1
        print(f"python run_demo.py    ok  {dt:5.1f}s")
        for line in r.stdout.strip().splitlines():
            print(f"    {line}")

        if "--verify" in sys.argv:
            # the real gate: everything CI will run, in the clone, with no cache and no artefacts
            # that were not committed
            r, dt = run([str(py), "verify.py"], cwd=dest, timeout=900)
            if r.returncode:
                print("FAIL verify.py in the clone:")
                print((r.stdout or "") + (r.stderr or ""))
                return 1
            tail = [l for l in r.stdout.splitlines() if "FAIL" in l or "PASS every" in l]
            print(f"python verify.py      ok  {dt:5.1f}s")
            for line in tail:
                print(f"    {line}")

        print("\nPASS a fresh clone installs and runs from committed files alone")
        return 0
    finally:
        if kept:
            print(f"kept: {dest}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
