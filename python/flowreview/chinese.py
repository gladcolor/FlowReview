"""The sentences of the quick check in Chinese.

The check says what it found in English: that is what tests, assistants and other programs read.
A person who has the page in Chinese gets the same sentence from this table. A sentence that is not
in it stays English, so a new rule breaks nothing; the tests of the check hold every sentence they
provoke against the table, so that a new one is not forgotten.

In a template ``{a}`` is any text, ``{l}`` and ``{m}`` a list that may end in "and 3 more", ``{n#}`` a
number, ``{a!}`` text that is a sentence or a phrase of the table itself, and ``[a|b]`` one of several
wordings.
"""

from __future__ import annotations

import re

TABLE = [
    ("--from compares with the working folder and cannot be combined with --until", "--from 只能和当前工作目录比较，不能同时指定 --until"),
    ("the stored run has changed since it was selected", "所选的运行记录已更改"),
    # what must fail (problems.py)
    ("nothing defines `{a}`: no import, no assignment, not part of Python", "`{a}` 没有定义：没有导入，没有赋值，也不是 Python 自带的"),
    ("`{a}` is imported from {b}, which does not define it", "从 {b} 导入 `{a}`，但那里没有定义它"),
    ("`{a}` is imported from {b}, and that file is gone: this fails, unless an installed library has the same name", "`{a}` 是从 {b} 导入的，而这个文件已经没有了：除非装了同名的库，否则运行到这里会出错"),
    ("`{a}` is imported from {b}, and that file is called {c} now: this fails, unless an installed library has the same name", "`{a}` 是从 {b} 导入的，而这个文件现在叫 {c}：除非装了同名的库，否则运行到这里会出错"),
    ("`{a}` is imported from {b}, and that file is gone: this fails", "`{a}` 是从 {b} 导入的，而这个文件已经没有了：运行到这里会出错"),
    ("`{a}` is imported from {b}, and that file is called {c} now: this fails", "`{a}` 是从 {b} 导入的，而这个文件现在叫 {c}：运行到这里会出错"),
    ("a repository inside this folder changed and is not read: {a}. Open it by itself to have it checked", "这个文件夹里另有一个仓库改动了，但没有读：{a}。单独打开它才能检查"),
    ("{n#} repositories inside this folder changed and are not read: {a}. Open each by itself to have it checked", "这个文件夹里另有 {n} 个仓库改动了，但没有读：{a}。分别单独打开才能检查"),
    ("the project has no module `{a}` ({b} has no `{c}`)", "项目里没有模块 `{a}`（{b} 下没有 `{c}`）"),
    ("{a} does not define `{b}`", "{a} 里没有定义 `{b}`"),
    ("`{a}` takes no arguments: {b} has no `__init__`", "`{a}` 不接受参数：{b} 没有 `__init__`"),
    ("`{a}` does not fit {b}: {c!}. It takes ({d})", "`{a}` 与 {b} 的定义不符：{c}。它的参数是 ({d})"),
    ("`{a}` does not fit {b}: {c!}. It takes ()", "`{a}` 与 {b} 的定义不符：{c}。它没有参数"),
    ("it has no parameter `{a}`", "没有名为 `{a}` 的参数"),
    ("{n#} values are given by position and it takes none", "按位置给了 {n} 个值，而它一个也不接受"),
    ("{n#} values are given by position and it takes {m#}", "按位置给了 {n} 个值，而它只接受 {m} 个"),
    ("`{a}` is given twice", "`{a}` 给了两次"),
    ("`{a}` takes {n#} value[s|], and {b} gives nothing back", "`{a}` 要接 {n} 个值，但 {b} 什么也没有返回"),
    ("`{a}` takes {n#} value[s|], and {b} gives {m#} back", "`{a}` 要接 {n} 个值，但 {b} 返回 {m} 个"),
    # where values come from and go (dataflow.py)
    ("`{a}` is read here and nothing has set it yet", "这里读了 `{a}`，但在此之前没有任何一步给它赋值"),
    ("`{a}` is read here, and on one way to this step nothing has set it", "这里读了 `{a}`，但有一条路走到这里时它还没有赋值"),
    ("`{a}` is read here, and on one way to this step nothing has set it: the loop in line {n#} may not run once", "这里读了 `{a}`，但它可能还没有赋值：第 {n} 行的循环可能一次也不执行"),
    ("`{a}` is read here, and on one way to this step nothing has set it: the `try` in line {n#} can fail first", "这里读了 `{a}`，但它可能还没有赋值：第 {n} 行的 `try` 可能先出错"),
    ("`{a}` is read here, and on one way to this step nothing has set it: it is set only under the condition in line {n#}", "这里读了 `{a}`，但它可能还没有赋值：只有第 {n} 行的条件成立时才赋值"),
    ("what this new step sets as `{a}` is not read by any step after it", "这个新步骤写入的 `{a}`，后面没有任何一步读它"),
    ("nothing reads this `{a}` any more", "这里算出的 `{a}` 再也没有人用了"),
    ("nothing reads this `{a}` any more: `{b}` takes it from elsewhere now", "这里算出的 `{a}` 再也没有人用了：`{b}` 现在用的是别处来的值"),
    ("nothing reads this `{a}` any more: `{b}` read it before and does not now", "这里算出的 `{a}` 再也没有人用了：`{b}` 以前用它，现在不用了"),
    ("nothing reads this `{a}` any more: the step that read it is gone", "这里算出的 `{a}` 再也没有人用了：原来用它的步骤没有了"),
    ("`{a}` had a part in what `{b}` gives back and has none now", "`{a}` 以前影响 `{b}` 的返回结果，现在不影响了"),
    ("`{a}` had a part in what `{b}` gives back and has none now: nothing reads it", "`{a}` 以前影响 `{b}` 的返回结果，现在没有任何一步读它"),
    ("there is a way through `{a}` that gives nothing back now, and there was none before", "现在有一条路走完 `{a}` 却什么也不返回，以前没有"),
    ("`{a}` gives nothing back now, and {b} uses what it gives", "`{a}` 现在什么也不返回，但 {b} 要用它的返回值"),
    ("nothing writes the key `{a}` any more, and it is still read here", "再也没有哪里写入键 `{a}`，但这里还在读它"),
    ("nothing writes the key `{a}` any more, and it is still read here and in {n#} other place[s|]", "再也没有哪里写入键 `{a}`，但这里和另外 {n} 处还在读它"),
    ("nothing is given for `{a}`", "没有给出 `{a}`"),
    ("`{a}` gives by place, and the order is another one now: what was `{b}` is taken as `{c}`", "`{a}` 按位置传参，而参数顺序已经变了：原来给 `{b}` 的值现在成了 `{c}`"),
    ("Python {v} cannot read the file: {a}. A newer Python may: run this check with the one the project uses", "Python {v} 读不了这个文件：{a}。更新版本的 Python 也许可以：请用项目所用的 Python 来做这个检查"),
    ("Python {v} cannot read the file: {a}", "Python {v} 读不了这个文件：{a}"),
    ("Python refuses the file: {a}", "Python 拒绝这个文件：{a}"),
    # what the change did (changecheck.py)
    ("{a} could not be read as Python before, so what changed in it is not told", "{a} 的旧版本不能按 Python 读取，所以说不出其中改了什么"),
    ("neither version could be compared as Python", "两个版本都不能按 Python 来对比"),
    ("the old name `{a}` still occurs in a string", "字符串里还有旧名字 `{a}`"),
    ("what `{a}` does is decided when it runs", "`{a}` 做什么要到运行时才决定"),
    ("every error is caught here and not raised again: `{a}`", "这里捕获了所有错误，而且不再抛出：`{a}`"),
    ("errors are dropped here: `{a}`", "错误在这里被丢弃：`{a}`"),
    ("warnings are switched off: `{a}`", "警告被关掉了：`{a}`"),
    ("what cannot be read is dropped without a word: `{a}`", "读不了的内容被不声不响地丢掉：`{a}`"),
    ("a path of one computer is written into the code: {a}", "代码里写死了某一台电脑上的路径：{a}"),
    ("starts another program: `{a}`", "启动另一个程序：`{a}`"),
    ("deletes: `{a}`", "删除：`{a}`"),
    ("writes: `{a}`", "写入：`{a}`"),
    ("writes a file: `{a}`", "写文件：`{a}`"),
    ("uses the network: `{a}`", "使用网络：`{a}`"),
    ("reads the environment: `{a}`", "读取环境变量：`{a}`"),
    ("numbers drawn at random: `{a}`", "随机取数：`{a}`"),
    ("a check that stopped the program is gone: `{a}`", "一处会让程序停下的检查没有了：`{a}`"),
    ("the condition has another value: {l}", "条件里的值变了：{l}"),
    ("the condition is another one", "条件变了"),
    ("another value: {l}", "值变了：{l}"),
    ("another default: {a}", "默认值变了：{a}"),
    ("it takes other arguments", "参数变了"),
    ("it has other bases", "父类变了"),
    ("this never runs, it comes after `a return, raise, break or continue`", "这一句永远执行不到，它前面已经 return、raise、break 或 continue 了"),
    ("`{a}` stands in for a function: {b!}", "`{a}` 只是个占位的函数：{b}"),
    ("it does nothing", "什么也不做"),
    ("it only raises {a}", "只会抛出 {a}"),
    ("it returns `{a}` whatever it is given", "不管给什么都返回 `{a}`"),
    ("it returns `{a}` whatever there is, and had {n#} step[s|] before", "不管怎样都返回 `{a}`，而它原来有 {n} 个步骤"),
    ("`{a}` is accepted and nothing reads it", "接收了 `{a}`，但没有任何地方用到"),
    ("`{a}` is worked out and nothing reads it", "算出了 `{a}`，但没有任何地方用到"),
    ("the name `{a}` was taken: it is defined at line {n} too, and this definition replaces that one", "`{a}` 这个名字已经用过：第 {n} 行也有定义，这里的定义会顶替它"),
    ("a test called `{a}` is defined at line {n} too: only this one is run", "第 {n} 行也有一个叫 `{a}` 的测试：只有这一个会运行"),
    ("`{a}` is new and nothing in the project uses it", "`{a}` 是新加的，但项目里没有地方用到"),
    ("the test `{a}` is gone", "测试 `{a}` 被删掉了"),
    ("the new test `{a}` checks nothing by itself", "新测试 `{a}` 自己什么也没有检查"),
    ("it is skipped now: `{a}`", "现在会被跳过：`{a}`"),
    ("it checks less: {n#} of {m#} checks are left", "检查变少了：原来 {m} 项，现在剩 {n} 项"),
    ("what it checks can fail without a word: the check is inside a `try` whose `except` drops the error", "检查失败了也不会有声音：它在 `try` 里面，而 `except` 把错误丢掉了"),
    ("what it runs can fail without a word: every error is caught there and not raised again", "运行出错了也不会有声音：那里捕获了所有错误，而且不再抛出"),
    ("it expects something else", "期望的结果变了"),
    ("a remark says this is not finished: “{a}”", "注释里说这里还没有写完：“{a}”"),
    ("`{a}` is another thing now", "`{a}` 现在指的是另一个东西"),
    ("`{a}` was not used in this project before, and it is not named in {b}", "项目以前没有用过 `{a}`，{b} 里也没有列出它"),
    ("`{a}` was not used in this project before", "项目以前没有用过 `{a}`"),
    # tests and runs
    ("{n#} test[s|] of {m#} fail[s|] on this code and passed before the change: {l}", "{m} 个测试中有 {n} 个在这份代码上失败，而改动之前是通过的：{l}"),
    ("{n#} test[s|] of {m#} fail[s|] on this code; {k#} passed before the change: {l}", "{m} 个测试中有 {n} 个在这份代码上失败，其中 {k} 个在改动之前是通过的：{l}"),
    ("{n#} test[s|] of {m#} fail[s|] on this code, and failed in the same way before the change: {l}", "{m} 个测试中有 {n} 个在这份代码上失败，改动之前也同样失败：{l}"),
    ("the test {a} fails on this code, and failed in another way before the change", "测试 {a} 在这份代码上失败，改动之前也失败，只是报的错不同"),
    ("{n#} test[s|] of {m#} failed in one run on this code and passed when only the files with a failure were run again: {l}",
     "{m} 个测试中有 {n} 个在这份代码上有一次失败，但只重跑有失败的测试文件时又通过了：{l}"),
    ("{n#} more test[s|] of {m#} fail[s|] on this code, and failed in another way before the change: {l}", "{m} 个测试中还有 {n} 个在这份代码上失败，改动之前也失败，只是报的错不同：{l}"),
    ("{n#} test[s|] of {m#} fail[s|] on this code, and failed in another way before the change: {l}", "{m} 个测试中有 {n} 个在这份代码上失败，改动之前也失败，只是报的错不同：{l}"),
    ("{n#} test[s|] of {m#} fail[s|] on this code: {l}", "{m} 个测试中有 {n} 个在这份代码上失败：{l}"),
    ("the tests did not run to their end: pytest ended with {n#}; what it printed says why", "测试没有跑完：pytest 以 {n} 结束，原因见它输出的内容"),
    ("the tests did not run to their end: {a}", "测试没有跑完：{a}"),
    ("{n#} test[s|] or test file[s|] could not start: {p}, in which they were run, has no module `{a}`", "{n} 个测试或测试文件没能启动：运行它们的 {p} 里没有模块 `{a}`"),
    ("{r} found no test in {l} ({p} has no pytest)", "{r} 在 {l} 里没有找到测试（{p} 没有装 pytest）"),
    ("{r} found no test in {l}", "{r} 在 {l} 里没有找到测试"),
    ("{n#} test[s|] started Python programs, which are not followed: what is said not to have run may have run there",
     "有 {n} 个测试启动了别的 Python 程序，那里执行了什么没有记录：说没有执行到的步骤，可能在那里执行过"),
    ("{n#} test[s|] took the noting of executed lines away (a debugger, a trace function of its own): what is said not to have run may have run there",
     "有 {n} 个测试占用了记录执行行的功能（调试器，或它自己的跟踪函数）：说没有执行到的步骤，可能在那里执行过"),
    ("the {k!} “{a}” fails on this code", "{k}“{a}”在这份代码上不通过"),
    ("check", "检查"), ("rule", "规则"), ("scenario", "场景"),
    ("the tests pass, but they are not the tests they were: {w}. What they show of the change is for a person to say", "测试通过了，但已经不是原来的测试：{w}。它们能说明什么，要由人来判断"),
    ("no test and no kept run executed it", "没有测试、也没有保留的运行执行过它"),
    ("the tests passed without executing `{a}`, and one more changed step", "测试通过了，但没有执行到 `{a}`，另有 1 个改动的步骤也没有"),
    ("the tests passed without executing `{a}`, and {n#} more changed steps", "测试通过了，但没有执行到 `{a}`，另有 {n} 个改动的步骤也没有"),
    ("the tests passed without executing `{a}`", "测试通过了，但没有执行到 `{a}`"),
    ("a kept run went through it on this code without executing `{a}`, and one more changed step", "这份代码的运行经过了它，但没有执行到 `{a}`，另有 1 个改动的步骤也没有"),
    ("a kept run went through it on this code without executing `{a}`, and {n#} more changed steps", "这份代码的运行经过了它，但没有执行到 `{a}`，另有 {n} 个改动的步骤也没有"),
    ("a kept run went through it on this code without executing `{a}`", "这份代码的运行经过了它，但没有执行到 `{a}`"),
    ("{n#} file[s|] [is|are] gone; that nothing needs [it|them] any more is shown only when all tests are run: {l}", "删掉了 {n} 个文件；是不是真的没有地方再用到，要运行全部测试才知道：{l}"),
    ("{n#} function[s|] [is|are] gone; that nothing needs [it|them] any more is shown only when all tests are run: {l}", "删掉了 {n} 个函数；是不是真的没有地方再用到，要运行全部测试才知道：{l}"),
    ("{n#} definition[s|] [is|are] gone; that nothing needs [it|them] any more is shown only when all tests are run: {l}", "删掉了 {n} 个定义；是不是真的没有地方再用到，要运行全部测试才知道：{l}"),
    ("no test and no kept run loaded [this file|these {n#} files], where the imports or the order of the definitions changed: {l}", "导入或定义的顺序变了，但没有测试、也没有保留的运行加载过：{l}"),
    ("no test and no kept run shows [it|these {n#}] on this code: {l}", "没有测试、也没有保留的运行在这份代码上执行过：{l}"),
    ("no kept run shows [it|these {n#}] on this code: {l}", "没有保留的运行在这份代码上执行过：{l}"),
    ("{n#} file[s|] that [is|are] not Python changed and [is|are] not read: {l}", "有 {n} 个不是 Python 的文件变了，这里没有读：{l}"),
    ("{n#} Python file[s|] changed in folders that are not read as part of the project: {l}", "有 {n} 个 Python 文件变了，但所在的文件夹不算项目的一部分，没有读：{l}"),
    ("the project has more than {n#} Python files; the rest was not read", "项目的 Python 文件超过 {n} 个，其余的没有读"),
    ("{n#} Python file[s|] changed and could not be read, since a check does not fetch what is only in the cloud: {l}", "有 {n} 个 Python 文件变了但没能读：内容只在云端，检查时不会去下载：{l}"),
    ("in cell {n#}, line {m#}: {c!}", "第 {n} 个单元格第 {m} 行：{c}"),
    ("{n#} notebook[s|] could use what changed and [was|were] not read, being too large or only in the cloud: {l}", "有 {n} 个笔记本可能用到改动的部分，但没有读：太大，或者内容只在云端：{l}"),
    ("{n#} other Python file[s|] could use what changed and [was|were] not read, since a check does not fetch what is only in the cloud: {l}", "另有 {n} 个 Python 文件可能用到改动的部分，但没有读：内容只在云端，检查时不会去下载：{l}"),
    # what was said about it (reportcheck.py)
    ("the report says it added `{a}`, and there is no such file", "报告说新增了 `{a}`，但没有这个文件"),
    ("the report says it changed `{a}`, and there is no such file", "报告说修改了 `{a}`，但没有这个文件"),
    ("the report names `{a}`, and there is no such file", "报告提到 `{a}`，但没有这个文件"),
    ("the report says it removed `{a}`, and it is there", "报告说删除了 `{a}`，但它还在"),
    ("the report points to {a}, and the file has {n#} lines", "报告指向 {a}，但这个文件只有 {n} 行"),
    ("the report says it added `{a}`, and that file is not part of the change", "报告说新增了 `{a}`，但这次改动里没有这个文件"),
    ("the report says it changed `{a}`, and that file is not part of the change", "报告说修改了 `{a}`，但这次改动里没有这个文件"),
    ("the report says it added `{a}`, and nothing in the project is called that", "报告说新增了 `{a}`，但项目里没有叫这个名字的东西"),
    ("the report says it changed `{a}`, and nothing in the project is called that", "报告说修改了 `{a}`，但项目里没有叫这个名字的东西"),
    ("the report names `{a}`, and nothing in the project is called that", "报告提到 `{a}`，但项目里没有叫这个名字的东西"),
    ("the report says it removed `{a}`, and it is still defined in {b}", "报告说删除了 `{a}`，但 {b} 里还定义着它"),
    ("the report says it added `{a}`, and nothing in the change touches it", "报告说新增了 `{a}`，但这次改动没有碰到它"),
    ("the report says it changed `{a}`, and nothing in the change touches it", "报告说修改了 `{a}`，但这次改动没有碰到它"),
    ("{a} is named. Check the change in {l}", "报告提到了 {a}，请核对其中的改动：{l}"),
    ("{a} changed and nothing in the report names it: {l}", "{a} 变了，但报告里没有提到它：{l}"),
    ("the report gives `{a}` as {b}, which it was before the change; the run on this code gave {c}", "报告说 `{a}` 是 {b}，那是改动之前的值；这份代码运行的结果是 {c}"),
    ("the report gives `{a}` as {b}, and the run on this code gave {c}", "报告说 `{a}` 是 {b}，而这份代码运行的结果是 {c}"),
    ("{a} is not in what the run on this code gave: “{b}”", "这份代码的运行结果里没有 {a}：“{b}”"),
    # what the runs showed (outcome.py)
    ("the call that went through before the change stops now: {a}", "改动之前能跑完的调用，现在中途停下了：{a}"),
    ("the test `{a}` passes on the version before the change and fails now: {b}", "测试 `{a}` 在改动前的版本上能通过，现在不通过：{b}"),
    ("the test `{a}` fails on this code, and in the same way on the version before the change: {b}", "测试 `{a}` 在这份代码上不通过，在改动前的版本上也以同样的方式不通过：{b}"),
    ("the test `{a}` fails on this code, and in another way on the version before the change: {b}", "测试 `{a}` 在这份代码上不通过，在改动前的版本上也不通过，但原因不同：{b}"),
    ("the test `{a}` fails on this code: {b}", "测试 `{a}` 在这份代码上不通过：{b}"),
    ("the same call has no value any more for {l}", "同样的调用，现在得不到值了：{l}"),
    ("the same call gives nothing back any more: {a}", "同样的调用，现在什么也没有返回：{a}"),
    ("tests were changed so that they check less or expect something else, and the report does not speak of tests", "测试被改得检查更少，或期望的结果变了，而报告没有提到测试"),
    ("the report says that tests pass, and the project has no tests", "报告说测试通过，但项目里没有测试"),
    ("the report says that tests pass, and {n#} of them fail[s|] on this code: {l}", "报告说测试通过，但有 {n} 个在这份代码上失败：{l}"),
    ("the report says that tests pass; {n#} of them failed in one run on this code and passed in another: {l}", "报告说测试通过；其中 {n} 个在这份代码上一次失败、一次通过：{l}"),
    ("the report says that tests pass; those that reach the change do ({n#}), the others were not run", "报告说测试通过；能触及这次改动的测试确实通过了（{n} 个），其余的没有运行"),
    ("the report says that tests pass; those that could start do ({n#}), the others were not run", "报告说测试通过；能启动的测试确实通过了（{n} 个），其余的没有运行"),
    ("the report says that {n#} tests pass; when all were run here, {m#} did", "报告说有 {n} 个测试通过；在这里全部运行后，通过的是 {m} 个"),
    ("the report says that tests pass; nothing here shows it: “{a}”", "报告说测试通过，这里没有证据：“{a}”"),
    ("the report says that a failing test failed before, or has nothing to do with the change; {l} passed on the version before it", "报告说失败的测试原来就失败，或者与这次改动无关；但 {l} 在改动之前是通过的"),
    ("the report says that the behaviour stays the same: “{a}”. The same call gives something else now: {l}", "报告说行为没有变：“{a}”。但同样的调用，结果变了：{l}"),
    ("the report says that the behaviour stays the same: “{a}”. Given the same, `{b}` answers otherwise now: {c}", "报告说行为没有变：“{a}”。但输入相同，`{b}` 的结果变了：{c}"),
    ("given the same, it answers otherwise than before the change in {n#} of {m#} calls of the tests: {a}", "输入相同，结果和改动前不同（测试里的 {m} 次调用中有 {n} 次）：{a}"),
    ("it reads `{b}`, which is another value now; given the same, it answers otherwise than before the change in {n#} of {m#} calls of the tests: {a}", "它读取的 `{b}` 换了值；输入相同，结果和改动前不同（测试里的 {m} 次调用中有 {n} 次）：{a}"),
    ("given the same, one more function answers otherwise too: {l}. It calls what is named above", "输入相同，还有 1 个函数的结果也变了：{l}。它调用了上面说的函数"),
    ("given the same, {n#} more functions answer otherwise too: {l}. They call what is named above", "输入相同，还有 {n} 个函数的结果也变了：{l}。它们调用了上面说的函数"),
    ("given the same, {n#} more functions answer otherwise too: {l}. There are more than are told one by one", "输入相同，还有 {n} 个函数的结果也变了：{l}。数量太多，没有逐个列出"),
    ("given the same, one more function answers otherwise too: {l}. There are more than are told one by one", "输入相同，还有 1 个函数的结果也变了：{l}。数量太多，没有逐个列出"),
    ("the report says that the behaviour stays the same; nothing here shows it: “{a}”", "报告说行为没有变，但这里没有任何证据：“{a}”"),
    ("the report says that the behaviour stays the same: “{a}”. Against it: {t!}", "报告说行为没有变：“{a}”。与此不符的有：{t}"),
    ("the report gives numbers without files to check them against", "报告里有数字，但没有指明用哪些文件来核对"),
    ("none of the files to look the numbers up in could be read", "用来核对数字的文件一个也读不了"),
    ("{a} is not in the file read: “{b}”", "读过的文件里没有 {a}：“{b}”"),
    ("{a} is in none of the {n#} files read: “{b}”", "读过的 {n} 个文件里都没有 {a}：“{b}”"),
    ("{n#} number[s|] in it [was|were] not looked up: name the files the results are in", "其中的 {n} 个数字没有核对：请指明结果在哪些文件里"),
    # the words of the summary
    ("Nothing changed.", "没有任何改动。"),
    ("Nothing is changed that is not committed.", "没有尚未提交的改动。"),
    ("What is committed already was not looked at.", "已经提交的改动没有查看。"),
    ("Nothing changed in the project.", "项目没有任何改动。"),
    ("{n#} thing[s|] to look at.", "有 {n} 处要看。"),
    ("{n#} thing[s|] failed the check.", "{n} 处没有通过检查。"),
    ("{n#} function[s|] or part[s|] of [a file|files] changed.", "改了 {n} 个函数或文件中的部分。"),
    ("{n#} place[s|] [is|are] worth a look.", "{n} 处值得看一眼。"),
    ("It is the same program: only words, layout or names changed.", "程序还是原来的程序：只改了文字、排版或名字。"),
    ("The program is the same; tests changed.", "程序没有变；改的是测试。"),
    ("Every changed step was seen to run on this code, and nothing speaks against it.", "每个改动的步骤都在这份代码上执行过，没有发现问题。"),
    ("{n#} of the tests that passed [was|were] written or edited with the change.", "通过的测试中有 {n} 个是随这次改动写的或改的。"),
    ("The same call gives something else than before the change: {l}.", "同样的调用，结果和改动前不同：{l}。"),
    ("The same call gives the same as before the change.", "同样的调用，结果和改动前完全相同。"),
    ("The same call gives the same as before the change, but for what differs each time it is run.", "同样的调用，结果和改动前相同，除了每次运行本来就不同的部分。"),
    ("Given the same, {n#} of {m#} compared function[s|] answer[s|] otherwise than before the change: {l}.", "输入相同，能比较的 {m} 个函数中有 {n} 个结果和改动前不同：{l}。"),
    ("Given the same in {n#} call[s|] of the tests, {m#} changed function[s|] answer[s|] as before the change.", "测试里 {n} 次调用的输入相同，改动过的 {m} 个函数结果都和改动前一样。"),
    ("{n#} more could not be compared.", "另有 {n} 次无法比较。"),
    ("Every changed step was seen to run on this code ({n#} test[s|] passed), and nothing speaks against it.", "每个改动的步骤都在这份代码上执行过（{n} 个测试通过），没有发现问题。"),
    ("Every changed step was seen to run on this code.", "每个改动的步骤都在这份代码上执行过。"),
    ("Every changed step was seen to run on this code ({n#} test[s|] passed).", "每个改动的步骤都在这份代码上执行过（{n} 个测试通过）。"),
    ("Reading could not establish whether the program is the same.", "光读代码无法确定程序是否还是原来的程序。"),
    ("{n#} test[s|] pass[es|] on this code, and every changed step was seen to run.", "有 {n} 个测试在这份代码上通过，改动的每个步骤都执行过。"),
    ("What is still open stands under “Not seen”.", "还没有弄清的见“未见证据”。"),
    ("{n#} of {m#} changed step[s|] [were|was] seen to run (see “Not seen”).", "改动的 {m} 个步骤里，执行过 {n} 个（其余见“未见证据”）。"),
    ("{n#} test[s|] pass[es|] on this code.", "有 {n} 个测试在这份代码上通过。"),
    ("{n#} other[s|] failed before the change and fail[s|] in another way now: what that shows of it is for a person to say.",
     "另有 {n} 个测试改动之前就失败，现在仍然失败，只是报的错不同：这能说明什么，要由人来判断。"),
    ("{n#} test[s|] failed in one run on this code and passed in another: that settles nothing.", "有 {n} 个测试在这份代码上一次失败、一次通过：这说明不了什么。"),
    ("{n#} test[s|] pass[es|] on this code, which does not show everything that changed (see “Not seen”).", "有 {n} 个测试在这份代码上通过，但没有覆盖全部改动（见“未见证据”）。"),
    ("Nothing wrong was found by reading; whether it does what it should is not shown.", "读代码没有发现错误；它做得对不对，还没有证据。"),
    ("Nothing in it speaks against the project.", "报告与项目没有不符之处。"),
    ("Nothing in it speaks against the project or the files it was held against.", "报告与项目以及用来核对的文件都没有不符之处。"),
    ("{n#} thing[s|] [is|are] not so, {m#} to look at, {k#} thing[s|] not shown.", "{n} 处与事实不符，{m} 处要看，{k} 处没有证据。"),
    # what was asked for (taskcheck.py)
    ("the task says not to remove `{a}`, and it is gone", "任务要求不要删除 `{a}`，但它没有了"),
    ("the task says to leave `{a}` as it is, and it changed: {l}", "任务要求 `{a}` 保持原样，但它变了：{l}"),
    ("the task says to leave `{a}` as it is, and it changed", "任务要求 `{a}` 保持原样，但它变了"),
    ("the task says to change no code, and one changed: {l}", "任务要求不改代码，但有 1 处变了：{l}"),
    ("the task says to change no code, and {n#} changed: {l}", "任务要求不改代码，但有 {n} 处变了：{l}"),
    ("the task says to change no file, and one changed: {l}", "任务要求不改文件，但有 1 个变了：{l}"),
    ("the task says to change no file, and {n#} changed: {l}", "任务要求不改文件，但有 {n} 个变了：{l}"),
    ("the task says to add no library: {a!}", "任务要求不要增加新的库：{a}"),
    ("the task says to leave the tests alone, and one changed: {l}", "任务要求不要动测试，但有 1 个变了：{l}"),
    ("the task says to leave the tests alone, and {n#} changed: {l}", "任务要求不要动测试，但有 {n} 个变了：{l}"),
    ("the task says to keep the tests, and one is gone: {l}", "任务要求保留测试，但少了 1 个：{l}"),
    ("the task says to keep the tests, and {n#} are gone: {l}", "任务要求保留测试，但少了 {n} 个：{l}"),
    ("the task says “{a}”, and `{b}` takes other arguments: `{c}`", "任务里说“{a}”，而 `{b}` 的参数变了：`{c}`"),
    ("the task says “{a}”, and `{b}` changed", "任务里说“{a}”，而 `{b}` 变了"),
    ("the task says “{a}”. Given the same, `{b}` answers otherwise now: {c}", "任务里说“{a}”。但输入相同，`{b}` 的结果变了：{c}"),
    ("the task says “{a}”. Against it: {t!}", "任务里说“{a}”。与此不符的有：{t}"),
    ("the task says “{a}”, and no {b} is in what was written", "任务里说“{a}”，而写下的代码里没有 {b}"),
    ("the task says to add `{a}`, and it is not there", "任务要求新增 `{a}`，但没有找到"),
    ("the task says to remove `{a}`, and {b} still defines it", "任务要求删除 `{a}`，但 {b} 里还定义着它"),
    ("the task is about {l}, and the change touches neither [it|them] nor anything directly connected with [it|them]", "任务说的是 {l}，而这次改动既没有碰到它，也没有碰到与它直接相连的东西"),
    ("the task says to change only {l}, and this changed too: {m}", "任务要求只改 {l}，但这些也变了：{m}"),
    ("the task is too long to be read by rule: give the part that says what to do", "任务太长，没法按规则读：请只给出说明要做什么的那一段"),
    ("changed, though the task does not name it and nothing it names is directly connected with it: {l}", "任务没有提到，也与任务提到的东西没有直接联系，却变了：{l}"),
    ("these changed, though the task does not name them and nothing it names is directly connected with them: {l}", "这些任务没有提到，也与任务提到的东西没有直接联系，却变了：{l}"),
]
_OUTSIDE = "the code outside functions"
_WEAKER = {"gone": "已删除", "checks less": "检查变少", "skipped": "被跳过", "fails without a word": "失败时没有声音",
          "expects something else": "期望变了", "checks nothing": "什么也没有检查",
          "one of the same name is not run any more": "同名的另一个不再运行"}


