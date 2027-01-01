"""What was asked for, held against what changed. By rules, not by a model.

A change can be clean and still be another one than was asked for. The words of a task cannot be
understood by rule, but some of them are facts that can be looked up:

- what it says must stay as it is did not change;
- what it says to add is there;
- what it says to change was touched, and a value it gives is in what was written;
- what changed is something it names, or is directly connected with something it names.

English and Chinese. Only a plain sentence ("do not change `mean`") makes a finding "wrong"; where
there is more to it ("do not change how `mean` rounds") the sentence is quoted and a person looks.
Where the task names nothing of the project, nothing is said: plain words are no fault of the change.
"""

from __future__ import annotations

import re

from . import answers
from .reportcheck import _files, _Known, _object, _place, _touched, names_in, paths_in, sentences

_AGAIN = r"(?:ever |directly |manually |otherwise |simply |unnecessarily |further |try to |attempt to |want to |want you to )?"
_NOT_EN = r"(?P<not>do not|don[’']?t|never|without|avoid|must not|mustn[’']?t|should not|shouldn[’']?t|may not|cannot|can[’']?t|no need to|not necessary to)"
_NOT_ZH = r"(?P<zh>请勿|切勿|不要|不得|不能|不可以|不可|不许|不应该|不应|禁止|不用|无需|不必|别|勿)(?:再|去|随意|擅自|直接)?"
_EDIT_EN = r"(?:chang(?:e|ing)|touch(?:ing)?|modify(?:ing)?|edit(?:ing)?|alter(?:ing)?|updat(?:e|ing)|refactor(?:ing)?|rewrit(?:e|ing))"
_GONE_EN = r"(?P<gone>remov(?:e|ing)|mov(?:e|ing)|delet(?:e|ing)|renam(?:e|ing)|drop(?:ping)?)"
_EDIT_ZH, _GONE_ZH = r"(?:修改|改动|改变|更改|变更|改|动|碰|更新|重构|重写|调整)", r"(?P<gonezh>重命名|改名|删除|删掉|删|移除|移动|去掉)"
_KEEP = (re.compile(r"\b%s\s+%s(?:%s|%s)\b" % (_NOT_EN, _AGAIN, _GONE_EN, _EDIT_EN), re.I),
         re.compile(r"%s(?:%s|%s)" % (_NOT_ZH, _GONE_ZH, _EDIT_ZH)))
_TO_THE_READER = re.compile(r"(?:[-*#•]+|\d+[.)、])?\s*(?:\[[ x]\]\s*)?(?:(?:important|note|remember|constraints?|requirements?|rules?|注意|重要|要求|约束|限制|记住)\s*[:：,，]?\s*)?"
                            r"(?:(?:and|but|also|then|finally|please|you|we|however|again|ideally|preferably|absolutely)\s+|"
                            r"但是|[但也并且还你您请]|而且|另外|此外|同时|最后|这次|特别是|千万|务必|一定|绝对|尽量|最好|尽可能|[，,]\s*)*", re.I)
_CONTEXT = re.compile(r"\b(?:if(?! possible\b)|unless|except|apart from|when|provided|examples?|e\.g|optionally|optional|instead of|rather than|"
                      r"maybe|perhaps|might|could|(?<!would )(?<![’']d )like|such as|other than)\b|,\s*only\b(?!\s+(?:chang|touch|modif|edit|updat|alter))|[\"“「]|时[，,]|如果|假如|除非|除了|除外|以外|的话|若|例如|比如|示例|可选|建议|可以考虑", re.I)
_SOFT = re.compile(r"\b(?:no need|not necessary|if possible|ideally|preferably|try (?:not )?to|where possible|unless|except|avoid)\b|不用|无需|不必|尽量|最好|尽可能|除非|除了", re.I)
_STAY = re.compile(r"\b(?:leave|leaving|keep|keeping)\b|保持|保留", re.I)
_AS_IT_IS = r"(?:unchanged|untouched|alone|intact|as (?:it|they) (?:is|are|was|were)|as[- ]is|不变|原样|原状)"
_STAYS = re.compile(r"[\s`]*(?:(?:must|should|has to|have to|needs? to)\s+)?(?:stays?|remains?|be (?:left|kept))\s+" + _AS_IT_IS
                    + r"|[\s`]*(?:函数|方法|类|文件|模块)?[\s`]*(?:要|应|应该|必须|请)?(?:保持(?:不变|原样|原状)|不变|不要(?:动|改|碰)|别(?:动|改|碰))", re.I)
_WORDS_BEFORE = re.compile(r"(?:[\s`*\"'“”‘’(]|\b(?:the|any|anything|our|my|existing|current|whole|either|both|content|code|body|implementation|function|method|class|file|module|"
                           r"constant|variable)(?:e?s)?\b(?:\s+(?:in|of)\b)?|函数|方法|类|文件|模块|常量|变量|现有|已有|任何|的|代码)*", re.I)
