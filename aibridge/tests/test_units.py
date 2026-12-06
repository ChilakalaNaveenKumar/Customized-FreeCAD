import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
from aibridge import units as u
F = []
def check(n, c, d=""):
    print(("PASS " if c else "FAIL ") + n, d); c or F.append(n)
check("1.2m", abs(u.length("1.2m") - 1200) < 1e-9)
check("900 mm", abs(u.length("900 mm") - 900) < 1e-9)
check("4'6\"", abs(u.length("4'6\"") - 1371.6) < 1e-6, u.length("4'6\""))
check("3ft", abs(u.length("3ft") - 914.4) < 1e-6, u.length("3ft"))
check("12in", abs(u.length("12in") - 304.8) < 1e-6)
check("bare number = mm", u.length(2500) == 2500)
check("2,5m decimal comma", abs(u.length("2,5m") - 2500) < 1e-9)
check("30deg", abs(u.angle("30deg") - 30) < 1e-9)
check("30 degree sign", abs(u.angle("30\u00b0") - 30) < 1e-9)
check("point m", tuple(u.point("1m,2m")) == (1000.0, 2000.0, 0.0))
try:
    u.length("30deg"); check("angle rejected as length", False)
except u.UnitError:
    check("angle rejected as length", True)
check("fmt", u.fmt_len(8000) == "8.00 m" and u.fmt_len(200) == "200 mm", (u.fmt_len(8000), u.fmt_len(200)))
check("sci bare", abs(u.length("-1.6e-13") + 1.6e-13) < 1e-20, u.length("-1.6e-13"))
check("sci with unit", abs(u.length("2.5e3mm") - 2500) < 1e-9, u.length("2.5e3mm"))
try:
    u.length("1e"); check("1e not misread", False)
except u.UnitError:
    check("1e not misread", True)
check("sci before m unit", abs(u.length("1e3m") - 1e6) < 1e-6 and abs(u.length("2m") - 2000) < 1e-9)
print("FAILS:", F)
_harness.finish(F)
