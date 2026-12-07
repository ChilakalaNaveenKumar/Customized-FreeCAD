# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD Project Association
# SPDX-FileNotice: Part of the FreeCAD project.

"""Regression tests for small BIM bugs found by code review."""

import os
import tempfile
import threading

import Arch
import Draft
import FreeCAD as App

from bimtests import TestArchBase


class TestArchRegressions(TestArchBase.TestArchBase):

    def test_sketch_properties_survive_dumps_loads(self):
        """The ArchSketch state of walls, structures and stairs is not shifted on reload."""
        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(2000, 0, 0))
        objects = (Arch.makeWall(line), Arch.makeStructure(length=300, width=300, height=1000))
        objects += (Arch.makeStairs(),)
        for obj in objects:
            with self.subTest(obj=obj.Name):
                proxy = obj.Proxy
                proxy.ArchSkPropSetPickedUuid = "uuid-1"
                proxy.ArchSkPropSetListPrev = ["a", "b"]
                state = proxy.dumps()
                proxy.ArchSkPropSetPickedUuid = None
                proxy.ArchSkPropSetListPrev = []
                proxy.loads(state)
                self.assertEqual(proxy.ArchSkPropSetPickedUuid, "uuid-1")
                self.assertEqual(proxy.ArchSkPropSetListPrev, ["a", "b"])

    def test_old_format_state_is_still_read(self):
        """A state written before the dumps/loads merge has two items."""
        obj = Arch.makeStructure(length=300, width=300, height=1000)
        obj.Proxy.loads(("uuid-2", ["c"]))
        self.assertEqual(obj.Proxy.ArchSkPropSetPickedUuid, "uuid-2")
        self.assertEqual(obj.Proxy.ArchSkPropSetListPrev, ["c"])

    def test_ifc_recycler_keeps_negative_values_and_alpha(self):
        """Negative property values are not zeroed and styles differ by alpha."""
        import ifcopenshell
        from importers import exportIFCHelper

        ifcfile = ifcopenshell.file(schema="IFC4")
        recycler = exportIFCHelper.recycler(ifcfile, template=False)
        single = recycler.createIfcPropertySingleValue("Offset", "IfcReal", -5.0)
        self.assertEqual(single.NominalValue.wrappedValue, -5.0)
        tiny = recycler.createIfcPropertySingleValue("Tiny", "IfcReal", 1e-12)
        self.assertEqual(tiny.NominalValue.wrappedValue, 0.0)
        opaque = recycler.createIfcSurfaceStyle("Red", 1.0, 0.0, 0.0, 1)
        clear = recycler.createIfcSurfaceStyle("Red", 1.0, 0.0, 0.0, 0.5)
        self.assertNotEqual(opaque.id(), clear.id())

    def test_webgl_export_of_a_link_to_a_part_ends(self):
        """A link to an App::Part used to be drilled into forever."""
        from importers import importWebGL

        part = self.document.addObject("App::Part", "Part")
        part.addObject(self.document.addObject("Part::Box", "Box"))
        link = self.document.addObject("App::Link", "Link")
        link.LinkedObject = part
        self.document.recompute()
        result = {}

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.html")

            def run():
                result["ok"] = importWebGL.export([link], path)

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            thread.join(20)
            self.assertFalse(thread.is_alive(), "export did not finish")
            self.assertTrue(result.get("ok"))
            self.assertTrue(os.path.isfile(path))
