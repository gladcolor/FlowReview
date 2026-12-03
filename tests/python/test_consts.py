import ast
import unittest

import helpers  # noqa: F401
from flowreview import consts


def fold(src, lookup=None):
    return consts.fold(ast.parse(src, mode="eval").body, lookup)


class FoldTests(unittest.TestCase):
    def test_literals_and_arithmetic(self):
        self.assertEqual(fold("47.5 * 3456 / 1000.0"), (True, 47.5 * 3456 / 1000.0))
        self.assertEqual(fold("(1, 'a', [2.5])"), (True, (1, "a", [2.5])))
        self.assertEqual(fold("-8.0"), (True, -8.0))

    def test_chr_concatenation_reveals_hidden_name(self):
        src = ("chr(80)+chr(76)+chr(85)+chr(77)+chr(66)+chr(95)"
               "+chr(77)+chr(73)+chr(78)+chr(77)+chr(65)+chr(71)")
        self.assertEqual(fold(src), (True, "PLUMB_MINMAG"))

    def test_fstring_of_constants(self):
        self.assertEqual(fold("f'{3}-{\"x\"!r}'"), (True, "3-'x'"))

    def test_names_use_lookup(self):
        table = {"A": 2, "mod.B": 5}

        def lookup(name):
            return name in table, table.get(name)

        self.assertEqual(fold("A * mod.B", lookup), (True, 10))
        self.assertEqual(fold("A * C", lookup)[0], False)

    def test_unsafe_or_unknown_is_not_folded(self):
        for src in ("open('x')", "__import__('os')", "x + 1", "9 ** 99999", "'a' * 10**9",
                    "'%s' % obj", "[*a]", "getattr(a, 'b')", "1 / 0"):
            self.assertEqual(fold(src), (False, None), src)

    def test_shadowed_builtin_is_not_folded(self):
        self.assertEqual(fold("chr(80)", lambda n: (n == "chr", 1))[0], False)


if __name__ == "__main__":
    unittest.main()