# what stands around the sentences where the result is written as text
HEADINGS = {
    "%s. %s": "%s。%s", "DOES NOT HOLD": "不成立", "CANNOT TELL": "无法判断", "HOLDS": "成立",
    "%s -> %s, %s": "%s → %s，%s", "your last message": "你的上一条消息", "what you saw last": "你上次看过时", "when watching began": "开始留意时",
    "What you saw last is not in the history of what is checked out now, so this is held against the last commit only: what is committed already is not told.": "你上次看过的版本不在当前分支的历史里，所以这里只对比上次提交：已经提交的改动没有列出。",
    "What was there when watching began is not in the history of what is checked out now, so this is held against the last commit only: what is committed already is not told.": "开始留意时的版本不在当前分支的历史里，所以这里只对比上次提交：已经提交的改动没有列出。",
    "an earlier message of yours": "你较早的一条消息", "the folder as it is": "当前文件夹",
    "%d file": "%d 个文件", "%d files": "%d 个文件", "%d step": "%d 步", "%d steps": "%d 步",
    "Tests run on this code: %d passed, %d failed, %d skipped": "在这份代码上运行的测试：%d 个通过，%d 个失败，%d 个跳过",
    "Tests, last run on earlier code: %d passed, %d failed, %d skipped": "测试上次运行时代码还是旧的：%d 个通过，%d 个失败，%d 个跳过",
    "Numbers of the report: %d found in %s, %d not found, %d too short to tell": "报告里的数字：%d 个在 %s里找到，%d 个没有找到，%d 个太短，说明不了",
    "what the run gave": "运行结果",
    "%s (%d)": "%s（%d）", "Wrong": "有错", "Look at": "值得看", "Not seen": "未见证据",
    "report line %d": "报告第 %d 行", "task line %d": "任务第 %d 行",
    "  … and %d more": "  …… 另有 %d 处", "  … and %d more lines like these": "  …… 另有 %d 行类似的", " and %d more": " 等，另有 %d 个",
    "The same inputs, before and now": "同样的输入，改动前和现在", "%s (%d of %d functions compared)": "%s（比较了 %d 个函数，共 %d 个）",
    "%d call": "%d 次调用", "%d calls": "%d 次调用", "%s given the same, %d answered otherwise": "%s输入相同，%d 次结果不同",
    "; %s not compared": "；另有 %s没有比较",
    "it is called where calls are not noted: outside of any test, or after the last one that is": "调用它的地方没有记录：在测试之外，或者超过了记录的上限",
    "%s given the same, all answered as before": "%s输入相同，结果都和改动前一样", "no test calls it": "没有测试调用它", "not compared: %s": "没有比较：%s",
    "it gives its results one by one": "它的结果是一个一个给出的", "what it is given or gives back cannot be seen to its end": "它的输入或结果无法看全",
    "it gives something else each time it is run": "它每次运行的结果都不一样", "the version before was never given the same": "改动前的版本没有得到过同样的输入",
    "only the first %d changed functions were watched": "只观察了前 %d 个改动过的函数",
    "noting the calls took too long and was ended early: later calls are missing": "记录调用花的时间太长，提前停止了：后面的调用没有记录",
    "The tests were run with another version set beside this one: run them again to see what the same inputs give": "上次运行测试时对比的是另一个版本：再运行一次，才能看到同样输入下的结果",
    "Changed (%d)": "改动（%d）", "(outside functions)": "（函数之外）", "May be touched": "可能受影响", "names a changed file": "写着被改文件的名字",
    "entries": "入口", "tests": "测试", "  kept %s “%s”: %s   (run it: %s)": "  保留的%s“%s”：%s   （运行：%s）",
}
_WORD = {"added": "新增", "removed": "删除", "changed": "改动", "moved": "移动", "renames": "改名", "text": "只有文字", "imports": "导入",
         "check": "检查", "rule": "规则", "scenario": "场景", "holds": "成立", "fails": "不成立", "fail": "不成立", "failed": "不成立", "pass": "成立",
         "stale": "上次运行时代码还是旧的", "not-run": "还没有运行"}


