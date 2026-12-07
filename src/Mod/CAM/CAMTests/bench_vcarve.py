# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD Project Association
# SPDX-FileNotice: Part of the FreeCAD project.

"""V-carve speed benchmark (GH-34707). Run: BENCH_EDGES="200 700" fctest.sh runbench.py (loads this file)

Cuts one wavy closed outline with N line edges and prints the seconds spent in
the Voronoi construction, the medial wire collection, the command list and the whole operation.
"""

import cProfile
import math
import os
import pstats
import sys
import time

import FreeCAD
import Part
import Path
import Path.Main.Job as PathJob
import Path.Op.Vcarve as PathVcarve
from CAMTests.PathTestUtils import PathTestWithAssets


def outline(edges, radius=50.0, wave=3.0):
    points = []
    for i in range(edges):
        a = 2 * math.pi * i / edges
        r = radius + wave * math.sin(7 * a)
        points.append(FreeCAD.Vector(r * math.cos(a), r * math.sin(a), 10))
    points.append(points[0])
    return Part.makeFace(Part.makePolygon(points), "Part::FaceMakerSimple")


class Bench(PathTestWithAssets):
    def run_case(self, edges):
        doc = FreeCAD.newDocument()
        part = doc.addObject("Part::Feature", "Part")
        part.Shape = Part.makeBox(150, 150, 10, FreeCAD.Vector(-75, -75, 0))
        shape = doc.addObject("Part::Feature", "Outline")
        shape.Shape = outline(edges)
        job = PathJob.Create("Job", [part, shape])
        toolbit = self.assets.get("toolbit://60degree_Vbit")
        job.Tools.Group[0].Tool = toolbit.attach_to_doc(doc=job.Document)
        op = PathVcarve.Create("VCarve")
        op.BaseShapes = job.Model.Group[1]

        profile = cProfile.Profile()
        start = time.time()
        profile.enable()
        op.Proxy.execute(op)
        profile.disable()
        total = time.time() - start
        stats = pstats.Stats(profile)
        phases = {}
        for (_, _, name), (_, _, _, cumulative, _) in stats.stats.items():
            if name in (
                "buildMedialWires",
                "buildCommandList",
                "construct",
                "_collectVoronoiWires",
            ):
                phases[name] = max(phases.get(name, 0), cumulative)
        print(
            "edges %5d  total %7.2f s  %s  commands %d"
            % (
                edges,
                total,
                "  ".join("%s %.2f s" % item for item in sorted(phases.items())),
                len(op.Path.Commands),
            ),
            flush=True,
        )
        FreeCAD.closeDocument(doc.Name)

    def testBench(self):
        counts = [int(a) for a in os.environ.get("BENCH_EDGES", "200 700 1400 2800 5600").split()]
        for count in counts:
            self.run_case(count)

    def testPhases(self):
        """Time the Voronoi steps of Vcarve.buildMedialWires one by one."""
        for count in [int(a) for a in os.environ.get("BENCH_EDGES", "200 700 1400").split()]:
            face = outline(count)
            seconds = {}
            clock = time.time()
            diagram = Path.Voronoi.Diagram()
            points = [FreeCAD.Vector(v.X, v.Y) for v in face.Wires[0].OrderedVertexes]
            points.append(points[0])
            for a, b in zip(points, points[1:]):
                diagram.addSegment(a, b)
            diagram.construct()
            seconds["construct"] = time.time() - clock
            clock = time.time()
            diagram.colorExterior(2)
            seconds["colorExterior"] = time.time() - clock

            def is_exterior(vertex):
                vector = FreeCAD.Vector(vertex.toPoint(face.BoundBox.ZMin))
                u, v = face.Surface.parameter(vector)
                return not face.isPartOfDomain(u, v)

            clock = time.time()
            diagram.colorExterior(3, is_exterior)
            seconds["colorExterior(is_exterior)"] = time.time() - clock
            clock = time.time()
            diagram.resetColor(3)
            diagram.colorExterior(3, face)
            seconds["colorExterior(face)"] = time.time() - clock
            print(
                "edges %5d  " % count + "  ".join("%s %.2f s" % item for item in seconds.items()),
                flush=True,
            )
