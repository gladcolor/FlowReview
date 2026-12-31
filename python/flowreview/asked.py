"""What a person asked their assistant last, and how the project stood at that moment.

The hook of an assistant is told when a message is sent (``UserPromptSubmit`` of Claude Code and
of Codex, whose ``prompt`` is what was typed) and again when the assistant stops. Kept in between,
the two make the check speak of this turn: work that was there before the message is not told
again, a commit made during the turn is not missed, and what the message said to leave alone is
held against what was done since.

A turn that a person interrupts does not end in ``Stop``, and a message can be sent while the
assistant works. What was done before such a message was told to nobody, so it stays part of what
is checked (``since``); what the new message says to leave alone counts from the new message on.

Nothing is written to the project. One file for a folder, in the temporary folder of the system,
readable by its owner only; the next message replaces it.

The same is kept of two other moments, so that a change can be held against them (``mark``): when
the person said they had seen what was there (``seen``), and when the extension began to watch
the folder (``start``). Work that was not committed then is not told again.

A commit can be written again (``--amend``, a rebase) and is then not in the history any more. On
the same branch that is still the same work, and what was done since is held against the moment as
before: otherwise a change that was committed in this way would be told to nobody. When the folder
has gone to another branch, the moment does not count there (``left``).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import tempfile
import time

from . import versions
from .model import FlowReviewError

LARGEST = 32 * 1024 * 1024                     # of the file; more was changed than one message is about


def place(root, what):
    """The file about ``root`` in the temporary folder."""
    # gettempdir() itself tests writability by creating a file, even in cwd as a fallback.
    folder = tempfile.tempdir or os.getenv("TMPDIR") or os.getenv("TEMP") or os.getenv("TMP")
    folder = os.path.realpath(folder or (os.path.expanduser(r"~\AppData\Local\Temp") if os.name == "nt" else "/tmp"))
    root = os.path.normcase(os.path.realpath(root))
    if os.path.join(os.path.normcase(folder), "").startswith(os.path.join(root, "")):
        raise OSError
    return os.path.join(folder, "flowreview-%s-" % what + hashlib.sha256(
        root.encode("utf-8", "surrogatepass")).hexdigest()[:16])


def _open(path, flags):
    """Exclusive creation, or read without following a link. Never block on a FIFO."""
    if os.name != "nt":
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    # Windows ignores mode 0600. Protect the file from inherited access at creation.
    import ctypes as c
    import msvcrt

    class Security(c.Structure):
        _fields_ = [("length", c.c_ulong), ("descriptor", c.c_void_p), ("inherit", c.c_int)]

    create = bool(flags & os.O_CREAT)
    descriptor = c.c_void_p()
    if create and not c.windll.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            "D:P(A;;FA;;;OW)", 1, c.byref(descriptor), None):
        raise c.WinError()
    try:
        security = Security(c.sizeof(Security), descriptor, 0)
        open_file = c.windll.kernel32.CreateFileW
        open_file.restype = c.c_void_p
        # CREATE_NEW or OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT
        handle = open_file(os.fspath(path), 0x40000000 if create else 0x80000000, 1,
                           c.byref(security) if create else None, 1 if create else 3, 0x00200000, None)
        if handle == c.c_void_p(-1).value:
            raise c.WinError()
        return msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_WRONLY if create else os.O_RDONLY))
    finally:
        if descriptor:
            c.windll.kernel32.LocalFree(descriptor)


def write(path, text):
    """Whole or not at all, and for its owner only."""
    temp = os.path.join(os.path.dirname(path), "flowreview-" + os.urandom(16).hex())
    f = open(temp, "x", encoding="ascii", opener=_open)
    try:
        with f:
            f.write(text)
        os.replace(temp, path)
    finally:
        if os.path.lexists(temp):
            os.unlink(temp)


def read(path, limit):
    """What ``write`` left there, or None: a link or another person's file is not ours."""
    try:
        if os.path.islink(path) or not os.path.isfile(path):
            return None
        with open(path, encoding="ascii", opener=_open) as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > limit:
                return None
            if hasattr(os, "getuid") and (st.st_uid != os.getuid() or st.st_mode & 0o077):
                return None
            text = f.read(limit + 1)
    except (OSError, ValueError):
        return None
    return text if len(text) <= limit else None


