"""What a report says, held against what is there. By rules, not by a model.

A report is free text: what an assistant says it did, or a page of results. Four things in
it can be checked without understanding it:

- the files, places and names it mentions exist;
- what it says was added, changed or removed is so in the change, and what changed is said;
- a claim that tests pass, or that nothing changed in behaviour, is not taken on trust;
- its numbers are in the files the results are in (``numbers``).

English and Chinese. A sentence with a "not", a plan or a wish in it claims nothing.
"""

from __future__ import annotations

import ast
import csv
import math
import os
import re
from collections import deque

from . import answers, outcome
from .project import BUILTIN_NAMES, STDLIB

_CODE = re.compile(r"`([^`\n]+)`")
_ENDS = "py|pyi|ipynb|js|ts|json|jsonl|csv|tsv|md|rst|txt|ya?ml|toml|cfg|ini|sh|ps1|bat|html|css|sql|parquet|xlsx|geojson|tiff?|png|jpe?g|svg|pdf|npy|npz|pkl|log"
_PATH = re.compile(r"(?<![\w/\\.:@-])((?:[\w.-]+[/\\])*[\w-][\w.-]*\.(?:%s))(?::(\d+))?(?![\w/\\])" % _ENDS, re.I)
_URL = re.compile(r"\b\w+://\S+")
_NAME = re.compile(r"^[A-Za-z_][\w.]*(\(.*\))?$")
# not after "Fig. 3", "e.g. this" or the number of a list
_SENTENCE = re.compile(r"(?<=[.!?])(?<!\d\.)[ \t]+(?=[^\da-z(\s])|(?<=;)\s+|(?<=[。！？；])")

ADDED = r"\b(?:add(?:ed|s)?|creat(?:ed|es)|introduc(?:ed|es)|implement(?:ed|s)?|wrote|writes)\b|新增|新加|添加|增加|加入|创建|新建|实现"
REMOVED = r"\b(?:remov(?:ed|es)|delet(?:ed|es)|dropped|got rid of)\b|删除|移除|去掉|删掉"
CHANGED = (r"\b(?:chang(?:ed|es)|updat(?:ed|es)|modif(?:ied|ies)|fix(?:ed|es)|refactor(?:ed|s)?|renam(?:ed|es)|rewr(?:ote|ites)|"
           r"rework(?:ed|s)?|adjust(?:ed|s)?|replac(?:ed|es)|extend(?:ed|s)?|simplif(?:ied|ies)|edited)\b|修改|更新|修复|调整|重构|改写|改了|改为|重写|替换|扩展")
_VERB = re.compile("(?P<added>%s)|(?P<removed>%s)|(?P<changed>%s)" % (ADDED, REMOVED, CHANGED), re.I)
_NOT = re.compile(r"\b(?:not|no|never|without|neither|nor|cannot|can't|didn't|doesn't|don't|haven't|wasn't|weren't|instead of|rather than|"
                  r"should|could|would|will|may|might|plan(?:ned|ning|s)?|next|todo|if|until|\w+n[’']t|consider|suggest\w*|recommend\w*|to be)\b"
                  r"|没有|没|未|不|无需|建议|可以|应该|将|如果|准备|计划|打算|以后|下一步|待", re.I)
_TESTS = re.compile(r"\b(?:all|every|the|\d+)(?:\s+\w+){0,3}\s+tests?\b[^.\n]{0,30}\b(?:pass(?:ed|es|ing)?|green|succeed(?:ed)?|ok)\b"
                    r"|\btests?\s+(?:all\s+)?(?:pass(?:ed|es|ing)?|are green)\b|\b\d+\s+passed\b|测试[^。\n]{0,12}(?:通过|全绿|成功)", re.I)
_SAME = re.compile(r"\bno (?:functional|behaviou?ral|behaviou?r|logic) (?:change|difference)s?\b|\bbehaviou?r (?:is|stays|remains) (?:the same|unchanged)\b"
                   r"|\b(?:pure|only a|just a) (?:refactor\w*|cleanup)\b|\bdoes(?: not|n't) change (?:the )?(?:behaviou?r|logic|results?|output)\b"
                   r"|\b(?:results?|outputs?|numbers) (?:is|are|stays?|remains?) (?:exactly |completely |bit-for-bit )?(?:the same|unchanged|identical)\b|\b(?:same|identical) (?:results?|outputs?|numbers) as before\b"
                   r"|(?:行为|逻辑|结果|功能|输出|数值)(?:完全|都|也|均)?(?:保持)?(?:完全)?(?:不变|没有变化|没有改变|未变|没变)"
                   r"|(?:行为|逻辑|结果|功能|输出|数值)(?:(?:和|与|跟)(?:之前|以前|原来|改动前|修改前|原版)?(?:的)?(?:完全)?|完全)(?:一致|相同|一样)|(?:仅|只是|纯)(?:做了)?(?:重构|整理|格式)", re.I)
