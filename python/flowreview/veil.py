"""Passwords and keys: what a page, a report or a task for a model does not repeat.

They are told by the name they go by, and by the look of a key. The value is taken out of the
text, never the line it stands in: that line is what the reader came for. ``key`` and ``token``
alone are words of ordinary programs (``sorted(rows, key=…)``, the tokens of a text), so under
such a name the value has to look like a key itself.

This keeps a value from being passed on by accident. It is no proof that there is none: a secret
under an ordinary name, or one that is worked out, is not seen.
"""

from __future__ import annotations

import re

HIDDEN = "•••"
_NAME = re.compile(r"(?i)passw|passphrase|(?:^|[\W_])pwd$|secret|credential"
                   r"|(?:api|private|access|auth|account|subscription|encryption|signing)[_-]?key"
                   r"|(?:access|auth|bearer|api|hf|github|gh|slack|bot|refresh|session)[_-]?token")
_WORD = re.compile(r"(?i)(?:^|[\W_])(?:key|token)$")
_RANDOM = re.compile(r"(?=[^\d]*\d)(?=[^A-Za-z]*[A-Za-z])[A-Za-z0-9_+/=.-]{20,}\Z")
_KEY = re.compile(r"\b(?:[spr]k-[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|hf_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}"
                  r"|xox[abprs]-[\w-]{10,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+)")
_PAIR = re.compile(r"""([A-Za-z_][\w.-]*)(['"]?\]?\s*(?::\s*[\w.\[\], |]+?\s*(?==))?[=:]=?\s*)([rbuRBU]{0,2})('[^'\n]*(?:'|\Z)|"[^"\n]*(?:"|\Z))""")


def secret(name):
    """Whether something of this name is a secret whatever it looks like."""
    return bool(_NAME.search(name or ""))


def keeps(name, value):
    """Whether this value of this name is not to be shown; ``value`` as Python writes it."""
    bare = str(value).strip().lstrip("rbuRBU").strip("'\"") if str(value)[-1:] in "'\"" else str(value).strip()
    if bare in ("", "None", "True", "False", "[]", "{}", "()"):
        return False
    return secret(name) or bool(_WORD.search(name or "") and _RANDOM.match(bare))


def veil(text, taken=None):
    """``text`` (code, or what a value looks like) without the secrets written out in it. What was
    taken out is added to the set ``taken``."""
    if not text or not isinstance(text, str):
        return text

    def pair(m):
        whole = m[4] if len(m[4]) > 1 and m[4][-1] == m[4][0] else m[4] + m[4][0]      # a text that was cut ends within a value
        if not keeps(m[1], m[3] + whole) or HIDDEN in m[4]:
            return m[0]
        if taken is not None:
            taken.add(m[3] + m[4])
        return m[1] + m[2] + m[4][0] + HIDDEN + m[4][0]

    def look(m):
        if taken is not None:
            taken.add(m[0])
        return HIDDEN
    return _KEY.sub(look, _PAIR.sub(pair, text))
