"""Switch the demo project's source between the two versions.

    python use_version.py v1     # baseline: median fitted on the training set
    python use_version.py v2     # new version: median (wrongly) fitted on all rows

This stands in for "someone edited the code". It is a plain file copy done by
you - the extension itself never modifies source.
"""

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def use(version, project=None):
    project = project or os.path.join(HERE, "project")
    src_root = os.path.join(HERE, "versions", version)
    if not os.path.isdir(src_root):
        raise SystemExit("unknown version %r (choose v1 or v2)" % version)
    copied = []
    for folder, _dirs, files in os.walk(src_root):
        for name in files:
            if not name.endswith(".py"):
                continue
            src = os.path.join(folder, name)
            rel = os.path.relpath(src, src_root)
            dst = os.path.join(project, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            copied.append(rel.replace(os.sep, "/"))
    return copied


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print("now using %s: %s" % (sys.argv[1], ", ".join(use(sys.argv[1]))))
