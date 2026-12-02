"""Fetch exact reviewed common-library release artifacts for packaging only."""

import hashlib
import tomllib
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
LOCK = tomllib.loads((ROOT / "uv.lock").read_text())
COMMON, = [package for package in LOCK["package"] if package["name"] == "livingproof-common"]
WHEEL, = COMMON["wheels"]
WHEEL_NAME = WHEEL["url"].rsplit("/", 1)[1]
DEB_BASE = ("https://github.com/Living-Proof-Labs/livingproof-common/releases/download/"
            f"v{COMMON['version']}/")
FILES = {
    WHEEL_NAME: WHEEL["hash"].removeprefix("sha256:"),
    f"python3-livingproof-common_{COMMON['version']}_all.deb":
        "a7ca0210c4e209de4d93dcb2ed9448e6e0a289611e944a3bb13c7b97207f4ba8",
}


def fetch(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for filename, expected in FILES.items():
        target = destination / filename
        content = (
            target.read_bytes() if target.exists() else urlopen(WHEEL["url"] if filename == WHEEL_NAME else DEB_BASE + filename,
                                                  timeout=60).read()
        )
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("Common library release checksum mismatch: " + filename)
        target.write_bytes(content)


if __name__ == "__main__":
    fetch(Path(__file__).resolve().parents[1] / "dist")
