"""Hand work to a second model on a clean copy, and take its changes back.

    python tools/second_model.py make <folder>            a clean copy, checked and committed
    python tools/second_model.py take <folder> <prefix>…  bring back what was changed there (--dry to look first)

`make` copies what Git would publish (tracked files and new ones that are not ignored), so
nothing of a private project goes along, looks through every file for the names listed in
docs/local/private-names.txt (one regular expression a line; the file is not in Git) and
stops if one is found, then commits the copy so that the engineer's changes can be told from
what it was given. The other model is then run in that folder, for example:

    codex exec -m <model> --sandbox workspace-write --skip-git-repo-check \
        --cd <folder> -o <report.md> "$(cat <brief.md>)"

`take` brings a changed or new file of the copy into this tree only when the file here is
still what the copy started from, so that nothing changed here since is written over. It
keeps the line endings this tree has. A file deleted in the copy is not deleted here.

Stdlib only. The work of this repository is often uncommitted (AGENTS.md, rule 6), so a
Git worktree, which starts from the last commit, is not a way to do this.
"""
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = os.path.join(ROOT, "docs", "local", "private-names.txt")
BASE = "refs/flowreview/handed"


def git(where, *args):
    done = subprocess.run(["git", "--no-optional-locks", "--no-replace-objects", "-c", "core.autocrlf=false",
                           "-c", "core.quotepath=false", *args], cwd=where, capture_output=True)
    if done.returncode:
        raise SystemExit("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace")))
    return done.stdout


