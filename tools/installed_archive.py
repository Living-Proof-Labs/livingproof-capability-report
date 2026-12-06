"""Prove the Reporter an environment imports is the installed release archive.

Run with ``python -I`` from the environment under test. The copy must sit inside that
environment and name the expected release, so neither a copy bundled in the shared image
nor the checkout's source tree can satisfy the check.
"""

import sys
from pathlib import Path


def require_inside(module_file, prefix):
    """Return the module path, or refuse one that is not inside the environment prefix."""
    module = Path(module_file).resolve()
    environment = Path(prefix).resolve()
    if not module.is_relative_to(environment):
        raise SystemExit(f"{module} is not inside the environment {environment}")
    return module


def check(version):
    import importlib.metadata as metadata

    import livingproof_capability_report

    distribution = metadata.distribution("livingproof-capability-report")
    if distribution.version != version:
        raise SystemExit(f"installed {distribution.version}, expected {version}")
    (entry,) = [
        e
        for e in distribution.entry_points
        if e.group == "livingproof.capability.commands" and e.name == "report"
    ]
    assert callable(entry.load())
    module = require_inside(livingproof_capability_report.__file__, sys.prefix)
    print(f"installed livingproof-capability-report {distribution.version} from {module}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "check":
        raise SystemExit("usage: installed_archive.py check VERSION")
    check(sys.argv[2])
