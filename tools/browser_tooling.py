"""Validate and copy the pinned browser image without rebuilding or retagging it."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

LOCK = Path(__file__).with_name("browser-tooling.json")
REPOSITORY = "Living-Proof-Labs/livingproof-capability-report"
UPSTREAM = "mcr.microsoft.com/playwright/python"
MIRROR = "ghcr.io/living-proof-labs/livingproof-capability-report/browser-tooling"
ARCHITECTURES = {"amd64", "arm64"}
SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
EVIDENCE_URL = re.compile(
    rf"https://github\.com/{REPOSITORY}/pull/[1-9][0-9]*"
    r"#(?:pullrequestreview|issuecomment)-[1-9][0-9]*"
)
IMAGE_TYPES = {
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
}
INDEX_TYPES = {
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.index.v1+json",
}
LAYER_TYPES = {
    "application/vnd.docker.image.rootfs.diff.tar.gzip",
    "application/vnd.oci.image.layer.v1.tar+gzip",
    "application/vnd.oci.image.layer.v1.tar+zstd",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def lock(path=LOCK):
    data = json.loads(path.read_text(encoding="utf-8"))
    require(data["mode"] == "mirror", "Only a byte-for-byte mirror is supported")
    require(
        re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-noble", data["version"]),
        "Expected a versioned Playwright Noble tag",
    )
    require(
        type(data["chromium_revision"]) is int and data["chromium_revision"] > 0,
        "Expected a pinned Chromium revision",
    )
    require(set(data["linux"]) == ARCHITECTURES, "Expected native AMD64 and ARM64")
    digests = {data["index"], *data["linux"].values()}
    require(
        len(digests) == 3 and all(SHA256.fullmatch(d) for d in digests), "Expected exact digests"
    )
    return data


def require_redistribution_review(data):
    review = data.get("redistribution_review")
    require(
        isinstance(review, dict)
        and review.get("index") == data["index"]
        and isinstance(review.get("evidence"), str)
        and EVIDENCE_URL.fullmatch(review["evidence"]),
        "Exact index requires recorded notice and corresponding-source review before publication",
    )


def exact_manifest(raw, digest):
    require(
        f"sha256:{hashlib.sha256(raw).hexdigest()}" == digest, f"Manifest differs from {digest}"
    )
    data = json.loads(raw)
    require(data["schemaVersion"] == 2, "Unsupported registry manifest")
    return data


def inspect_index(inspect, repository, reference, data):
    index = exact_manifest(inspect(f"{repository}{reference}"), data["index"])
    require(index["mediaType"] in INDEX_TYPES, "Expected an image index")
    require(len(index["manifests"]) == len(ARCHITECTURES), "Unexpected platform descriptors")
    platforms = {}
    for descriptor in index["manifests"]:
        platform = descriptor["platform"]
        arch = platform["architecture"]
        require(arch in ARCHITECTURES and arch not in platforms, "Unexpected architecture")
        require(platform["os"] == "linux", "Expected Linux platform")
        digest = descriptor["digest"]
        require(digest == data["linux"][arch], f"Wrong locked {arch} image")
        require(descriptor["mediaType"] in IMAGE_TYPES, "Unexpected platform media type")
        raw = inspect(f"{repository}@{digest}")
        require(len(raw) == descriptor["size"], "Platform manifest size differs from the index")
        image = exact_manifest(raw, digest)
        require(image["mediaType"] == descriptor["mediaType"], "Child media type differs")
        children = [image["config"], *image["layers"]]
        require(
            image["layers"]
            and all(not d.get("urls") and SHA256.fullmatch(d["digest"]) for d in children)
            and all(layer["mediaType"] in LAYER_TYPES for layer in image["layers"]),
            "External or non-distributable layers are not supported",
        )
        platforms[arch] = {
            "image": digest,
            "config": children[0]["digest"],
            "layers": [descriptor["digest"] for descriptor in children[1:]],
        }
    return platforms


def publish(data, source_inspect, destination_inspect, copy):
    source = f"@{data['index']}"
    version = f":{data['version']}"
    destination = f"{MIRROR}{version}"
    expected = inspect_index(source_inspect, UPSTREAM, source, data)
    existing = destination_inspect(destination)
    if existing is None:
        copy(f"{UPSTREAM}{source}", destination)
    else:
        exact_manifest(existing, data["index"])
        print("Version tag already has the expected digest; no registry write.")
    actual = inspect_index(destination_inspect, MIRROR, version, data)
    require(actual == expected, "Destination child/config/layer descriptors changed")
    print(json.dumps({"reference": f"{MIRROR}{source}", "linux": actual}, indent=2))


def protected_main(env):
    return (
        env.get("GITHUB_REPOSITORY") == REPOSITORY
        and env.get("GITHUB_EVENT_NAME") == "push"
        and env.get("GITHUB_REF") == "refs/heads/main"
        and env.get("GITHUB_REF_PROTECTED") == "true"
    )


def main():
    data = lock()
    if sys.argv[1:] == ["describe"]:
        for name, value in {
            "source": f"{UPSTREAM}@{data['index']}",
            "chromium_revision": data["chromium_revision"],
        }.items():
            print(f"{name}={value}")
        return
    require(
        sys.argv[1:] == ["publish"] and protected_main(os.environ), "Protected Reporter main only"
    )
    require_redistribution_review(data)
    token = os.environ.pop("GH_TOKEN")
    runner_temp = Path(os.environ["RUNNER_TEMP"])
    with TemporaryDirectory(dir=runner_temp, prefix="browser-tooling-") as tmp:
        auth = str(Path(tmp) / "auth.json")
        subprocess.run(
            [
                "skopeo",
                "login",
                "--authfile",
                auth,
                "--username",
                os.environ["GITHUB_ACTOR"],
                "--password-stdin",
                "ghcr.io",
            ],
            input=f"{token}\n",
            text=True,
            check=True,
        )

        def inspect(reference, *, ghcr=False):
            options = ["--authfile", auth] if ghcr else []
            result = subprocess.run(
                ["skopeo", "inspect", "--raw", *options, f"docker://{reference}"],
                capture_output=True,
            )
            if result.returncode:
                # Only a confirmed missing destination tag permits a first write.
                if ghcr and b"manifest unknown" in result.stderr.lower():
                    return None
                raise SystemExit(result.stderr.decode(errors="replace"))
            return result.stdout

        def copy(source, destination):
            subprocess.run(
                [
                    "skopeo",
                    "copy",
                    "--all",
                    "--preserve-digests",
                    "--dest-authfile",
                    auth,
                    f"docker://{source}",
                    f"docker://{destination}",
                ],
                check=True,
            )

        publish(data, inspect, lambda ref: inspect(ref, ghcr=True), copy)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(str(error)) from error
