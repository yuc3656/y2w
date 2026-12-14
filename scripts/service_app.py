"""Windows service entry point. Run the selected frozen release in this process."""
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release"
VERSION = re.compile(r"\d{8}-\d{6}")


def selected_version(directory):
    # A deployment may test a candidate without changing the last healthy pointer.
    request = directory / "service-request.txt"
    try:
        with request.open(encoding="ascii") as candidate:
            fresh = 0 <= time.time() - os.fstat(candidate.fileno()).st_mtime < 180
            version = candidate.read().strip() if fresh else None
    except FileNotFoundError:
        version = None
    if version is None:
        version = (directory / "current.txt").read_text(encoding="ascii").strip()
    if not VERSION.fullmatch(version):
        raise ValueError("Invalid release pointer")
    return version


def main():
    state = Path(os.environ["Y2W_SERVICE_STATE"])
    version = selected_version(RELEASE)
    package = RELEASE / "packages" / version
    if not (package / "frontend/dist/index.html").is_file():
        raise RuntimeError("Incomplete frontend package")
    os.chdir(package / "backend")
    # -I disables the current directory as an implicit import location.
    sys.path.insert(0, str(ROOT / "scripts"))
    sys.path.insert(0, str(Path.cwd()))
    os.environ["Y2W_SERVER_PORT"] = "3000"
    from check_native import check
    import uvicorn

    deadline = time.monotonic() + 120
    while True:
        try:
            check("3306", "7700", os.environ["Y2W_MYSQL_DIRECTORY"])
            break
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(2)

    (state / "active.txt").write_text(f"{version} {os.getpid()}", encoding="ascii")
    uvicorn.run("app.main:app", host="0.0.0.0", port=3000)


if __name__ == "__main__":
    main()