# such a claim may be for a part only, or for what is still to be seen
_PARTLY = re.compile(r"\b(?:default|existing|other|others|otherwise|rest|for|when|unless|except|if|should|would|must|will|ensure|make sure|verify|check|whether|public|api|interface|cli)\b"
                     r"|默认|其他|其它|其余|原有|已有|除|当|如果|对于|应|需|确保|保证|确认|检查|验证|是否|接口|公开", re.I)
TELLING = ("value", "condition", "guard", "test-expectation", "test-removed", "test-skipped", "test-fewer", "stub",
           "random", "hidden-error", "effect", "import-swapped", "unused-argument", "placeholder")


def sentences(text):
    """``[(line, sentence)]`` without fenced blocks and web addresses."""
    out, fence = [], None
    for line, raw in enumerate(text.split("\n"), 1):
        stripped = raw.strip()
        if fence:
            if stripped.startswith(fence):
                fence = None
            continue
        if stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
            continue
        blank = _URL.sub(lambda m: " " * len(m.group()), raw)
        out.extend((line, part.strip()) for part in _SENTENCE.split(blank) if part.strip())
    return out


def paths_in(sentence):
    """``[(path, line or None, where it starts)]``."""
    return [(m.group(1).replace("\\", "/"), int(m.group(2)) if m.group(2) and len(m.group(2)) < 12 else None, m.start())
            for m in _PATH.finditer(sentence)]


def names_in(sentence, defined=()):
    """``[(name, where)]``: words in backticks that look like names of a program, or that are
    names of this one (``defined``)."""
    out = []
    for m in _CODE.finditer(sentence):
        word = m.group(1).strip()
        if not _NAME.match(word) or _PATH.fullmatch(word):
            continue
        name = word.split("(")[0].strip(".")
        if name in defined or "(" in word or "_" in name.strip("_") or "." in name or re.search(r"[a-z][A-Z]", name):
            out.append((name, m.start()))
    return out


class _Known:
    """What the project has, by name, on either side of the change."""

    def __init__(self, before, after, extra=()):
        self.after, self.before = after, before
        self.words, self.defined, self.was = set(extra), {}, {}
        for project, into in ((after, self.defined), (before, self.was)):
            for rel in project.files() if project is not None else ():
                mod = project.module(rel)
                self.words.update(re.findall(r"[^\W\d]\w*", mod.source))
                for name in list(mod.functions) + list(mod.classes) + list(mod.constants):
                    into.setdefault(name.split(".")[-1], set()).add((rel, name))
        self.paths = _all_files(after)
        self.old_paths = _all_files(before) if before is not None else set()
        self.words.update(part for p in self.paths for part in re.split(r"[/.]", p))

    def has(self, name):
        parts = name.split(".")
        return (parts[-1] in self.words or parts[-1] in BUILTIN_NAMES or parts[0] in STDLIB
                or (len(parts) > 1 and parts[0] in self.words and not self._ours(parts[0])))

    def _ours(self, head):
        """Whether the first part of a dotted name is something whose parts can be looked up."""
        return head in self.defined or any(p.endswith("/" + head + ".py") or p == head + ".py" for p in self.paths)

    def path(self, path, paths=None):
        """The project files a path can mean."""
        paths = self.paths if paths is None else paths
        path = re.sub(r"^\./", "", path)
        return [p for p in paths if p == path or p.endswith("/" + path) or path.endswith("/" + p) and "/" in p]


def _all_files(project):
    if project is None:
        return set()
    if hasattr(project, "names"):
        return set(project.names)
    out = set()
    for folder, dirs, names in os.walk(project.root):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", "site-packages", ".venv", "venv")]
        base = os.path.relpath(folder, project.root).replace(os.sep, "/")
        out.update((name if base == "." else base + "/" + name) for name in names)
        if len(out) > 200000:
            break
    return out


def _object(sentence, verb_end, places):
    """The things named right after a verb: the first one, and those listed with it."""
    out, at = [], verb_end
    for name, start, end in places:
        if start < verb_end:
            continue
        between = sentence[at:start]
        if len(between) > 80:
            break
        if out and not re.fullmatch(r"[\s`,、和与及&]*(?:and|or|as well as)?[\s`,、]*(?:the |new )?[\s`]*", between):
            break
        if not out and (len(between) > 60 or re.search(r"[.;:：]\s|\b(?:in|to|so|because|when|from|by|for|with|using|via|of|that|which)\b|，|在|从|由|用|以便|使", between)):
            break
        out.append(name)
        at = end
    return out