def _stands(root):
    """How the folder differs from its last commit now, as it is kept, or None when it is too much."""
    commit = versions.commit_of(root, "HEAD")
    state = versions.standing(root, commit, budget=LARGEST * 3 // 4)
    if state is None:
        return None
    return {"commit": commit, "files": {
        name: dict(then, text=base64.b64encode(then["text"]).decode("ascii")) if then and "text" in then else then
        for name, then in state.items()}}


def digest(root):
    """What tells whether the folder still stands as it did, or None when that is too much to keep."""
    state = _stands(root)
    return state and hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def mark(root, kind, expect=None):
    """Keep how the folder stands now. ``expect``: the ``digest`` of what the person looked at;
    when the folder has moved on since, they have not seen what is there."""
    state = _stands(root)
    if state is None:
        raise FlowReviewError("too-much", "too much is not committed here to keep how it stands")
    if expect is not None and expect != hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest():
        raise FlowReviewError("moved-on", "the folder has changed since this was looked at")
    note = dict(state, branch=versions.branch_of(root), at=now())
    text = json.dumps(note)
    if len(text) > LARGEST:
        raise FlowReviewError("too-much", "too much is not committed here to keep how it stands")
    try:
        write(place(root, kind), text)
    except OSError as exc:
        raise FlowReviewError("mark-unwritable", "cannot keep how the folder stands: %s" % (exc.strerror or "no place for it"))
    return {"moment": kind, "at": note["at"], "commit": note["commit"]}


def moment(root, kind="auto"):
    """``{"moment", "at", "commit", "files"}`` of a moment that was kept, or None when there is none
    or the folder has gone to another branch, one that does not come after it. ``auto``: what the
    person saw last, else where watching began."""
    for name in ("seen", "start") if kind == "auto" else (kind,):
        try:
            note = _load(place(root, name))
            state = _state(root, note) if note else None
            if state:
                return dict(state, moment=name, at=note.get("at"), **({"said": note["said"]} if name == "asked" else {}))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, FlowReviewError):
            continue
    return None


def left(root):
    """``{"moment", "at"}`` that ``auto`` would have taken, had the folder not gone to another branch."""
    for name in ("seen", "start"):
        try:
            note = _load(place(root, name))
        except OSError:
            continue
        if note.get("commit"):
            return {"moment": name, "at": note.get("at")}
    return None


def moments(root):
    """The moments this folder can be compared with, without what is kept of them."""
    found = [moment(root, kind) for kind in ("asked", "seen", "start")]
    return [{k: m[k] if k != "said" else " ".join(m[k].split())[:200] for k in ("moment", "at", "commit", "said") if k in m} for m in found if m]


def keep(root, event):
    """A message was sent. The one before is forgotten first, whatever happens after."""
    path = place(root, "asked")
    last = _load(path)
    try:
        os.unlink(path)
    except OSError:
        pass
    said, session = event.get("prompt"), event.get("session_id")
    if not isinstance(said, str) or not isinstance(session, str) or not session:
        return
    state = _stands(root)
    if state is None:
        return
    note = dict(state, branch=versions.branch_of(root), session=session, turn=os.urandom(12).hex(), said=said, at=now())
    if last.get("session") == session and not last.get("told"):
        note["since"] = last.get("since") or {k: last.get(k) for k in ("commit", "branch", "files")}
        if len(json.dumps(note)) > LARGEST:
            del note["since"]
    text = json.dumps(note)
    if len(text) <= LARGEST:
        write(path, text)


def answered(root, session, turn):
    """What was done until now has been checked."""
    path = place(root, "asked")
    note = _load(path)
    if note.get("session") == session and note.get("turn") == turn and not note.get("told"):
        write(path, json.dumps(dict(note, told=True)))


def _load(path):
    try:
        note = json.loads(read(path, LARGEST) or "null")
    except (ValueError, RecursionError):
        note = None
    return note if isinstance(note, dict) else {}


def _state(root, note):
    """``{"commit", "files"}`` as the check takes it, or None when the folder has left that commit
    for another branch. Git keeps a commit that was written again for some weeks."""
    if not versions.comes_after(root, note["commit"]):
        if not note.get("branch") or note["branch"] != versions.branch_of(root):
            return None
        versions.commit_of(root, note["commit"])
    return {"commit": note["commit"], "files": {
        name: dict(then, text=base64.b64decode(then["text"])) if then and "text" in then else then
        for name, then in note["files"].items()}}


def recall(root, session):
    """The last message of this session: ``{"said", "commit", "files", "since"}``, or None when
    there is none, or when the folder has gone to another branch, one that does not come after it."""
    note = _load(place(root, "asked"))
    try:
        state = _state(root, note) if note and note["session"] == session else None
        if state is None:
            return None
        return dict(state, turn=note.get("turn"), said=note["said"], since=_state(root, note["since"]) if note.get("since") else None)
    except (ValueError, KeyError, TypeError, AttributeError, FlowReviewError):
        return None
