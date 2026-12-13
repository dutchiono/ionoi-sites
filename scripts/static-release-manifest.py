#!/usr/bin/env python3
"""Produce or check an exact, deterministic receipt for reviewed public Miono bytes.

No operation deploys, signs, downloads source, or trusts a receipt as approval.
"""
import argparse
import hashlib
import hmac
import json
import re
import runpy
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[1]
ROUTES = runpy.run_path(str(Path(__file__).with_name("smoke-static-release.py")))["ROUTES"]
MAX_RECEIPT = 512 * 1024


def git(*args):
    return subprocess.check_output(["git", "-C", REPO, *args], timeout=20)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_path(value):
    p = PurePosixPath(value)
    require(not p.is_absolute() and value == p.as_posix() and
            all(part not in {"", ".", ".."} and not part.startswith(".") for part in p.parts) and
            not any(ord(c) < 32 or c in "\\\x7f" for c in value), "Unsafe tracked path")
    return p


def exact_manifest(revision, staged):
    require(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision), "Use the full reviewed commit SHA")
    require(git("rev-parse", "--verify", revision+"^{commit}").decode().strip() == revision,
            "Reviewed commit mismatch")
    tree = git("rev-parse", "--verify", revision+":site").decode().strip()
    algorithm = git("rev-parse", "--show-object-format").decode().strip()
    require(algorithm in {"sha1", "sha256"}, "Unsupported Git hash format")
    root = staged.absolute()
    require(root.is_dir() and root.resolve(strict=True) == root,
            "Staging must be a real directory, without a symlink")
    tracked, directories = {}, set()
    for item in git("ls-tree", "-r", "-z", tree).split(b"\0"):
        if not item:
            continue
        header, encoded = item.split(b"\t", 1)
        mode, kind, blob = header.decode("ascii").split()
        name = encoded.decode("utf-8")
        path = canonical_path(name)
        require(kind == "blob" and mode in {"100644", "100755"}, "Unsupported Git entry: "+name)
        require(name not in tracked, "Duplicate tracked file: " + name)
        tracked[name] = blob
        directories.update(parent.as_posix() for parent in path.parents if parent.parts)

    actual, actual_dirs = {}, set()
    for p in root.rglob("*"):
        relative = p.relative_to(root).as_posix()
        canonical_path(relative)
        meta = p.lstat()
        if stat.S_ISDIR(meta.st_mode):
            actual_dirs.add(relative)
        else:
            require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1,
                    "Nonregular or linked stage file: " + relative)
            actual[relative] = p
    extra, missing = sorted(actual.keys()-tracked.keys()), sorted(tracked.keys()-actual.keys())
    require(not extra, "Unexpected staged file: " + (extra[0] if extra else ""))
    require(not missing, "Missing staged file: " + (missing[0] if missing else ""))
    require(actual_dirs == directories, "Staged directory set differs from reviewed site")

    files, by_name = [], {}
    for name, blob in sorted(tracked.items()):
        p = actual[name]
        content = p.read_bytes()
        hashed = hashlib.new(algorithm)
        hashed.update(f"blob {len(content)}\0".encode("ascii"))
        hashed.update(content)
        require(hashed.hexdigest() == blob, "Staged bytes differ from reviewed Git blob: "+name)
        row = {"path": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
        files.append(row)
        by_name[name] = row

    routes = []
    for route, (name, mime) in sorted(ROUTES.items()):
        require(name in by_name and by_name[name]["bytes"] > 0, "Missing or empty checked route: " + route)
        row = by_name[name]
        routes.append({"route": route, "path": name, "mime": mime, "sha256": row["sha256"]})
    return (json.dumps({"version": 1, "commit": revision, "siteTree": tree,
                        "files": files, "checkedRoutes": routes},
                       sort_keys=True, separators=(",", ":"), ensure_ascii=True)+"\n").encode("ascii")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("create", "verify"))
    p.add_argument("--commit", required=True)
    p.add_argument("--stage", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--sha256")
    args = p.parse_args()
    require(not args.manifest.absolute().resolve().is_relative_to(args.stage.absolute().resolve()),
            "Keep the manifest outside the public tree")
    expected = exact_manifest(args.commit, args.stage)
    expected_hash = hashlib.sha256(expected).hexdigest()
    require(len(expected) <= MAX_RECEIPT, "Manifest exceeds the receiver limit")
    if args.action == "create":
        require(args.sha256 is None, "--sha256 is only accepted for verify")
        with args.manifest.open("xb") as out:
            out.write(expected)
        print(expected_hash)
    else:
        require(args.sha256 and re.fullmatch(r"[0-9a-f]{64}", args.sha256),
                "Supply the independently recorded manifest SHA-256")
        with args.manifest.open("rb") as source:
            actual = source.read(MAX_RECEIPT+1)
        require(len(actual) <= MAX_RECEIPT, "Manifest exceeds the receiver limit")
        require(hmac.compare_digest(args.sha256, hashlib.sha256(actual).hexdigest()),
                "Manifest SHA-256 does not match approval pin")
        require(hmac.compare_digest(actual, expected), "Manifest does not match reviewed site")
        print(f"Verified whole site against {args.commit}; manifest SHA-256 {expected_hash}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
