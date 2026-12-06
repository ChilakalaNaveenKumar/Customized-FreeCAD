"""Exit status for the test scripts: 1 when a check failed or the script died before its summary line."""
import atexit, os, sys

skips = []
_done = []


def skip(m):
    print("SKIP " + m)
    skips.append(m)


def summary(bad, fail_line):
    """The last line: ALL OK, SKIP (nothing failed but something was not run) or the script's own failure line."""
    print(fail_line if bad else "SKIP: %s" % skips if skips else "ALL OK")
    finish(bad)


def finish(bad):
    _done.append(1)
    sys.stdout.flush(); sys.stderr.flush()
    if bad:
        os._exit(1)


def _died():
    if not _done:  # an exception stopped the script before finish()
        sys.stdout.flush(); sys.stderr.flush()
        os._exit(1)


atexit.register(_died)
