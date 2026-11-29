"""Generic observation-digest binding shared by publication and trusted viewers."""


def observation_result(results, digest):
    """Return the single result citing this digest; never choose among ambiguous results."""
    matches = [
        result
        for result in results
        if isinstance(result, dict)
        and any(
            isinstance(evidence, dict) and evidence.get("sha256") == digest
            for evidence in result.get("evidence", [])
        )
    ]
    if len(matches) != 1:
        raise ValueError("Observation must bind exactly one result")
    return matches[0]
