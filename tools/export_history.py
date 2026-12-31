"""Keep the conversation history of this project inside the project.

    python tools/export_history.py            # export every Claude Code session of this project
    python tools/export_history.py --verify   # prove the copies are complete (exit 1 if not)
    python tools/export_history.py --hook     # quiet mode for the Stop / SessionEnd hook in .claude/settings.json

For every session it writes, under docs/history/:

    raw/<session>.jsonl     the complete transcript, byte for byte: every message, every tool
                            call with its input and output, in the order it happened
    <date>-<session>.md     a readable rendering: every message from the user and from the
                            assistant in full, and each tool call as one line
    MANIFEST.json           per session: size and SHA-256 of the raw copy, message counts
    INDEX.md                the list of sessions

Re-running is safe: files are rewritten only when a transcript has grown.
Nothing outside docs/history/ is touched.

`raw/` is listed in .gitignore because transcripts contain local paths and
account details; the Markdown files have e-mail addresses removed.

Claude Code stores transcripts in ~/.claude/projects/<folder-slug>/. Other
agents (Codex, etc.) keep theirs elsewhere; they should add a session note to
docs/HANDOFF.md instead.
"""

import hashlib
import json
import os
import re
import shutil
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "docs", "history")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
INJECTED = re.compile(r"<browser_instruction>.*?</browser_instruction>", re.S)


def slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def transcript_dirs():
    home = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    if not os.path.isdir(home):
        return []
    want = slug(REPO).lower()
    return [os.path.join(home, name) for name in os.listdir(home) if name.lower() == want]


def find_transcripts(extra=None):
    found = {}
    for folder in transcript_dirs():
        for dirpath, _dirs, files in os.walk(folder):
            if os.path.basename(dirpath) == "memory":
                continue
            for name in files:
                if name.endswith(".jsonl"):
                    found[os.path.join(dirpath, name)] = True
    if extra and os.path.isfile(extra):
        found[extra] = True
    return sorted(found)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clean(text):
    text = REMINDER.sub("", text or "")
    text = INJECTED.sub("", text)
    text = EMAIL.sub("<email>", text)
    return text.strip()


def tool_line(block):
    name = block.get("name", "tool")
    arg = block.get("input") or {}
    hint = ""
    for key in ("description", "file_path", "pattern", "skill", "query", "url", "command", "prompt"):
        value = arg.get(key)
        if isinstance(value, str) and value.strip():
            hint = " ".join(value.split())
            break
    if name == "mcp__claude-in-chrome__browser_batch":
        hint = "%d browser actions" % len(arg.get("actions") or [])
    hint = EMAIL.sub("<email>", hint)
    return "- `%s` %s" % (name, hint[:160] + ("…" if len(hint) > 160 else ""))


