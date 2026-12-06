"""Shared helpers for the plain-python tests (no test framework)."""
import contextlib
import io
import os
import sys

KG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KG)
FAILS = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILS.append(what)


def run_cli(*argv):
    from cadkg_lib import cli
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            cli.main(list(argv))
        except SystemExit as e:
            buf.write("EXIT %s" % e)
    return buf.getvalue()


def done():
    print("\n%d failure(s)" % len(FAILS))
    sys.exit(1 if FAILS else 0)