def heading(template):
    """A heading, or a word of one, in Chinese; what is not known stays as it is."""
    return HEADINGS.get(template) or _WORD.get(template, template)


def _pattern(template):
    out = []
    for piece in re.split(r"(\{\w+[#!]?\})|(\[[^\[\]]*\|[^\[\]]*\])", template):
        if not piece:
            continue
        hole = re.fullmatch(r"\{(\w+)([#!]?)\}", piece)
        if hole:
            out.append("(?P<%s>%s)" % (hole.group(1), r"\d+" if hole.group(2) == "#" else ".+?"))
        elif piece[0] == "[" and piece[-1] == "]" and "|" in piece:
            out.append("(?:%s)" % "|".join(re.sub(r"\\\{(\w+)\\?#\\\}", r"\\d+", re.escape(way)) for way in piece[1:-1].split("|")))
        else:
            out.append(re.escape(piece))
    return re.compile("".join(out), re.S)


_COMPILED = [(_pattern(en), zh, set(re.findall(r"\{(\w+)!\}", en))) for en, zh in TABLE]


def chinese(text):
    """The sentence in Chinese, or None where the table does not have it."""
    more = re.fullmatch(r"(.+), and (\d+) more like it", text, re.S)
    if more:
        head = chinese(more.group(1))
        return "%s，类似的还有 %s 处" % (head, more.group(2)) if head else None
    for pattern, zh, nested in _COMPILED:
        found = pattern.fullmatch(text)
        if found:
            parts = {k: _parts(v) if k in nested else _listed(v) if k in "lm" else
                     re.sub(r"\(([a-z ]+)\)", lambda m: "（%s）" % _WEAKER.get(m.group(1), m.group(1)), v) if k == "w" else v
                     for k, v in found.groupdict().items()}
            return re.sub(r"\{(\w+)\}", lambda m: parts[m.group(1)], zh)
    return None


def sentences(text):
    """A text of several sentences of the table, or None."""
    out = [chinese(part) for part in re.split(r"(?<=\.) (?=[A-Z0-9])", text)]
    return "".join(out) if all(out) else None


def _parts(text):
    """What was put into another sentence: findings after one another, or a phrase."""
    whole = chinese(text)
    return whole or "；".join(chinese(part) or part for part in text.split("; "))


def _listed(value):
    return re.sub(r" and (\d+) more$", r" 等，另有 \1 个", value.replace(_OUTSIDE, "函数之外的代码"))


def add(result):
    """Put the Chinese of every sentence beside it, as ``shown``."""
    for f in result.get("findings") or ():
        said = chinese(f["text"])
        if said:
            f["shown"] = said
    # what a run showed stands first, and holds the program's own words: it is no row of sentences
    text, lead = result.get("summary") or "", result.get("lead") or ""
    first = chinese(lead[0].lower() + lead[1:-1]) if lead else ""
    said = sentences(text[len(lead):].strip()) if first or not lead else None
    if said:
        result["summaryShown"] = (first + "。" if first else "") + said
    return result
