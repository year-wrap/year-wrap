"""Fail unless every built wheel carries the bundled font, script and licenses.

python tests/check_wheel.py dist
"""

import sys
import zipfile
from pathlib import Path

REQUIRED = (
    "year_wrap/fonts/Inter.ttf",
    "year_wrap/fonts/OFL.txt",
    "year_wrap/github/github-data.sh",
    "year_wrap/icons-LICENSE.txt",
)


def main() -> int:
    """Check the wheels in the directory named on the command line."""
    wheels = sorted(Path(sys.argv[1]).glob("*.whl"))
    if not wheels:
        print("no wheel found")
        return 1
    failed = False
    for wheel in wheels:
        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
        for name in REQUIRED:
            if name not in names:
                print(f"missing from {wheel.name}: {name}")
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
