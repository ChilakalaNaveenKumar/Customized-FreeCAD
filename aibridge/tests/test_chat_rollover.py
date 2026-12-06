"""Chat rollover: a long session is replaced by a fresh one with a short recap of the last requests."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import brief
bad = []
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)

check(brief.usage_tokens({"input_tokens": 5, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20}) == 125, "usage sums the three input counts")
check(brief.usage_tokens(None) == 0, "missing usage is 0")
check(not brief.should_roll(59999, 60000) and not brief.should_roll(60000, 60000), "no rollover at or below the threshold")
check(brief.should_roll(60001, 60000), "rollover above the threshold")
check(not brief.should_roll(500000, 0), "threshold 0 disables rollover")
check(not brief.should_roll(None, 60000), "unknown size does not roll")
check(brief.ROLLOVER_TOKENS == 60000, "default threshold is 60000")

ex = [("request %d " % i + "x" * 900, "reply %d " % i + "y" * 900) for i in range(7)]
r = brief.recap(ex)
check("Earlier conversation" in r, "recap is labelled as earlier conversation")
check(all(("request %d" % i) in r for i in (3, 4, 5, 6)) and "request 2" not in r, "recap holds exactly the last 4 requests")
check(all(("reply %d" % i) in r for i in (3, 6)), "recap holds the AI replies")
check("x" * 700 not in r and r.count("...") == 8, "each text is cut to about 600 characters")
check(r.endswith("[New request]\n\n") or r.endswith("[New request]\n"), "recap ends before the new request")
check(brief.recap([]) == "" and brief.recap([("", "")]) == "", "no history gives no recap")
check("You replied" not in brief.recap([("hello", "")]), "an unanswered request has no reply line")
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
