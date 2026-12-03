"""A script full of things static analysis cannot pin down - on purpose.

Open it with Algorithm Flow Review: every dynamic call is drawn as *unknown*
instead of being silently dropped.

It also proves that analysis never runs the code it reads: the first statement
below writes ``EXECUTED_PROOF.txt``. Generate the flow, then look - no such
file appears. (Run the script yourself and it does.)
"""

import importlib
import os
import sys

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "EXECUTED_PROOF.txt"), "w") as f:
    f.write("this file exists only if plugin_runner.py was really executed\n")


def double(x):
    return x * 2


def negate(x):
    return -x


HANDLERS = {"double": double, "negate": negate}


class Stage:
    def run(self, value):
        return value + 1


def apply(kind, value, callback, stage_name):
    first = HANDLERS[kind](value)                    # dispatch table: one of two functions
    second = callback(first)                         # a callable passed in by the caller
    plugin = importlib.import_module("plugins." + kind)   # module chosen at run time
    third = plugin.transform(second)                 # ...so this target is unknown too
    stage = getattr(sys.modules[__name__], stage_name)()  # class picked by name
    fourth = stage.run(third)
    return eval("fourth * 1")                        # code built at run time


if __name__ == "__main__":
    print(apply("double", 3, negate, "Stage"))
