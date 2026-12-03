# SPDX-License-Identifier: Apache-2.0
"""Load a workflow as it would look after a collaboration-guidelines pin bump.

Renovate moves every collaboration-guidelines reference to a new release on its own.
Tests that check what a workflow does must not depend on which release that is, so
they run against the real file and against a copy with every reference moved.
"""

import re
from pathlib import Path

import yaml

REFERENCE = re.compile(r'(Living-Proof-Labs/collaboration-guidelines/\.github/[\w./-]+)@(\S+)')
BUMPED_TAG = 'v99.99.99'
BUMPED_SHA = 'f' * 40


def _bump(match):
    ref = match.group(2)
    return f'{match.group(1)}@{BUMPED_SHA if re.fullmatch(r"[0-9a-f]{40}", ref) else BUMPED_TAG}'


def load_workflow(path: Path, bumped: bool = False) -> dict:
    """Parse ``path``; with ``bumped`` every guidelines reference is moved to another release."""
    text = Path(path).read_text()
    return yaml.safe_load(REFERENCE.sub(_bump, text) if bumped else text)


RELEASE_REF = re.compile(r'v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)|[0-9a-f]{40}')


def without_release(step: dict) -> dict:
    """Return ``step`` with its guidelines ``uses`` reduced to the shared workflow or action.

    The reference must still be a release tag or a full commit, but which one is not checked.
    """
    action, _, ref = step['uses'].partition('@')
    assert RELEASE_REF.fullmatch(ref), step['uses']
    return {**step, 'uses': action}
