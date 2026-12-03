"""Identify the code version a graph or run belongs to.

Git projects: commit id + a digest of the relevant files whose content differs
from that commit. Other folders: a digest of the relevant file contents.

Git is only *read*: every command runs with ``--no-optional-locks`` so not even
the index stat cache is refreshed.
"""

from __future__ import annotations

import os
import subprocess

from .model import canonical_json, sha, sha_bytes


def _git(root, *args):
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    try:
        proc = subprocess.run(
            ["git", "--no-optional-locks", "-C", root] + list(args),
            capture_output=True, text=True, timeout=20, env=env,
            encoding="utf-8", errors="replace", **kwargs)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def file_digests(root, relpaths):
    out = {}
    for rel in sorted(set(relpaths)):
        path = os.path.join(root, rel.replace("/", os.sep))
        try:
            with open(path, "rb") as f:
                out[rel] = sha_bytes(f.read())
        except OSError:
            out[rel] = None
    return out


def content_digest(digests):
    return sha(canonical_json(sorted(digests.items())), 16)


def code_version(root, relpaths):
    """Describe the version of ``relpaths`` (the files a graph was built from)."""
    root = os.path.abspath(root)
    digests = file_digests(root, relpaths)
    version = {"kind": "content", "contentDigest": content_digest(digests),
               "files": len(digests)}
    top = _git(root, "rev-parse", "--show-toplevel")
    if top is None:
        return version
    commit = _git(root, "rev-parse", "HEAD")
    version["kind"] = "git"
    version["commit"] = commit.strip() if commit else None
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch and branch.strip() != "HEAD":
        version["branch"] = branch.strip()
    dirty = []
    if relpaths:
        status = _git(root, "status", "--porcelain=v1", "--untracked-files=all", "--",
                      *sorted(set(relpaths)))
        if status is None:
            version["dirty"] = None
            return version
        for line in status.splitlines():
            if len(line) > 3:
                path = line[3:].strip().strip('"')
                if " -> " in path:
                    path = path.split(" -> ", 1)[1]
                dirty.append(path)
    version["dirty"] = bool(dirty)
    if dirty:
        # paths from git are relative to the repository top, which may be above root
        version["dirtyFiles"] = sorted(dirty)[:50]
        version["dirtyDigest"] = sha(canonical_json(
            sorted((p, d) for p, d in digests.items())), 16)
    return version


def describe(version):
    """Short human-readable label for a code version."""
    if not version:
        return "unknown"
    if version.get("kind") == "git" and version.get("commit"):
        text = version["commit"][:8]
        if version.get("dirty"):
            text += "+local changes (%s)" % version.get("dirtyDigest", "")[:8]
        return text
    return "content " + (version.get("contentDigest") or "")[:8]
