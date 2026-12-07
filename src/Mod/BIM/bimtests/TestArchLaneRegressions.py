# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD Project Association
# SPDX-FileNotice: Part of the FreeCAD project.

"""Tests for fixes in the BIM module that had no test when they were made."""

import Arch
import Draft
import FreeCAD as App
import Part

from bimtests import TestArchBase


def _square(x, size):
    pts = [App.Vector(x, 0, 0), App.Vector(x + size, 0, 0), App.Vector(x + size, 0, size)]
    pts += [App.Vector(x, 0, size), App.Vector(x, 0, 0)]
    return Part.makePolygon(pts)


class TestArchLaneRegressions(TestArchBase.TestArchBase):

    def test_window_clone_uses_the_hole_wire_of_its_original(self):  # PIT-P0370
        """A clone without its own HoleWire cuts with the wire chosen on the original."""
        base = self.document.addObject("Part::Feature", "Base")
        base.Shape = Part.Compound([_square(0, 100), _square(1000, 400), _square(2000, 200)])
        window = Arch.makeWindow(base)
        window.HoleWire = 1
        window.HoleDepth = 50
        self.document.recompute()
        clone = Draft.clone(window)
        self.document.recompute()
        volume = clone.Proxy.getSubVolume(clone)
        self.assertAlmostEqual(volume.BoundBox.XLength, 100, places=3)