_WORDS_AFTER = re.compile(r"(?:[\s`*\"'“”‘’().,;:!，。；：！、]|\b(?:please|itself|themselves|at all|again|any ?more|further|for now|yet|in any way|either|though|here|function|method|class|file|module|constant|"
                          r"variable|code|implementation)(?:e?s)?\b|函数|方法|类|文件|模块|常量|变量|本身|的|代码|实现|这个|这两个|了|吧)*", re.I)
# "a new function called `f` that returns …": what may stand around a thing that is to be made
_NEW_BEFORE = re.compile(r"(?:[\s`*\"'“”‘’(]|\b(?:a|an|the|new|small|simple|public|private|helper|function|method|class|file|module|script|constant|called|named)\b|"
                         r"一个|新的?|名为|叫做?|函数|方法|类|文件|模块|脚本|常量)*", re.I)
_NEW_AFTER = re.compile(r"[\s`*)]*(?:(?:function|method|class|helper|file|module|函数|方法|类|文件|模块)(?!\s*的))?[\s`]*"
                        r"(?:$|[.,:;!，。：；！(（]|(?:that|which|returning|taking|next to|beside|below|above|in|to|for|with|and)\b|来|用于|用来|返回|计算|到)", re.I)
_ABOUT_PAPER = re.compile(r"\b(?:readme|docs?|documentation|comments?|docstrings?|changelog|logs?|menus?|table|list)\b|文档|说明|注释|日志|列表|菜单", re.I)
_ELSE = re.compile(r"\b(?:nothing else(?! (?:has )?(?:changed|is|was)\b)|(?:not|n[’']?t|never|without) (?:chang\w+|touch\w*|modify\w*|edit\w*|alter\w*) (?:anything|any ?thing) else|"
                   r"(?:leave|keep) (?:everything else|all else|the rest)|no other (?:changes|files|functions?|code))\b"
                   r"|(?:不要|别|请勿|不得|不)(?:修改|改动|改变|改|动|碰)(?:其他|其它|别的|其余)|(?:其他|其它|其余|别的)[^。，,\n]{0,8}(?:不要动|不要改|别动|别改|不变|保持原样)", re.I)
_ONLY = re.compile(r"(?<!not )\b(?:only|just)\s+(?:chang(?:e|ing)|touch(?:ing)?|modify(?:ing)?|edit(?:ing)?|updat(?:e|ing)|alter(?:ing)?)\b"
                   r"|\b(?:change|touch|modify|edit|update|alter)\s+only\b|(?<!不)(?:只|仅)(?:能|需要|需|要|可以|可|允许)?(?:修改|改动|更改|改|动|碰|更新|调整)", re.I)
_ADD = re.compile(r"\b(?:add|create|introduce|implement|define)\b|新增|新加|添加|增加|加入|加一个|创建|新建|实现", re.I)
_REMOVE = re.compile(r"\b(?:remove|delete|get rid of)\b|删除|删掉|移除", re.I)
_ACT = re.compile(r"\b(?:fix|make|change|update|modify|rename|let|improve|speed up|optimi[sz]e|refactor|extend|correct|rewrite|adjust|replace|simplify|"
                  r"clean up|tidy|split|edit|convert|round|set|raise|lower|increase|decrease|reduce)\b"
                  r"|修复|修改|更新|优化|重构|让|把|将|调整|重写|改写|替换|简化|扩展", re.I)
_SHOULD = re.compile(r"[\s`]*(?:(?:function|method|class)\s+)?(?:should|must|needs? to|has to|ought to)\b|[\s`]*(?:函数|方法|类)?(?:应该|应当|需要|必须|要)", re.I)
_MAYBE = re.compile(r"\b(?:if|unless|or|either|maybe|perhaps|optionally|could|might|may|for example|e\.g|such as|like|when|once|instead of)\b"
                    r"|如果|除非|或者|或|可以考虑|可选|例如|比如|像|代替|的话", re.I)
_NO = re.compile(r"\b(?:not|never|without|no|nor|cannot|\w+n[’']t)\b|不|别|勿|没", re.I)
_LIBRARY = r"(?:dependenc\w+|librar\w+|packages?)"
_NEW_LIBRARY = re.compile(r"\b(?:no|without|avoid|(?:do not|don[’']?t|never) (?:add|use|introduce|pull in))\s+(?:\w+ing\s+)?(?:any\s+)?(?:(?:new|additional|extra|external|other|more|third[- ]party)\s+)+" + _LIBRARY
                          + r"|(?:only|just)\s+(?:use\s+)?(?:the\s+)?(?:python\s+)?standard library|standard library only|stdlib only"
                          r"|(?:不要|不得|不能|别|禁止|无需|请勿|不)再?(?:新增|增加|添加|引入|加|使用|用)(?:任何|新的?|额外的?|第三方的?|外部的?)*(?:依赖|库|包)"
                          r"|(?:只|仅)(?:能|可以|可)?(?:使用|用)(?: ?Python ?)?(?:的)?标准库", re.I)