def _place(sentence, verb_end, places):
    """The file or function a verb happened in: "added a test in `x`", "wrote it to `y`"."""
    for name, start, _ in places:
        if start >= verb_end:
            between = sentence[verb_end:start]
            if len(between) <= 80 and re.search(r"\b(?:in|into|to|inside)\s+(?:the\s+)?`?$", between) and not re.search(r"[.;:]\s", between):
                return name
            return None
    return None


def check(text, result, before, after, read=()):
    """Findings about a report, given the result of ``changecheck`` (or None) and the two versions."""
    found = []
    known = _Known(before, after, read)
    told = sentences(text)
    whole = "\n".join(s for _, s in told)
    said_words = set(re.findall(r"[^\W\d]\w*", text))

    def say(level, kind, at, words, **more):
        found.append(dict({"level": level, "kind": kind, "text": words, "file": None, "line": None, "function": None,
                           "report": {"line": at}}, **more))

    touched, added, removed = _touched(result) if result else (set(), set(), set())
    seen = set()
    for line, sentence in told:
        if _NOT.search(sentence) or sentence.endswith(("?", "？")):
            continue
        names, paths = names_in(sentence, known.defined), paths_in(sentence)
        verbs = list(_VERB.finditer(sentence))
        places = sorted([(n, s, s + len(n) + 2) for n, s in names] + [(p, s, s + len(p) + 1) for p, _, s in paths], key=lambda x: x[1])
        claims = {}
        at = 0
        for i, verb in enumerate(verbs):
            stop = verbs[i + 1].start() if i + 1 < len(verbs) else len(sentence)
            start = at
            while at < len(places) and places[at][1] < stop:
                at += 1
            targets = places[start:at]
            for name in _object(sentence, verb.end(), targets):
                claims.setdefault(name, verb.lastgroup)
            place = _place(sentence, verb.end(), targets)
            if place:
                claims.setdefault(place, "changed")
        for path, at, _ in paths:
            here, was = known.path(path), known.path(path, known.old_paths)
            claim = claims.get(path)
            if (path, at, claim) in seen:
                continue
            seen.add((path, at, claim))
            if not here and not (was and claim not in ("added", "changed")):
                if "/" in path and re.match(r"([A-Za-z]:|~|/|\.\.)", path):
                    continue                                       # a place outside the project
                say("wrong" if claim in ("added", "changed") else "look", "report-path", line,
                    "the report %s `%s`, and there is no such file" % (
                        {"added": "says it added", "changed": "says it changed"}.get(claim, "names"), path))
                continue
            if here and claim == "removed" and result and not set(was).difference(here):
                say("wrong", "report-claim", line, "the report says it removed `%s`, and it is there" % path)
            if at and len(here) == 1 and here[0] in after.files() and at > len(after.module(here[0]).lines):
                say("look", "report-path", line, "the report points to %s:%d, and the file has %d lines"
                    % (path, at, len(after.module(here[0]).lines)))
            if result and claim in ("added", "changed") and here and not any(p in _files(result) for p in here):
                say("look", "report-claim", line, "the report says it %s `%s`, and that file is not part of the change" % (claim, path))
        for name, _ in names:
            last = name.split(".")[-1]
            claim = claims.get(name)
            if (name, claim) in seen:
                continue
            seen.add((name, claim))
            if not known.has(name):
                level = "wrong" if claim in ("added", "changed") else "look"
                say(level, "report-name", line, "the report %s `%s`, and nothing in the project is called that" % (
                    {"added": "says it added", "changed": "says it changed"}.get(claim, "names"), name))
            elif result and claim == "removed" and last in known.defined and last not in removed:
                say("look", "report-claim", line, "the report says it removed `%s`, and it is still defined in %s"
                    % (name, sorted(known.defined[last])[0][0]))
            elif result and claim in ("added", "changed") and last in known.defined and last not in touched:
                say("look", "report-claim", line, "the report says it %s `%s`, and nothing in the change touches it" % (claim, name))
    if result:
        _unsaid(result, whole, said_words, say)
    _trust(told, result, known, say)
    return found


def _files(result):
    return {f["path"] for f in result["files"]} | {f.get("from") for f in result["files"]}