def patterns():
    try:
        text = Path(NAMES).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    lines = [s.strip() for s in text.splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if not lines:
        raise SystemExit("private-names.txt is empty")
    return re.compile("|".join("(?:%s)" % line for line in lines), re.I)


def scan(pattern, name, data):
    if not pattern:
        return
    # Scan even mixed binary/text files. A Windows text file can be UTF-16
    # without a byte order mark. Keep Unicode case folding for paths too.
    encodings = ["utf-8"]
    if b"\0" in data:
        encodings.extend(("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"))
    if pattern.search(name) or any(pattern.search(data.decode(enc, "replace")) for enc in encodings):
        raise ValueError("a path or file contains a private name")


def fields(data):
    if not data:
        return []
    if not data.endswith(b"\0"):
        raise SystemExit("incomplete Git listing")
    return data[:-1].decode("utf-8").split("\0")


def status_records(data):
    records = iter(fields(data))
    for line in records:
        if len(line) < 4 or line[2] != " ":
            raise SystemExit("invalid Git status")
        code = line[:2]
        source = None
        if set(code) & {"R", "C"}:
            source = next(records, None)
            if not source:
                raise SystemExit("incomplete Git rename or copy")
        yield code, line[3:], source


def parts(name):
    path = name.replace(os.sep, "/").split("/")
    if any(not p or p in (".", "..") or p.lower() == ".git" or ":" in p or "\\" in p
           or p.endswith((" ", ".")) or Path(p).is_reserved() for p in path):
        raise ValueError("unsafe path")
    return tuple(path)


def checked(root, name):
    # Reject links (including junctions), non-directories along the way,
    # and files shared with another path. Check missing destinations too.
    root = Path(root).absolute()
    if root.resolve() != root:
        raise ValueError("linked root or parent")
    target = root.joinpath(*parts(name))
    current = root
    for part in ("", *target.relative_to(root).parts):
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("linked path")
        if current == target:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("not a private regular file")
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError("parent is not a folder")
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("path outside the tree")
    return target


def make(folder, extra=()):
    pattern = patterns()
    if os.path.lexists(folder) and (not os.path.isdir(folder) or os.listdir(folder)):
        raise SystemExit("the destination is not an empty folder")
    listed = fields(git(ROOT, "ls-files", "-co", "--exclude-standard", "-z"))
    sources = [(ROOT, n, n) for n in listed]
    for path in extra:
        parent, name = os.path.split(os.path.abspath(path))
        sources.append((parent, name, "handed/" + name))
    pending = {}
    try:
        for base, name, dest in sources:
            target = checked(folder, dest)
            if target in pending:
                raise ValueError("two files have the same destination: " + dest)
            source = checked(base, name)
            if base == ROOT and name == dest and not source.exists():
                continue  # deleted in the working tree
            data = source.read_bytes()
            scan(pattern, dest, data)
            pending[target] = data
        for target in pending:
            if any(p in pending for p in target.parents):
                raise ValueError("a file would also be a folder")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    Path(folder).mkdir(parents=True, exist_ok=True)
    for path, data in pending.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
    git(folder, "init", "-q", "-b", "work")
    git(folder, "config", "core.autocrlf", "false")
    git(folder, "add", "-A", "--", ".")
    if {Path(folder, n) for n in fields(git(folder, "ls-files", "-z"))} != set(pending):
        raise SystemExit("Git did not stage exactly the files handed over")
    git(folder, "-c", "user.name=handed", "-c", "user.email=handed@example.invalid",
        "commit", "-q", "-m", "as handed over")
    git(folder, "update-ref", BASE, "HEAD")
    print("%d files copied to %s, committed as the start%s" %
          (len(pending), folder, "" if pattern else " (no private-name list)"))


TEXT = {".py", ".js", ".css", ".html", ".md", ".txt", ".json", ".jsonl", ".csv", ".svg",
        ".yml", ".yaml", ".sh", ".ps1", ".rst", ".toml", ".xml", ".ini"}


def text_file(data):
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not re.search(rb"[\x00-\x08\x0b\x0e-\x1f]", data)


def declared_binary(name):
    # The receiver decides how a tracked file is treated.
    values = fields(git(ROOT, "check-attr", "-z", "text", "binary", "--", name))
    if len(values) != 6 or values[1::3] != ["text", "binary"]:
        raise SystemExit("invalid Git attributes")
    return values[2] == "unset" or values[5] == "set"


def changes(folder):
    if git(folder, "rev-parse", "--show-prefix").strip():
        raise SystemExit("name the root of the copy")
    base = git(folder, "rev-parse", "--verify", BASE + "^{commit}").decode().strip()
    original = set(fields(git(folder, "ls-tree", "-rz", "--name-only", base)))
    # Include committed edits as well as the index, unstaged and new files.
    changed = set(fields(git(folder, "diff", "--no-renames", "--name-only", "-z", base, "--")))
    status = git(folder, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    for code, name, source in status_records(status):
        changed.add(name)
        if "R" in code and not os.path.lexists(os.path.join(folder, source)):
            changed.discard(source)  # the destination is new, the source stays here
    return base, original, sorted(changed)


def take(folder, prefixes, dry):
    pattern = patterns()
    base, original, names = changes(folder)
    allowed = [parts(p.rstrip("/\\")) for p in prefixes]
    pending = {}
    errors = []
    for name in names:
        try:
            if pattern and pattern.search(name):
                errors.append(("(private path)", "a path contains a private name"))
                continue
            path = parts(name)
            if not any(path[:len(p)] == p for p in allowed):
                raise ValueError("outside the named paths")
            here = checked(ROOT, name)
            there = checked(folder, name)
            if here in pending:
                raise ValueError("duplicate destination")
            if not there.exists():
                raise ValueError("deleted in copy, left here")
            new = there.read_bytes()
            scan(pattern, name, new)
            old = None
            if name in original:
                old = here.read_bytes()
                start = git(folder, "show", base + ":" + name)
                text = ((here.suffix.lower() in TEXT or not here.suffix)
                        and text_file(start) and text_file(old) and not declared_binary(name))
                if old != start and (not text or old.replace(b"\r\n", b"\n") != start.replace(b"\r\n", b"\n")):
                    raise ValueError("changed here since the handoff")
                if text and text_file(new):
                    new = new.replace(b"\r\n", b"\n")
                    if b"\r\n" in old:
                        new = new.replace(b"\n", b"\r\n")
            elif here.exists():
                raise ValueError("new in the copy but already here")
            scan(pattern, name, new)
            pending[here] = (name, old, new)
        except (OSError, ValueError) as exc:
            errors.append((name, str(exc)))
    if errors:
        for name, reason in errors:
            print("SKIPPED %s: %s" % (name, reason))
        print("Nothing written.")
        return 1

    # Stage every output beside its destination before replacing any file.
    def unchanged(here):
        name, old, _ = pending[here]
        checked(ROOT, name)
        if (here.read_bytes() if here.exists() else None) != old:
            raise SystemExit("destination changed during transfer: " + name)

    staged = {}
    try:
        for here, (name, old, data) in pending.items():
            print("%s %s" % ("new" if old is None else "changed", name))
            if not dry:
                here.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=here.parent, delete=False) as f:
                    staged[here] = Path(f.name)
                    f.write(data)
                if old is not None:
                    os.chmod(f.name, stat.S_IMODE(here.stat().st_mode))
        for here in staged:
            unchanged(here)
        for here, tmp in staged.items():
            unchanged(here)
            os.replace(tmp, here)
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)
    print("%d files%s" % (len(pending), " (dry run)" if dry else " taken"))
    return 0


def main(argv):
    words = [a for a in argv if not a.startswith("--")]
    if len(words) >= 2 and words[0] == "make":
        return make(os.path.abspath(words[1]), words[2:])
    if len(words) >= 3 and words[0] == "take":
        return take(os.path.abspath(words[1]), tuple(words[2:]), "--dry" in argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