_DOES = r"(?:behaviou?rs?|results?|outputs?|logic|numbers)(?!\s+(?:format|file|folder|path|dir|name|shape|type|page|table))"
_SAME = re.compile(r"\b(?:without|do not|don[’']?t|must not|should not|never)\s+(?:chang\w+|alter\w*|affect\w*)\s+(?:\w+\s+){0,2}?" + _DOES + r"\b"
                   r"|\bno (?:change\w*|difference\w*) (?:in|of|to) (?:the )?" + _DOES + r"\b"
                   r"|\b" + _DOES + r" (?:must |should |has to |have to |needs? to )?(?:stays?|remains?|be|not change|not differ)\b(?:(?<=change)|(?<=differ)|\s+(?:exactly )?(?:the same|unchanged|identical))"
                   r"|\bkeep(?:ing)? (?:the |its |their )?" + _DOES + r" (?:the same|unchanged|identical)\b"
                   r"|(?:不要|不能|不得|别|不)(?:改变|影响|改动|改)[^。，,\n]{0,6}(?:行为|结果|输出|逻辑|数值)(?!格式|文件|目录|路径|名)|(?:行为|结果|输出|逻辑|数值)(?:必须|应|应该|要|都)?(?:保持)?(?:不变|不能变|一致)", re.I)
_CALL = re.compile(r"\b(?:signatures?|interfaces?|parameters?|arguments?|public API|API)\b|签名|接口|参数", re.I)
_TESTS = re.compile(r"\s*(?:(?:any|the|existing|our|current|of|those|these)\s+)*(?:unit\s+|regression\s+)?tests?(?:\s+(?:files?|cases?|suite|code))?(?=[\s.,;:!)]*$)"
                    r"|(?:[\s的]|现有|已有|任何|单元)*测试(?:代码|文件|用例)?(?=[\s。，；！.,;!]*$)", re.I)
_VALUE = re.compile(r"(?:\b(?:to|be|as|at|than|is)\s+|(?<![<>!=])=\s*|(?:改为|改成|设为|设成|调到|提高到|降低到|降到|增加到|减少到|等于|为|成)\s*)`?(?P<number>\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)(?P<percent>\s?%)?`?(?![./:-]*\w)"
                    # in another unit the code may have another number
                    r"(?!\s*(?:min|hour|sec|ms\b|day|week|month|year|[kmgt]i?b\b|million|thousand|times|分钟|秒|小时|天|周|月|年|倍|[百千万亿]))", re.I)
_ASKED = re.compile(r"\b(?:set|chang\w*|rais\w*|lower\w*|increas\w*|decreas\w*|reduc\w*|use|make|default\w*)\b|改|设|调|提高|降低|增加到|减少到|默认", re.I)
_PARTS = re.compile(r"(?<=[,;，；])\s*|(?<!\s)\s+(?=\b(?:but|while)\b|\band (?:do not|don|never|keep|leave|must not)\b)|(?=但是?)", re.I)
_ABOUT_IT = re.compile(r"\b(?:it|its|this|that|these|those|them|they|both)\b|它|这|其", re.I)
_ZH = re.compile(r"[\u4e00-\u9fff]")
_LOG = re.compile(r"^\s*(?:Traceback \(|File \"|>|\$ |\w*(?:Error|Exception|Warning): )")
# "don't change any code yet": what follows must end there, or it is about a part
_NOTHING = re.compile(r"\b(?P<not>do not|don[’']?t|never|must not|should not)\s+(?:yet\s+)?(?:actually\s+)?(?:chang|modify|edit|touch|alter|writ|mak|implement)(?:e|ing)?\s+"
                      r"(?:(?:any|the|my|our|single|a)\s+)*(?:(?P<code>code|source(?: code)?|implementation)|files?|anything|changes?|edits?)(?: changes?)?"
                      r"(?:\s+(?:yet|for now|now|right now|at this (?:point|stage)|before I \w+))?(?:\s+(?:at all|please|here))?"
                      r"|(?:先|暂时|现在)?(?P<zh>请勿|切勿|不要|不得|不许|禁止|别|勿)先?(?:去|直接|擅自)?(?:修改|改动|更改|改|动|碰|写|编辑)(?:任何|我的|现有的?|一行)*"
                      r"(?:(?P<codezh>代码|源码|程序)|文件|东西)吧?", re.I)
_WORK = re.compile(r"\b(?:write|implement|build|move|apply|patch|repair|go ahead|proceed|commit)\b|写|做|移动|继续|开始|改|修", re.I)
_EXPLAIN = re.compile(r"^(?:please )?(?:tell|explain|find out|show|describe|discuss|analy[sz]e|how (?:would|do))\b|^(?:请)?(?:分析|解释|告诉|说说|看看)", re.I)
_SUBJECT = re.compile(r"^(?:on|in|for|during|at|under|before|after|once|while|as|the|it|they|i)\b|"
                      r"\b(?:says?|said|wrote|told|should|must|dry.run|mode|runtime)\b|"
                      r"^(?:只?在|对|当)|(?:时候|之前|之后|时|后|模式|说过?|要求是|程序|脚本|工具|用户|运行|启动|预览)", re.I)
