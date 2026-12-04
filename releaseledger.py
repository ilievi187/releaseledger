#!/usr/bin/env python3
"""Record and verify build artifact checksums without uploading anything."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
from urllib.parse import urlsplit


SCHEMA = 1
STATUSES = ("passed", "failed", "not-run")
COMMIT = re.compile(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})\Z")
DIGEST = re.compile(r"[a-f0-9]{64}\Z")


def commit_id(value):
    if not isinstance(value, str) or not COMMIT.fullmatch(value):
        raise ValueError("commit must be a full 40- or 64-digit hexadecimal Git object ID")
    return value.lower()


def artifact_name(value):
    if (
        not isinstance(value, str)
        or not value
        or value in {".", ".."}
        or any(c in value for c in "/\\:")
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise ValueError("artifact must be a plain relative filename, not a path")
    return value


def release_url(value):
    if value is not None:
        if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
            raise ValueError("release URL must be an HTTPS URL without credentials")
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError("release URL must be an HTTPS URL without credentials")
    return value


def fingerprint(root, name):
    item = root / artifact_name(name)
    if not stat.S_ISREG(item.lstat().st_mode):
        raise ValueError(f"{name!r} is not a regular file (symlinks are not supported)")
    digest = hashlib.sha256()
    size = 0
    with item.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return {"name": name, "size": size, "sha256": digest.hexdigest()}


def load_manifest(path):
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    if not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != SCHEMA:
        raise ValueError(f"expected a ReleaseLedger schema {SCHEMA} manifest")
    commit_id(data.get("commit"))
    if data.get("tests") not in STATUSES:
        raise ValueError("invalid test result in manifest")
    release_url(data.get("release_url"))
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("manifest must contain at least one artifact")
    names = set()
    for entry in artifacts:
        if not isinstance(entry, dict):
            raise ValueError("invalid manifest artifact")
        name = artifact_name(entry.get("name"))
        if name in names:
            raise ValueError(f"duplicate artifact name {name!r}")
        names.add(name)
        if type(entry.get("size")) is not int or entry["size"] < 0:
            raise ValueError(f"invalid artifact size for {name!r}")
        sha = entry.get("sha256")
        if not isinstance(sha, str) or not DIGEST.fullmatch(sha):
            raise ValueError(f"invalid SHA-256 for {name!r}")
    return data


def record(args):
    names = [artifact_name(name) for name in args.artifact]
    if len(set(names)) != len(names):
        raise ValueError("duplicate artifact filename")
    commit = commit_id(args.commit)
    url = release_url(args.release_url)
    data = {
        "schema": SCHEMA,
        "commit": commit,
        "tests": args.tests,
        "artifacts": [fingerprint(args.directory, name) for name in sorted(names)],
    }
    if url is not None:
        data["release_url"] = url
    serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        sys.stdout.write(serialized)
    else:
        with args.output.open("x", encoding="utf-8", newline="\n") as destination:
            destination.write(serialized)
    return 0


def verify(args):
    data = load_manifest(args.manifest)
    if args.commit is not None and commit_id(args.commit) != commit_id(data["commit"]):
        print("Commit does not match the manifest.", file=sys.stderr)
        return 1
    failed = False
    for entry in data["artifacts"]:
        name = entry["name"]
        try:
            actual = fingerprint(args.directory, name)
        except (OSError, ValueError) as exc:
            print(f"{name!r}: could not verify: {exc}", file=sys.stderr)
            failed = True
            continue
        if actual["size"] != entry["size"] or actual["sha256"] != entry["sha256"]:
            print(f"{name!r}: checksum or size mismatch", file=sys.stderr)
            failed = True
        else:
            print(f"{name!r}: OK")
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("record", help="hash artifacts and write a manifest")
    capture.add_argument("artifact", nargs="+", help="artifact filenames, relative to --directory")
    capture.add_argument("--directory", type=Path, default=Path("."))
    capture.add_argument("--commit", required=True, help="full Git object ID")
    capture.add_argument("--tests", choices=STATUSES, required=True)
    capture.add_argument("--release-url", help="optional HTTPS release URL (recorded, never fetched)")
    capture.add_argument("--output", type=Path, help="create a new manifest file instead of writing to stdout")
    capture.set_defaults(run=record)
    check = commands.add_parser("verify", help="check files against a manifest")
    check.add_argument("manifest", type=Path)
    check.add_argument("--directory", type=Path, default=Path("."))
    check.add_argument("--commit", help="optionally compare against an independently known full Git object ID")
    check.set_defaults(run=verify)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError) as exc:
        print(f"releaseledger: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