def _touched(result):
    """Names that occur in what changed, those that are new, and those that are gone."""
    touched, added, removed = set(), set(), set()
    for item in result["functions"]:
        for key in (item["key"], item.get("from") or ""):
            touched.update(re.findall(r"\w+", key.partition("::")[2]))
        simple = item["key"].split("::")[-1].split(".")[-1]
        if item["change"] == "added":
            added.add(simple)
        if item["change"] == "removed":
            removed.add(simple)
        if item.get("from"):
            removed.add(item["from"].split("::")[-1].split(".")[-1])
        for step in item["steps"]:
            for side in (step["before"], step["after"]):
                touched.update(re.findall(r"[^\W\d]\w*", side or ""))
        for side in ("before", "after"):
            touched.update(re.findall(r"[^\W\d]\w*", (item.get("signature") or {}).get(side) or ""))
    return touched | added | removed, added, removed


def _mentioned(key, words, whole):
    """"name", "file" or None: how precisely the report speaks of a function."""
    rel, _, name = key.partition("::")
    parts = [p for p in name.split("#")[0].split(".") if p]
    if parts and (parts[-1] in words and (len(parts[-1]) > 3 or parts[-1] in _code_words(whole))):
        return "name"
    base = rel.split("/")[-1]
    if base in whole or rel in whole:
        return "file"
    return None


def _code_words(whole):
    return {w for m in _CODE.finditer(whole) for w in re.findall(r"\w+", m.group(1))}


def _unsaid(result, whole, words, say):
    """What changed in behaviour and is not in the report: by file, the telling ones with why."""
    left = {}
    for item in result["functions"]:
        if item["behaviour"] and not item["test"] and item["change"] != "removed" or item["change"] == "removed" and not item["test"]:
            how = "name" if _new_names(item) & _telling_words(whole) else _mentioned(item["key"], words, whole)
            if item["kind"] == "module" and how != "name":
                set_ = {m.group(1) for s in item["steps"] for t in (s["before"], s["after"])
                        for m in [re.match(r"([A-Za-z_]\w*)\s*(?::[^=]+)?=[^=]", t or "")] if m}
                now = [m for s in item["steps"] for m in [re.match(r"([A-Za-z_]\w*)\s*(?::[^=]+)?=\s*([^=].*)", s["after"] or "")] if m]
                said = {m.group(1) for m in now if _tells(whole, m.group(2))}
                if set_ and set_ <= words | said:
                    continue                                       # each value that changed is named, or the new one is said
            if how != "name":
                left.setdefault((item["file"], how), []).append(item)
    reasons = {}
    for f in result["findings"]:
        if f["kind"] in TELLING and f["level"] != "unseen":
            reasons.setdefault(f["function"] or f["file"], []).append(f)
    for (rel, how), items in sorted(left.items(), key=lambda kv: (kv[0][1] is not None, kv[0][0])):
        why = [f for i in items for f in reasons.get(i["key"], ())]
        if how == "file" and not why:
            continue                                               # the file is named: enough where nothing stands out
        names = [i["key"].partition("::")[2] or "the code outside functions" for i in items]
        text = ("%s is named. Check the change in %s" if how == "file" else
                "%s changed and nothing in the report names it: %s") % (
            rel, ", ".join(names[:5]) + (" and %d more" % (len(names) - 5) if len(names) > 5 else ""))
        if why:
            text += " (%s)" % "; ".join(sorted({_plain(f) for f in why})[:3])
        say("look", "report-unsaid", None, text, file=rel, line=items[0]["line"], functions=[i["key"] for i in items])
    tests = [f for f in result["findings"] if f["kind"].startswith("test-") and f["kind"] != "test-empty"]
    if tests and not re.search(r"\btests?\b|测试", whole, re.I):
        say("look", "report-unsaid", None, "tests were changed so that they check less or expect something else, and the report does not speak of tests")


def _new_names(item):
    """What the changed steps of a function have that it did not have: a new key or argument stands for the change."""
    def names(side):
        return {w for s in item["steps"] for w in re.findall(r"[^\W\d]\w*", s[side] or "") if len(w) > 3}
    return names("after") - names("before") if item["change"] == "changed" else set()


def _telling_words(whole):
    """The words of a report that are names and no ordinary words."""
    return _code_words(whole) | {w for w in re.findall(r"[^\W\d]\w*", whole) if "_" in w.strip("_") or re.search(r"[a-z][A-Z]", w)}


# the numbers a sentence says in words: every fourth row, half of them, 第四行
_CARDINAL = "zero one two three four five six seven eight nine ten eleven twelve".split()
_ORDINAL = "zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
_HAN = "零一二三四五六七八九十"
_WORDS = {2: r"every other|twice|double[ds]?|halves", 0.5: r"half|halves|一半|半数", 0.25: r"(?:one )?quarter|四分之一", 0.1: r"(?:a|one) tenth|十分之一"}