# A qualification can be in another sentence, even after a full stop in a quotation.
_QUALIFIED = re.compile(r'[“”「」"]|\b(?:except|unless|apart from|other than|save for|after all|scratch that|ignore (?:that|the|my)|'
                        r'changed my mind|second thought|yesterday|go ahead|proceed|go for it|never ?mind|quote|permission|allowed|'
                        r'(?:you|we) (?:can|may)|(?:ok|fine|free) to|(?<!how )(?:can|could|would) you (?:also )?(?:fix|edit|change|patch|update))\b'
                        r'|除外|除了|例外|除非|算了|收回|作废|忽略|说错|不对|还是改|也行|(?<!不)(?:允许|可以|能改)|只(?:改|加)|能不能|改主意', re.I)
_NARROWER = re.compile(r"[.,;!?，。；！\n]\s*(?:but )?(?:just|only|actually|wait)\b", re.I)
BEHAVIOUR = ("value", "condition", "guard", "effect", "random", "hidden-error", "import-swapped")
NEEDS = ("requirements", "pyproject.toml", "setup.cfg", "setup.py", "environment.yml", "environment.yaml", "Pipfile")
_CODE_FILE = (".py", ".pyi")
LONGEST, MOST = 4096, 131072                                      # characters of a line, and of a task


def check(text, result, before, after, scan):
    """Findings about a change, given the words of the task it was made for."""
    # a condition or an example must not be cut in half: a text of this size is not a task but a log
    longest = max((len(line), -at) for at, line in enumerate(text.split("\n"), 1))
    if len(text) > MOST or longest[0] > LONGEST:
        return [{"level": "unseen", "kind": "asked-unread", "file": None, "line": None, "function": None, "task": {"line": None if len(text) > MOST else -longest[1]},
                 "text": "the task is too long to be read by rule: give the part that says what to do"}]
    text = re.sub(r"[ \t]{2,}", " ", re.sub(r"\*\*(?=\S)|(?<=\S)\*\*", "", text))
    return _Task(re.sub(r"`{4,}", "```", text), result, before, after, scan).findings()