def messages(path):
    """Yield ('user'|'user-queued'|'assistant'|'meta'|'tool'|'summary', timestamp, text, sidechain)."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            stamp = rec.get("timestamp") or ""
            kind = rec.get("type")
            side = bool(rec.get("isSidechain"))
            if kind == "summary":
                yield "summary", stamp, clean(str(rec.get("summary", ""))), side
                continue
            if kind == "attachment":
                # a message the user typed while the assistant was still working
                att = rec.get("attachment") or {}
                if att.get("type") == "queued_command" and (att.get("origin") or {}).get("kind") == "human":
                    prompt = att.get("prompt")
                    parts = [prompt] if isinstance(prompt, str) else [
                        b.get("text", "") for b in (prompt or []) if isinstance(b, dict) and b.get("type") == "text"]
                    body = "\n\n".join(t for t in (clean(p) for p in parts) if t)
                    if body:
                        yield "user-queued", stamp, body, side
                continue
            msg = rec.get("message")
            if kind not in ("user", "assistant") or not isinstance(msg, dict):
                continue
            content = msg.get("content")
            blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
            texts = []
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    text = clean(block.get("text", ""))
                    if text:
                        texts.append(text)
                elif block.get("type") == "tool_use":
                    yield "tool", stamp, tool_line(block), side
            if not texts:
                continue
            if kind == "user" and rec.get("isMeta"):
                # instructions the harness injected (a skill body, a hook notice): noted, not reproduced
                yield "meta", stamp, " ".join(" ".join(texts).split())[:110], side
            else:
                yield kind, stamp, "\n\n".join(texts), side


def render(path):
    """Return (markdown, meta) for one transcript. Messages are rendered in full."""
    lines = []
    meta = {"session": os.path.splitext(os.path.basename(path))[0], "start": None, "end": None,
            "user": 0, "assistant": 0, "tools": 0, "first": ""}
    pending = []

    def flush():
        if pending:
            lines.append("")
            lines.extend(pending)
            lines.append("")
            del pending[:]

    for kind, stamp, text, side in messages(path):
        if stamp:
            meta["start"] = meta["start"] or stamp
            meta["end"] = stamp
        when = ("  ·  " + stamp[:19].replace("T", " ")) if stamp else ""
        if kind == "tool":
            pending.append(text)
            meta["tools"] += 1
        elif kind == "meta":
            pending.append("- _harness injected instructions:_ %s…" % text)
        elif kind == "summary":
            flush()
            lines.append("> Context was summarized here: %s\n" % text)
        else:
            flush()
            if kind == "assistant":
                who = "Assistant"
                meta["assistant"] += 1
            else:
                who = "User" if kind == "user" else "User (sent while the assistant was working)"
                meta["user"] += 1
                if not meta["first"]:
                    meta["first"] = " ".join(text.split())[:140]
            if side:
                who += " (subagent)"
            lines.append("### %s%s\n" % (who, when))
            lines.append(text + "\n")
    flush()
    head = ["# Session %s" % meta["session"], "",
            "- Started: %s" % (meta["start"] or "unknown"), "- Last entry: %s" % (meta["end"] or "unknown"),
            "- Messages: %d from the user, %d from the assistant, %d tool calls" % (meta["user"], meta["assistant"], meta["tools"]),
            "- Complete transcript: `raw/%s.jsonl`" % meta["session"], "",
            "Every message is given in full. Tool calls are listed by name with a one-line "
            "description; their inputs and outputs, and the assistant's private reasoning, are in the "
            "raw transcript. System reminders and e-mail addresses are removed here.", "", "---", ""]
    return "\n".join(head + lines) + "\n", meta


def short(session):
    # A subagent's transcript is named "agent-<id>": eight letters of that are "agent-" and two
    # of the id, and a day with a dozen subagents had two that began alike, one page written
    # over the other. Their names keep twelve letters of the id.
    return session[:18] if session.startswith("agent-") else session[:8]


def md_name(meta):
    return "%s-%s.md" % ((meta["start"] or "undated")[:10], short(meta["session"]))


def export(extra=None, quiet=False):
    paths = find_transcripts(extra)
    if not paths:
        if not quiet:
            print("no Claude Code transcript found for %s" % REPO)
        return 0
    os.makedirs(os.path.join(OUT, "raw"), exist_ok=True)
    index, manifest, written = [], [], 0
    for path in paths:
        name = os.path.basename(path)
        raw_copy = os.path.join(OUT, "raw", name)
        if not os.path.isfile(raw_copy) or os.path.getsize(raw_copy) != os.path.getsize(path) \
                or os.path.getmtime(raw_copy) < os.path.getmtime(path):
            shutil.copyfile(path, raw_copy)
        markdown, meta = render(raw_copy)
        if not (meta["user"] or meta["assistant"]):
            continue
        md_path = os.path.join(OUT, md_name(meta))
        old = None
        if os.path.isfile(md_path):
            with open(md_path, "r", encoding="utf-8") as f:
                old = f.read()
        if old != markdown:
            with open(md_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(markdown)
            written += 1
        index.append((meta["start"] or "", md_name(meta), meta))
        manifest.append({"session": meta["session"], "raw": "raw/" + name, "markdown": md_name(meta),
                         "bytes": os.path.getsize(raw_copy), "sha256": sha256(raw_copy),
                         "started": meta["start"], "lastEntry": meta["end"],
                         "userMessages": meta["user"], "assistantMessages": meta["assistant"],
                         "toolCalls": meta["tools"]})
    index.sort()
    rows = ["# Conversation history", "",
            "Every session that worked on this project, oldest first. Generated by "
            "`python tools/export_history.py`, which also runs by itself whenever a Claude Code session "
            "stops (the hook in `.claude/settings.json`). `python tools/export_history.py --verify` "
            "checks that the copies are complete.", "",
            "| Date | Session | Messages | Opening request |", "|---|---|---|---|"]
    for _start, name, meta in index:
        rows.append("| %s | [%s](%s) | %d user, %d assistant, %d tool calls | %s |" % (
            (meta["start"] or "")[:10], short(meta["session"]), name, meta["user"], meta["assistant"],
            meta["tools"], meta["first"].replace("|", "\\|")))
    logs = sorted(n for n in os.listdir(OUT) if n.endswith("-log.md"))
    if logs:
        rows += ["", "Session logs written by the agent itself (what was asked, what was decided and why, "
                 "what was found). Start with these; they also carry the short status lines that the "
                 "harness transcript does not record:", ""]
        rows += ["- [%s](%s)" % (n, n) for n in logs]
    rows += ["", "Each Markdown file gives every message in full. The complete transcripts, including "
             "every tool input and output, are in `raw/` (JSON Lines, one event per line); `MANIFEST.json` "
             "records their size and SHA-256. `raw/` contains local paths and account details, so it is "
             "listed in `.gitignore`; the Markdown files have e-mail addresses removed.", ""]
    with open(os.path.join(OUT, "INDEX.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rows))
    with open(os.path.join(OUT, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"exportedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "sessions": manifest}, f, indent=1)
        f.write("\n")
    if not quiet:
        print("history: %d session(s), %d file(s) updated in docs/history/" % (len(index), written))
    return 0


def verify():
    """Check that docs/history/ holds every session completely. Returns the number of problems."""
    problems = 0
    sources = {os.path.basename(p): p for p in find_transcripts()}
    try:
        with open(os.path.join(OUT, "MANIFEST.json"), encoding="utf-8") as f:
            manifest = {s["raw"].split("/")[-1]: s for s in json.load(f)["sessions"]}
    except (OSError, ValueError):
        print("FAIL  no MANIFEST.json: run python tools/export_history.py first")
        return 1
    for name, source in sorted(sources.items()):
        raw_copy = os.path.join(OUT, "raw", name)
        entry = manifest.get(name)
        if not os.path.isfile(raw_copy) or entry is None:
            texts = [m for m in messages(source) if m[0] in ("user", "user-queued", "assistant")]
            if texts:
                print("FAIL  %s is not exported" % name)
                problems += 1
            continue
        src_size, copy_size = os.path.getsize(source), os.path.getsize(raw_copy)
        with open(source, "rb") as f:
            prefix = hashlib.sha256(f.read(copy_size)).hexdigest()
        if prefix != sha256(raw_copy):
            print("FAIL  %s: the raw copy is not a faithful copy of the transcript" % name)
            problems += 1
            continue
        behind = src_size - copy_size
        with open(os.path.join(OUT, entry["markdown"]), encoding="utf-8") as f:
            markdown = f.read()
        missing = 0
        total = 0
        for kind, _stamp, text, _side in messages(raw_copy):
            if kind not in ("user", "user-queued", "assistant"):
                continue
            total += 1
            if text not in markdown:
                missing += 1
        if missing:
            print("FAIL  %s: %d of %d messages are not in %s in full" % (name, missing, total, entry["markdown"]))
            problems += 1
        else:
            note = "" if behind <= 0 else \
                "  (the live transcript has grown by %d bytes since; the hook exports them when the session stops)" % behind
            print("ok    %s: byte-identical raw copy (%d bytes), all %d messages in full in %s%s"
                  % (short(name), copy_size, total, entry["markdown"], note))
    if not sources:
        print("no Claude Code transcript found for %s" % REPO)
    print("history %s" % ("verified" if not problems else "has %d problem(s)" % problems))
    return problems


def main(argv):
    if "--verify" in argv:
        return 1 if verify() else 0
    extra = None
    if "--hook" in argv:
        try:
            extra = json.loads(sys.stdin.read() or "{}").get("transcript_path")
        except ValueError:
            extra = None
    return export(extra, quiet="--hook" in argv)


if __name__ == "__main__":
    if "--hook" in sys.argv:
        # As a hook this must never get in the way of the session: stay quiet, always succeed.
        try:
            main(sys.argv[1:])
        except Exception:
            pass
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