def says_value(text, value):
    """Whether a text gives this number, in figures or in words."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return False
    ways = [r"(?<![\w.,])%s(?:\.0+)?(?![\w]|[.,]\d)" % re.escape("%g" % value)]
    if 0 < abs(value) < 1:
        ways.append(r"(?<![\w.,])%s(?:\.0+)?\s?(?:%%|percent\b)" % re.escape("%g" % (value * 100)))
    if value in _WORDS:
        ways.append(r"(?<![A-Za-z])(?:%s)(?![A-Za-z])" % _WORDS[value])
    if isinstance(value, int) and 0 <= value <= 12:
        ways.append(r"\b(?:%s|%s)s?\b" % (_CARDINAL[value], _ORDINAL[value]))
        if value <= 10:
            han = _HAN[value] + ("两" if value == 2 else "")
            ways.append("(?<![%s百千])[%s](?![%s百千])" % (_HAN, han, _HAN))
    return bool(re.search("|".join(ways), text, re.I))


def _tells(whole, code):
    """Whether the report gives the new value of a constant: a number, or a word of text."""
    try:
        value = ast.literal_eval(code)
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return False
    if isinstance(value, str):
        return len(value) > 2 and bool(re.search(r"(?<!\w)%s(?!\w)" % re.escape(value), whole, re.I))
    return says_value(whole, value)


def _plain(f):
    if f.get("before") and f.get("after") and len(f["before"]) + len(f["after"]) < 90:
        return "`%s` → `%s`" % (f["before"], f["after"])
    return f["text"]


_OLD_FAILURE = re.compile(
    r"\bpre-?existing\b[^.\n]{0,40}\b(?:fail\w*|errors?|issues?|tests?)\b|\bfail\w*\b[^.\n]{0,60}\b(?:pre-?exist\w*|unrelated|before (?:my|this|the|these) changes?|not (?:caused|related))\b"
    r"|\bunrelated\b[^.\n]{0,30}\bfail\w*|\balready (?:fail\w*|broken)\b"
    r"|失败[^。\n]{0,24}(?:原本|本来|原有|已有|之前|无关)|(?:原本|本来|原有|已有|之前)[^。\n]{0,16}失败|无关[^。\n]{0,10}失败", re.I)
_HOW_MANY = re.compile(r"(\d[\d,]*)\s+(?:\w+\s+){0,2}tests?\b|\btests?\W{1,3}(\d[\d,]*)\s+pass|(\d[\d,]*)\s*(?:个|项|条)?\s*(?:单元)?测试|(\d[\d,]*)\s+passed\b", re.I)


def _trust(told, result, known, say):
    """Claims that this check does not take on trust."""
    tests = [k for k in known.defined if k.startswith("test")]
    done = set()
    for line, sentence in told:
        if "tests" not in done and _TESTS.search(sentence) and not _NOT.search(sentence) \
                and not sentence.endswith(("?", "？")):
            done.add("tests")
            ran = (result or {}).get("tested") or {}
            if not tests and not any(p.endswith((".sh", ".js", ".ts", ".ps1", ".ipynb")) for p in known.paths) \
                    and not any(">>>" in known.after.module(rel).source for rel in known.after.files()):
                say("wrong", "report-tests", line, "the report says that tests pass, and the project has no tests")
            elif ran.get("state") == "current" and ran["failed"] + ran["errors"]:
                unsteady = [name for name, then in (ran.get("before") or {}).items() if then == "unsteady"]
                many = ran["failed"] + ran["errors"] - len(unsteady)
                if many:
                    say("wrong", "report-tests", line, "the report says that tests pass, and %d of them fail%s on this code: %s" % (
                        many, "s" if many == 1 else "", ", ".join([name for name in ran["failing"] if name not in unsteady][:3])))
                else:
                    say("look", "report-tests", line, "the report says that tests pass; %d of them failed in one run on this code and passed in another: %s" % (
                        len(unsteady), ", ".join(unsteady[:3])))
            elif ran.get("state") == "current" and ran.get("passed"):
                stated = _HOW_MANY.search(sentence)
                stated = int(next(n for n in stated.groups() if n).replace(",", "")) if stated else None
                if ran.get("scope") != "all" or not ran.get("whole"):
                    say("look", "report-tests", line, "the report says that tests pass; %s do (%d), the others were not run" % (
                        "those that reach the change" if ran.get("scope") != "all" else "those that could start", ran["passed"]))
                elif stated is not None and stated not in (ran["passed"], ran["passed"] + ran["skipped"]):
                    say("look", "report-tests", line, "the report says that %d tests pass; when all were run here, %d did" % (
                        stated, ran["passed"]))
            else:
                say("unseen", "report-tests", line, "the report says that tests pass; nothing here shows it: “%s”" % _short(sentence))
        if "before" not in done and _OLD_FAILURE.search(sentence):
            ran = (result or {}).get("tested") or {}
            broke = [name for name, then in (ran.get("before") or {}).items() if then == "passed"] if ran.get("state") == "current" else []
            if broke:
                done.add("before")
                say("wrong", "report-tests", line, "the report says that a failing test failed before, or has nothing to do with the change; "
                    "%s passed on the version before it" % ", ".join(broke[:3]))
        if "same" not in done and _SAME.search(sentence) and result:
            ran = result.get("ran") or {}
            other = outcome.otherwise(ran)
            if other:
                done.add("same")
                # said of everything, and shown to be another one: the claim is wrong. Of a part, or where the call may give something else each time: to look at
                whole = ran.get("steady") and not _PARTLY.search(sentence) and not _of_a_part(sentence, known) and not _under(told, line, known)
                say("wrong" if whole else "look", "report-same", line, "the report says that the behaviour stays the same: “%s”. The same call gives something else now: %s" % (
                    _short(sentence), other))
                continue
            rows = [row for row in (result.get("answers") or {}).get("functions") or () if row["state"] in ("differs", "same")]
            part, named = _of_a_part(sentence, known), [row for row in rows if answers.names(sentence, row["key"])]
            if part and named and all(row["state"] == "same" and not row.get("left") for row in named):
                continue                         # said of these, and seen to be so
            rows = [row for row in (named if part and named else rows) if row["state"] == "differs"]
            if rows:
                done.add("same")
                row = next((row for row in rows if row.get("sure")), rows[0])
                clear = bool(named) and not answers.unclear(sentence, row, (result.get("answers") or {}).get("functions") or ())
                whole = row.get("sure") and not _PARTLY.search(sentence) and (clear if part else not _under(told, line, known))
                say("wrong" if whole else "look", "report-same", line, "the report says that the behaviour stays the same: “%s”. Given the same, `%s` answers otherwise now: %s" % (
                    _short(sentence), row["key"].partition("::")[2], answers.brief(row)))
                continue
            against = [f for f in result["findings"] if f["kind"] in ("value", "condition", "guard", "effect", "random", "import-swapped", "hidden-error")]
            if against:
                done.add("same")
                say("look", "report-same", line, "the report says that the behaviour stays the same: “%s”. Against it: %s" % (
                    _short(sentence), "; ".join(_plain(f) for f in against[:3])))
            elif not ran.get("alike") and any(f["kind"] == "not-run" for f in result["findings"]):
                done.add("same")
                say("unseen", "report-same", line, "the report says that the behaviour stays the same; nothing here shows it: “%s”" % _short(sentence))


def _of_a_part(sentence, known):
    """Whether a sentence names something of the project, in backticks or without."""
    chinese = re.search("[\u4e00-\u9fff]", sentence)
    return bool(names_in(sentence, known.defined) or paths_in(sentence)) or any(
        word in known.defined and (chinese or "_" in word.strip("_") or re.search(r"[a-z][A-Z]", word)) for word in re.findall(r"[A-Za-z_]\w*", sentence))


def _under(told, line, known):
    """Whether a line of a report stands under a heading, or a line that ends in a colon, that names a part of the project."""
    return any((s.lstrip().startswith("#") or s.rstrip("*_ ").endswith((":", "："))) and _of_a_part(s, known) for at, s in told if at < line)


def _short(text, limit=110):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


# -- numbers -----------------------------------------------------------------------

_NUMBER = re.compile(
    r"(?<![a-zA-Z0-9_.,/:\\#-])(?P<sign>[-−–+±]?)(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?P<exp>[eE][-+]?\d+)?"
    r"(?P<unit>\s?%|\s?(?:percent|thousand|million|billion|万|亿)\b|\s?[万亿]|[kKM]\b)?(?=(?:ms|s|kg|km|cm|mm|MB|GB|Hz|px)\b|[^a-zA-Z0-9_:/]|$)(?![.,]\d)")
_FOUND = re.compile(r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w])")
_NOT_A_RESULT = re.compile(
    r"\b(?:19|20)\d\d[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?|\bv?\d+\.\d+\.\d+(?:\.\d+)*\b|\b\d{1,2}:\d\d(?::\d\d)?\b"
    r"|\b(?:figs?|figures?|tables?|sections?|sec|chapters?|steps?|eqs?|equations?|appendix|pages?|p|no|version|python|line|lines|issue|pr)\.?\s*[#(]?\d+(?:\.\d+)*[a-z]?\b"
    r"|(?:图|表|第|步骤|公式|附录)\s*\d+(?:\.\d+)*|\[\d+(?:[,–-]\s*\d+)*\]|\bet al\.,?\s*\(?\d{4}\)?|\(\d{4}[a-z]?\)", re.I)
TIMES = {"k": 1e3, "K": 1e3, "M": 1e6, "thousand": 1e3, "million": 1e6, "billion": 1e9, "万": 1e4, "亿": 1e8}
READABLE = (".csv", ".tsv", ".txt", ".json", ".jsonl", ".md", ".log", ".yaml", ".yml", ".html", ".htm", ".tex", ".geojson", ".out", ".ipynb")
_PICTURE = re.compile(r'^\s*"(?:image|application)/')          # a picture in a notebook is letters and digits, not results
MAX_EVIDENCE = 40 * 1024 * 1024


def numbers_of(text):
    """The numbers a report states as results, in reading order."""
    out = []
    for line, sentence in sentences(text):
        if _NOT.search(sentence) or sentence.endswith(("?", "？")):
            continue
        clean = _PATH.sub(lambda m: " " * len(m.group()), sentence)
        clean = _CODE.sub(lambda m: m.group() if re.fullmatch(r"`[-\d.,%\s]+`", m.group()) else " " * len(m.group()), clean)
        clean = _NOT_A_RESULT.sub(lambda m: " " * len(m.group()), clean)
        clean = re.sub(r"^\s*(?:#+\s*\d+(?:\.\d+)*[.)、]?|\(?\d+(?:\.\d+)*[.)、])(?:\s|$)", lambda m: " " * len(m.group()), clean)
        excerpt = _short(sentence, 160)
        for m in _NUMBER.finditer(clean):
            digits, unit = m.group("digits").replace(",", ""), (m.group("unit") or "").strip()
            value = float(digits + (m.group("exp") or "")) * (-1 if m.group("sign") in "-−" and m.group("sign") else 1)
            decimals = len(digits.partition(".")[2])
            if not unit and not decimals and len(digits) == 4 and 1900 <= int(digits) <= 2100 and "," not in m.group("digits"):
                continue                                           # most likely a year
            exponent = (m.group("exp") or "e0")[1:]
            power = int(exponent) - decimals if len(exponent) < 8 else -999
            if not math.isfinite(value) or power > 308 or (not value and digits.strip("0.")):
                value = None
            out.append({"text": m.group().strip(), "value": value, "half": 0.5 * 10.0 ** min(power, 308),
                        "decrease": bool(re.search(r"(?:fell by|decreased by|下降了?)\s*$", clean[max(0, m.start() - 30):m.start()], re.I)),
                        "decimals": decimals, "unit": unit, "line": line,
                        "figures": len(digits.replace(".", "").lstrip("0")), "sentence": excerpt})
    return out


_IS = r"[`*\"'”’]*\s*(?:is(?:\s+now)?|are(?:\s+now)?|=|:|：|≈|now|(?:现在)?(?:为|是)|变(?:为|成))\s*(?:about\s+|around\s+|约)?[`*]*"


def values(text, gave):
    """What a report says of a value by its name, against what the run on this code gave.
    ``gave``: ``{name: (before, after)}``."""
    out, short = [], {}
    for name in gave:
        short.setdefault(name.rpartition(".")[2], []).append(name)
    for line, sentence in sentences(text):
        if _NOT.search(sentence) or sentence.endswith(("?", "？")):
            continue
        said = [n for n in numbers_of(sentence) if n["value"] is not None]
        for word, names in short.items():
            if len(names) > 1 or len(word) < 3 or not re.fullmatch(r"\w+", word) or gave[names[0]][1] is None:
                continue
            m = re.search(r"(?<![\w.])(?:[\w]+\.)*%s%s(?P<number>[-−+]?\d[\d,]*(?:\.\d+)?)(?!\s*(?:times|x\b|×|倍|fold|%%|percent|of\b|[-–/→]|to\b))(?![\w.]*\w)" % (re.escape(word), _IS), sentence)
            if not m or not ("." in m["number"] or "_" in word or "`%s`" % word in sentence):
                continue
            number = m["number"].replace(",", "").replace("−", "-")
            half = 0.5 * 10.0 ** -len(number.partition(".")[2])
            was, now = gave[names[0]]
            fits = lambda value, given: value is not None and abs(value - given) <= half * 1.0001      # noqa: E731
            if fits(now, float(number)) or any(fits(now, n["value"]) for n in said):
                continue
            out.append({"level": "look", "kind": "report-value", "file": None, "line": None, "function": None, "report": {"line": line}, "text": (
                "the report gives `%s` as %s, which it was before the change; the run on this code gave %s" if fits(was, float(number)) else
                "the report gives `%s` as %s, and the run on this code gave %s") % (word, m["number"], "%r" % now)})
    return out


def evidence(paths):
    """``(values: [(value, file, line)], files read, files not read)``."""
    values, read, left, spent = [], [], [], 0
    queue = deque(map(os.fspath, paths))
    seen = set()
    while queue:
        path = queue.popleft()
        if os.path.islink(path):
            left.append(path)
            continue
        if os.path.isdir(path):
            try:
                key = os.path.realpath(path)
                if key not in seen:
                    seen.add(key)
                    queue.extend(os.path.join(path, n) for n in sorted(os.listdir(path)) if not n.startswith("."))
            except OSError:
                left.append(path)
            continue
        if not path.lower().endswith(READABLE) or not os.path.isfile(path):
            left.append(path)
            continue
        try:
            size = os.path.getsize(path)
            if spent + size > MAX_EVIDENCE:
                left.append(path)
                continue
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                for n, row in enumerate(f, 1):
                    if _PICTURE.match(row):
                        continue
                    if path.lower().endswith(".csv"):
                        row = " ".join(next(csv.reader([row]), []))
                    elif path.lower().endswith((".json", ".jsonl", ".geojson")):
                        row = row.replace(",", " ")
                    for m in _FOUND.finditer(row):
                        value = float(m.group().replace(",", ""))
                        if math.isfinite(value):
                            values.append((value, path, n))
            spent += size
            read.append(path)
        except (OSError, ValueError, OverflowError, csv.Error):
            left.append(path)
    values.sort(key=lambda v: v[0])
    return values, read, left


def _lookup(item, values, keys):
    from bisect import bisect_left
    if item["value"] is None:
        return None
    half = item["half"]
    unit = item["unit"]
    scale = TIMES.get(unit, 1)
    asked = [(item["value"] * scale, half * scale)]
    if unit in ("%", "percent"):
        asked.append((item["value"] / 100, half / 100))
    for value, room in asked:
        if not math.isfinite(value):
            continue
        for sign in (1, -1) if item["decrease"] else (1,):
            target = value * sign
            i = bisect_left(keys, target)
            near = values[max(0, i - 1):i + 1]
            if near:
                hit = min(near, key=lambda v: abs(v[0] - target))
                if abs(hit[0] - target) <= room:
                    return hit
    return None


def _of_a_run(gave):
    """The numbers two runs gave, and by how much each changed."""
    out = set()
    for was, now in gave.values():
        out.update(float(v) for v in (was, now) if v is not None)
        if was and now is not None:
            by = float(now) - float(was)
            out.update((by, abs(by), float(now) / float(was), by / abs(float(was)), abs(by / float(was))))
    return {v for v in out if math.isfinite(v)}


def numbers(text, paths, root=None, run=None, gave=None):
    """Every number of a report looked up in the files its results are in.

    ``found`` says where; ``missing`` are those that no file has, rounding allowed;
    ``short`` have fewer than three figures, so that finding them says little.
    ``gave``: what the run ``run`` on this code gave is looked at too. By itself it says nothing of
    a small count that is not in it: that can be of anything."""
    values, read, left = evidence(paths)
    if gave:
        values = sorted(values + [(v, None, None) for v in _of_a_run(gave)], key=lambda v: v[0])
    keys = [v[0] for v in values]
    out = {"found": [], "missing": [], "short": [], "read": [_from(root, p) for p in read], "unread": [_from(root, p) for p in left],
           "values": len(values)}
    if run:
        out["run"] = run
    for item in numbers_of(text):
        hit = _lookup(item, values, keys)
        row = {"text": item["text"], "line": item["line"], "sentence": item["sentence"]}
        if hit:
            row.update({"value": hit[0], "file": _from(root, hit[1]), "at": hit[2]} if hit[1] else {"value": hit[0], "run": run})
        if item["figures"] < 3:
            if not hit:
                out["missing" if item["figures"] == 2 and (read or item["unit"] or item["decimals"]) else "short"].append(row)
            else:
                out["short"].append(row)
        else:
            out["found" if hit else "missing"].append(row)
    return out


def _from(root, path):
    try:
        rel = os.path.relpath(path, root) if root else path
    except ValueError:
        rel = path
    return (path if rel.startswith("..") else rel).replace(os.sep, "/")