class _Task:
    def __init__(self, text, result, before, after, scan):
        self.text, self.result, self.after, self.scan = text, result, after, scan
        self.known = _Known(before, after)
        self.touched = _touched(result)[0]
        self.changed = [f for f in result["functions"] if f["behaviour"] or f["change"] in ("moved", "removed")]
        self.found, self.seen = [], set()
        self.named, self.asked, self.kept = {}, {}, set()
        self.only = None
        self.open = False                                         # it also asks for something that has no name here
        self.none, self.work = None, False                        # it says to change nothing; it asks for a change
        self.qualified = bool(_QUALIFIED.search(text))
        for verb in (*_KEEP, _NOTHING, _STAY, _NEW_LIBRARY):
            order = verb.search(text)
            if order and _NARROWER.search(text, order.end()):
                self.qualified = True
                break

    def say(self, level, kind, told_at, words, at=None, **more):
        """``at``: the changed function (or the finding) the words are about."""
        if words in self.seen:
            return
        self.seen.add(words)
        at = at or {}
        self.found.append(dict({"level": level, "kind": kind, "text": words, "file": at.get("file"), "line": at.get("line"),
                                "function": at.get("key"), "task": {"line": told_at}}, **more))

    def findings(self):
        lines = self.text.split("\n")
        other, context = None, False
        for line, sentence in sentences(self.text):
            if sentence.endswith(("?", "？")) or _LOG.match(lines[line - 1]):
                continue
            # An exception on either side of a comma can qualify the whole instruction.
            if sentence.endswith((":", "：")) or sentence.startswith("#"):
                context = bool(_CONTEXT.search(sentence)) or (sentence.endswith((":", "：")) and not _TO_THE_READER.fullmatch(sentence))
            if context or _CONTEXT.search(sentence):
                self.open = True
                continue
            soft = bool(_SOFT.search(sentence))
            maybe = bool(_MAYBE.search(sentence))
            parts = _PARTS.split(sentence)
            if len(parts) > 1 and re.search(r"\b(?:must|should|can|may)\b", parts[0], re.I) and parts[1].lower().startswith("and "):
                continue                                          # the same subject may govern both verbs
            if len(parts) > 1 and "," in sentence:
                verb = _KEEP[0].search(sentence) or _ADD.search(sentence)
                if verb and re.search(r",\s*but\b", sentence[verb.end():], re.I):
                    continue
                if verb and _direct(sentence, verb) and _things(sentence, verb.end(), _places(sentence, self.known))[1]:
                    parts = [sentence]                            # a list of names under one verb
            # Splitting off a subordinate clause can turn a program's job into an order.
            if len(parts) > 1 and _SUBJECT.search(parts[0]) and not _NOTHING.match(parts[0]):
                soft = True
            for part in parts:
                if part:
                    if _ELSE.search(part):
                        other = other or line
                    self._part(part, line, soft, maybe)
            self.open = self.open or not (_places(sentence, self.known) or _ABOUT_IT.search(sentence) or len(sentence.split()) < 4 and not _ZH.search(sentence))
        if other and not self.only:
            self.only = (other, list(self.named))
        if self.qualified or self.kept.intersection(self.asked):
            for finding in self.found:
                if finding["kind"] == "asked-not-to":
                    finding["level"] = "look"
        for name in self.kept:
            self.named.pop(name, None)
            self.asked.pop(name, None)
        self._nothing()
        near = self._near(self.named)
        self._idle(near)
        self._beyond(near)
        return self.found

    # -- one part of a sentence ---------------------------------------------------------
    def _part(self, part, line, soft, maybe):
        places = _places(part, self.known)
        self._same(part, line, places)
        none = _NOTHING.search(part)
        if none and _direct(part, none) and re.fullmatch(r"[\s.!,;。！，；]*", part[none.end():]):
            self.none = self.none or (line, bool(none.group("code") or none.group("codezh")), soft or maybe)
            return
        self.work = self.work or not _EXPLAIN.match(part) and any(p.search(part) for p in (_ACT, _ADD, _REMOVE, _WORK))
        library = _NEW_LIBRARY.search(part)
        if library and _direct(part, library) and _WORDS_AFTER.fullmatch(part[library.end():]):
            new = [f for f in self.result["findings"] if f["kind"] == "library"]
            if new and not re.search(r"standard library|stdlib|标准库", library.group(), re.I):
                # a first import need not be a new dependency: the project can have listed it before
                lists = {p for p in self.known.old_paths if p.rsplit("/", 1)[-1].startswith(NEEDS)}
                if lists:
                    soft = True                                   # a package can have another name than what is imported
                    if not lists & _files(self.result):
                        new = [f for f in new if "is not named in" in f["text"]]
            if new:
                self.say("look" if soft else "wrong", "asked-not-to", line, "the task says to add no library: %s" % new[0]["text"], new[0])
        if places and _TO_THE_READER.fullmatch(part[:places[0][1]]):
            stays = _STAYS.match(part, places[-1][2])
            if stays and _WORDS_AFTER.fullmatch(part[stays.end():]):
                self._held(part, line, _things(part[:places[-1][2]], places[0][1], places), False, soft)
                return
        keep = _KEEP[0].search(part) or _KEEP[1].search(part)
        if keep:
            if not _direct(part, keep):
                return                                            # e.g. what the program must not do
            gone = bool((keep.groupdict().get("gone") or keep.groupdict().get("gonezh")))
            things = _things(part, keep.end(), places)
            if _TESTS.match(part[keep.end():]):
                self._tests(part, line, gone, soft)
            elif not things[1] and _CALL.search(part[keep.end():]):
                self._signatures(part, line, [n for n, s, _ in places if s >= keep.end()], soft)
            else:
                self._held(part, line, things, gone, soft)
            return
        stay = _STAY.search(part)
        end = stay and re.search(_AS_IT_IS, part[stay.end():], re.I)
        if end:
            if _direct(part, stay) and _WORDS_AFTER.fullmatch(part[stay.end() + end.end():]):
                self._held(part, line, _things(part[:stay.end() + end.start()], stay.end(), places), False, soft)
            return
        for name, _, end in places:
            self.named.setdefault(name, line)
            if _SHOULD.match(part[end:]) and not _STAYS.match(part[end:]):
                self.asked.setdefault(name, line)
        for verb in _ACT.finditer(part):
            for name in _object(part, verb.end(), places) or [_place(part, verb.end(), places)]:
                if name:
                    self.asked.setdefault(name, line)
        only = _ONLY.search(part)
        if only and not _MAYBE.search(part):
            names = _things(part, only.end(), places)[0]
            if names:
                self.only = self.only or (line, [])
                self.only[1].extend(names)
        if not soft and not maybe:
            self._wanted(part, line, places)
            self._values(part, line)

    def _nothing(self):
        """A competing request can narrow or supersede even a temporary prohibition."""
        if not self.none or self.only or self.work or self.qualified:
            return
        line, code, soft = self.none
        hits = [f for f in self.result["functions"] if f["behaviour"] and not f["test"]] if code else self.result["files"]
        if hits and not soft:
            at = hits[0] if code else {"file": hits[0]["path"]}
            self.say("wrong", "asked-not-to", line, "the task says to change no %s, and %s: %s" % (
                "code" if code else "file", "one changed" if len(hits) == 1 else "%d changed" % len(hits),
                _list([f["key"].partition("::")[2] or f["file"] for f in hits] if code else [f["path"] for f in hits])), at)

    def _held(self, part, line, things, gone, soft):
        """What was to stay as it is, and did not."""
        names, plain, inside = things
        if not plain and (soft and _VALUE.search(part) or re.search(r"[’']s (?:public )?name\b|的名称", part, re.I)):
            return
        files = self._paths(inside) if inside else None
        for name in names:
            self.kept.add(name)
            paths = self._paths(name)
            last = name.split(".")[-1]
            # the name alone cannot tell which one is meant: a person can
            several = len(paths) > 1 or any(sum((files is None or p in files) and (n == name or n.endswith("." + name)) for p, n in side.get(last, ())) > 1
                                            for side in (self.known.was, self.known.defined))
            hits = [f for f in self._changes_of(name) if files is None or f["file"] in files]
            if gone and paths:
                if self.known.path(name):
                    continue                                      # a function can go while its file stays
            elif gone:
                hits = [f for f in hits if f["change"] in ("removed", "moved") and last not in self.known.defined]
            if not hits:
                continue
            if plain and not soft and not several:
                parts = [f["key"].partition("::")[2] or "the code outside functions" for f in hits if f.get("key")] if "." in name and self._paths(name) else []
                self.say("wrong", "asked-not-to", line, ("the task says not to remove `%s`, and it is gone" if gone else
                                                         "the task says to leave `%s` as it is, and it changed") % name + (": " + _list(parts) if parts and not gone else ""), hits[0])
            else:
                self.say("look", "asked-not-to", line, "the task says “%s”, and `%s` changed" % (_quote(part), name), hits[0])

    def _changes_of(self, name):
        paths = self._paths(name)
        if "." in name and paths:
            hits = [f for f in self.changed if {f["file"], (f.get("from") or "").partition("::")[0]} & paths]
            # a Python file of which only words changed is as it was
            return hits or [{"file": f["path"], "change": f["status"]} for f in self.result["files"]
                            if {f["path"], f.get("from")} & paths and (not f["path"].endswith(_CODE_FILE) or f["status"] != "changed")]
        last, out = name.split("."), []
        home = {p for side in (self.known.was, self.known.defined) for p, _ in side.get(last[-1], ())}
        for f in self.changed:
            for key in (f["key"], f.get("from") or ""):
                own = re.sub(r"#\d+", "", key.partition("::")[2]).split(".")
                if own[-len(last):] == last or (len(last) == 1 and name in own):
                    out.append(f)
                    break
            else:                                                 # a value set outside functions
                if "::" not in f["key"] and f["file"] in home and any(re.match(r"%s\s*(?::[^=]+)?=(?!=)" % re.escape(name), s[side] or "") for s in f["steps"] for side in ("before", "after")):
                    out.append(f)
        return out

    def _tests(self, part, line, gone, soft):
        weaker = [f for f in self.result["functions"] if f["test"] and (f["change"] == "removed" or not gone and f["change"] == "changed" and f["behaviour"])]
        if weaker:
            self.say("look" if soft else "wrong", "asked-not-to", line, "the task says to %s, and %s: %s" % (
                "keep the tests" if gone else "leave the tests alone", "one is gone" if gone and len(weaker) == 1 else "%d are gone" % len(weaker) if gone else
                "one changed" if len(weaker) == 1 else "%d changed" % len(weaker),
                _list([f["key"].partition("::")[2] or f["file"] for f in weaker])), weaker[0])

    def _signatures(self, part, line, names, soft):
        simple = {n.split(".")[-1] for n in names if not self._paths(n)}
        for f in self.changed:
            last = f["key"].split("::")[-1].split(".")[-1]
            if f.get("signature") and not f["test"] and (last in simple if simple else not last.startswith("_")):
                self.say("look", "asked-not-to", line, "the task says “%s”, and `%s` takes other arguments: `(%s)` → `(%s)`" % (
                    _quote(part), last, f["signature"]["before"], f["signature"]["after"]), f)

    def _same(self, part, line, places):
        said = _SAME.search(part)
        if not said:
            return
        keys = {f.get("key") for n, _, _ in places for f in self._changes_of(n)}
        rows = [row for row in (self.result.get("answers") or {}).get("functions") or () if row["state"] == "differs" and (not places or row["key"] in keys)]
        if rows:                                 # of a task that names nothing it is not known what else it asks for
            row = next((row for row in rows if row.get("sure")), rows[0])
            clear = places and not answers.unclear(part, row, self.result["answers"]["functions"])
            self.say("wrong" if clear and row.get("sure") else "look", "asked-same", line, "the task says “%s”. Given the same, `%s` answers otherwise now: %s" % (
                _quote(part), row["key"].partition("::")[2], answers.brief(row)), row)
            return
        against = [f for f in self.result["findings"] if f["kind"] in BEHAVIOUR
                   and (not places or f.get("function") in keys)]
        if against:
            self.say("look", "asked-same", line, "the task says “%s”. Against it: %s" % (_quote(part), "; ".join(_short(f) for f in against[:3])), against[0])

    def _wanted(self, part, line, places):
        """What is to be added has to be there. What is to be taken out should be gone."""
        add, remove = _ADD.search(part), _REMOVE.search(part)
        if add and not remove and _direct(part, add):
            names = _new_things(part, add.end(), places)
            paths = {path for path, _, _ in paths_in(part)}
            for name in names:
                if name.lower().endswith(_CODE_FILE):
                    there = self.known.path(name)
                else:
                    # a name in a script or a document can be what was asked for
                    if name in paths or any(not path.lower().endswith(_CODE_FILE) for path in paths):
                        continue
                    there = self.known.has(name) or self._elsewhere(name)
                if not there:
                    self.say("wrong", "asked-missing", line, "the task says to add `%s`, and it is not there" % name)
        if remove and not add and _direct(part, remove):
            for name in _things(part, remove.end(), places, True)[0]:
                last = name.split(".")[-1]
                if last in self.known.defined and last in self.known.was:
                    self.say("look", "asked-missing", line, "the task says to remove `%s`, and %s still defines it" % (name, sorted(self.known.defined[last])[0][0]))

    def _elsewhere(self, name):
        """Whether a changed file that is not Python has the name, or cannot be read."""
        last = name.split(".")[-1]
        for f in self.result["files"]:
            if not f["path"].endswith(_CODE_FILE) and f["status"] != "removed":
                try:
                    if last in self.after.read(f["path"], 4 * 1024 * 1024).decode("utf-8", "replace"):
                        return True
                except OSError:
                    return True
        return False

    def _values(self, part, line):
        """A value the task gives has to be written somewhere in what is new."""
        if not _ASKED.search(part) or _NO.search(part) or any(not f["path"].endswith(_CODE_FILE) for f in self.result["files"]):
            return
        have = self._numbers()
        for m in _VALUE.finditer(part):
            value = float(m.group("number"))
            same = {value, value / 100} if m.group("percent") else {value}
            if value in (0, 1) or not have or any(abs(a - b) <= 1e-9 * max(1.0, abs(a)) for a in same for b in have):
                continue                                          # none and one can be written without a number
            self.say("look", "asked-value", line, "the task says “%s”, and no %s is in what was written" % (_quote(part), m.group("number") + (m.group("percent") or "").strip()))

    def _numbers(self):
        new = []
        for f in self.result["functions"]:
            new.extend(s["after"] or "" for s in f["steps"])
            new.append((f.get("signature") or {}).get("after") or "")
            if f["change"] == "added" and f["file"] in self.after.files():
                new.append(self.after.module(f["file"]).source)
        out = set()
        for text in new:
            for m in re.finditer(r"\d[\d_]*(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
                out.add(float(m.group().replace("_", "")))
                out.update(float(d) for d in re.findall(r"\d+", m.group()))
        return out

    # -- the whole task -----------------------------------------------------------------
    def _paths(self, name):
        return set(self.known.path(name)) | set(self.known.path(name, self.known.old_paths))

    def _there(self, name):
        last = name.split(".")[-1]
        return bool(self._paths(name) or last in self.known.defined or last in self.known.was)

    def _near(self, names):
        """What is directly connected with what the task names."""
        files = {p for name in names for p in self._paths(name)}
        simple = {name.split(".")[-1] for name in names if self._there(name)}
        near = set()
        for key in self.scan.uses:
            if key.split("::")[-1].split(".")[-1] in simple or key.partition("::")[0] in files:
                near.update(self.scan.links(key))
        return near

    def _idle(self, near):
        """What the task says to change, and nothing touches."""
        idle = [name for name in self.asked if self._there(name) and not self._paths(name) & _files(self.result)
                and name.split(".")[-1] not in self.touched]
        if idle and not any(f["key"] in near for f in self.changed if not f["test"]):
            self.say("look", "asked-untouched", self.asked[idle[0]], "the task is about %s, and the change touches neither %s nor anything directly connected with %s" % (
                (_list(["`%s`" % name for name in idle]),) + (("it", "it") if len(idle) == 1 else ("them", "them"))))

    def _beyond(self, near):
        """What changed though the task names other things and this is not directly connected with them."""
        only = self.only
        if self.open and not only:
            return                                                # this can be what was meant there
        names = [n for n in (only[1] if only else self.named) if self._there(n)]
        if not names:
            return
        files = {p for name in names for p in self._paths(name)}
        simple = {name.split(".")[-1] for name in names}
        said = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", self.text.replace("_", " "))}
        told = {f["function"] for f in self.found if f["kind"] == "asked-not-to"}
        out = []
        for f in self.changed:
            if f["key"] in told:
                continue
            keys = [k for k in (f["key"], f.get("from") or "") if k]
            own = {part for key in keys for part in key.partition("::")[2].split(".") if part}
            if f["test"] or own & simple or {key.partition("::")[0] for key in keys} & files or any(self._changes_of(n).count(f) for n in names):
                continue
            words = {w.lower() for name in own for w in re.findall(r"[A-Z]?[a-z]{3,}|[A-Z]{4,}", name) if len(w) >= 4}
            if not only and (f["key"] in near or self.scan.uses.get(f["key"], set()) & simple or words & said or not own):
                continue
            if only and f["change"] == "added" and f["key"] in self._near(names):
                continue                                          # a helper of what was to change
            out.append(f)
        if out:
            self.say("look", "asked-beyond", only[0] if only else None, "%s: %s" % (
                "the task says to change only %s, and this changed too" % _list(["`%s`" % n for n in names]) if only else
                "changed, though the task does not name it and nothing it names is directly connected with it" if len(out) == 1 else
                "these changed, though the task does not name them and nothing it names is directly connected with them",
                _list([f["key"].partition("::")[2] or f["file"] for f in out], 6)), out[0], functions=[f["key"] for f in out])


def _direct(part, verb):
    """An instruction to the reader, including 'make ... without changing ...'."""
    prefix = part[:verb.start()]
    if _TO_THE_READER.fullmatch(prefix):
        return True
    rest = re.sub(r"^(?:(?:I|we)(?: would|[’']d) like you to|(?:can|let)[’']?s?(?: us)?|(?:I|we) (?:want|need) you to)\s+", "", prefix[_TO_THE_READER.match(prefix).end():], flags=re.I)
    return verb.group().lower().startswith("without") and any(p.match(rest) for p in (_ACT, _ADD, _REMOVE))


def _places(part, known):
    """What a part of a sentence names of the project or for it, as (name, start, end)."""
    ours = known.defined.keys() | known.was.keys()
    names = names_in(part, ours)
    names += [(m.group(1), m.start()) for m in re.finditer(r"(?<![\w`./\\-])([A-Za-z_]\w*(?:\.\w+)*)(?=(\(\w*\))?)(?![\w`/\\-])", part)
              # a name that only a program would have needs no backticks
              if ("_" in m.group(1).strip("_") or re.search(r"[a-z][A-Z]", m.group(1)) or m.group(2) or m.group(1).isupper() and len(m.group(1)) > 1)
              and m.group(1).split(".")[-1] in ours]
    out = {(n, s, s + len(n) + (part[s] == "`")) for n, s in names} | {(p, s, s + len(p)) for p, _, s in paths_in(part)}
    return sorted(out, key=lambda x: x[1])


def _things(part, start, places, strict=False):
    """``(names, plain, file)``: what is named after a verb, whether it is named with nothing more to
    it, and the file it is said to be in. ``strict``: only what is named plainly."""
    rest = [p for p in places if start <= p[1] < len(part)]
    if not rest:
        return [], False, None
    before = part[start:rest[0][1]]
    plain = bool(_WORDS_BEFORE.fullmatch(before))
    if not plain and (strict or not _object(part, start, rest)):
        return [], False, None
    inside = None
    if len(rest) > 1 and "." in rest[0][0] and rest[1][1] - rest[0][2] <= 80 and re.fullmatch(
            r"[\s`]*(?:里面|里|中|内)?的?[\s`]*(?:函数|方法|类)?[\s`]*", part[rest[0][2]:rest[1][1]]):
        inside, rest = rest[0][0], rest[1:]                       # `a.py` 里的 `f`
    out, at = [rest[0][0]], rest[0][2]
    for name, begin, end in rest[1:]:
        if begin - at > 80 or not re.fullmatch(r"(?:\([^()]*\))?[\s`,、和与及以跟]*(?:and|or|nor|as well as)?[\s`,、]*(?:the |new )?(?:函数|文件)?[\s`]*", part[at:begin]):
            break
        out.append(name)
        at = end
    tail = re.sub(r"^\([^()]*\)", "", part[at:])
    where = re.match(r"[\s`(]*(?:in|from|of|inside|to)\s+(?:the\s+)?(?:file\s+)?`?((?:[\w.-]+[/\\])*[\w-]+\.pyi?)\b`?", tail)
    if where:
        inside, tail = where.group(1).replace("\\", "/"), tail[where.end():]
    return out, plain and bool(_WORDS_AFTER.fullmatch(tail)), inside


def _new_things(part, start, places):
    """What is to be made: named right after the verb, and not in a sentence about a text."""
    rest = [p for p in places if p[1] >= start]
    if not rest or not _NEW_BEFORE.fullmatch(part[start:rest[0][1]]):
        return []
    names, _, _ = _things("_" * start + part[rest[0][1]:], start, [(n, s - rest[0][1] + start, e - rest[0][1] + start) for n, s, e in rest], True)
    last = [e for n, _, e in rest if n in names][len(names) - 1]
    tail = re.sub(r"^\([^()]*\)", "", part[last:])
    return names if _NEW_AFTER.match(tail) and not _ABOUT_PAPER.search(tail) else []


def _quote(part):
    part = " ".join(part.split()).strip(" ,;，；.。")
    return part if len(part) <= 100 else part[:97] + "…"


def _short(f):
    if f.get("before") and f.get("after") and len(f["before"]) + len(f["after"]) < 90:
        return "`%s` → `%s`" % (f["before"], f["after"])
    return f["text"]


def _list(names, limit=5):
    names = list(dict.fromkeys(names))
    return ", ".join(names[:limit]) + (" and %d more" % (len(names) - limit) if len(names) > limit else "")
