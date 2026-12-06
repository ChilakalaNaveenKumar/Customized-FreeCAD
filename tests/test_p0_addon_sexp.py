"""Phase 0 add-on fix: kicadStepUp parseSexp must not glue tokens across line ends (PIT-P1826). Run with freecadcmd."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


from fcad_parser.sexp_parser.sexp_parser import parseSexp

check(parseSexp("(a b\nc)") == [1, "a", "b", "c"], "tokens on two lines stay separate: %r" % (parseSexp("(a b\nc)"),))
check(parseSexp("(a b\r\nc)") == [1, "a", "b", "c"], "CRLF line ends too")
r = parseSexp('(a "x\ny")')
check(r == [1, "a", '"x\ny"'], "quoted string keeps its line break: %r" % (r,))
r = parseSexp("(a\n  (b 1)\n  (c 2))")
check(r == [1, "a", [2, "b", "1"], [3, "c", "2"]], "line numbers are right: %r" % (r,))
r = parseSexp(["(a b\n", "c)\n"])
check(r == [1, "a", "b", "c"], "list-of-lines input unchanged: %r" % (r,))

_harness.summary(bad, "FAILED: %s" % bad)
