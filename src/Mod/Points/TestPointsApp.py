# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import shutil
import tempfile
import unittest

import FreeCAD as App
import Points


class PointsIO(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = App.newDocument("PointsIO")

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name, lines):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        return path

    def _pcd(self, name, width, height, points):
        return self._write(
            name,
            [
                "VERSION .7",
                "FIELDS x y z",
                "SIZE 4 4 4",
                "TYPE F F F",
                "COUNT 1 1 1",
                f"WIDTH {width}",
                f"HEIGHT {height}",
                "VIEWPOINT 0 0 0 1 0 0 0",
                f"POINTS {len(points)}",
                "DATA ascii",
            ]
            + [" ".join(str(c) for c in p) for p in points],
        )

    def testInsertKeepsStructureWithoutAttributes(self):
        pts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
        path = self._pcd("grid.pcd", 2, 2, pts)
        Points.insert(path, self.doc.Name)
        obj = self.doc.Objects[0]
        self.assertEqual(obj.TypeId, "Points::Structured")
        self.assertEqual(obj.Width, 2)
        self.assertEqual(obj.Height, 2)

    def testPointsFromPcdAndPlyFile(self):
        pts = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        pcd = self._pcd("cloud.pcd", 3, 1, pts)
        self.assertEqual(Points.Points(pcd).CountPoints, 3)
        ply = self._write(
            "cloud.ply",
            ["ply", "format ascii 1.0", "element vertex 3", "property float x", "property float y",
             "property float z", "end_header", "0 0 0", "1 0 0", "0 1 0"],
        )  # fmt: skip
        self.assertEqual(Points.Points(ply).CountPoints, 3)

    def testPlyColorWithoutAlphaIsOpaque(self):
        ply = self._write(
            "color.ply",
            ["ply", "format ascii 1.0", "element vertex 2", "property float x", "property float y",
             "property float z", "property uchar red", "property uchar green", "property uchar blue",
             "end_header", "0 0 0 255 0 0", "1 0 0 0 255 0"],
        )  # fmt: skip
        Points.insert(ply, self.doc.Name)
        colors = self.doc.Objects[0].Color
        self.assertEqual(len(colors), 2)
        for color in colors:
            self.assertAlmostEqual(color[3], 1.0, 3)

    def testPcdFieldWithCountAboveOneKeepsColumnsAligned(self):
        header = [
            "VERSION .7",
            "FIELDS x y z hist intensity",
            "SIZE 4 4 4 4 4",
            "TYPE F F F F F",
            "COUNT 1 1 1 3 1",
            "WIDTH 2",
            "HEIGHT 1",
            "VIEWPOINT 0 0 0 1 0 0 0",
            "POINTS 2",
        ]
        path = self._write(
            "hist.pcd",
            header + ["DATA ascii", "0 0 0 7 8 9 0.25", "1 0 0 7 8 9 0.75"],
        )
        Points.insert(path, self.doc.Name)
        obj = self.doc.Objects[0]
        self.assertEqual(obj.Points.CountPoints, 2)
        self.assertEqual([round(v, 2) for v in obj.Intensity], [0.25, 0.75])

        import struct

        binary = os.path.join(self.tmp, "hist_bin.pcd")
        with open(binary, "wb") as f:
            f.write(("\n".join(header + ["DATA binary"]) + "\n").encode())
            f.write(struct.pack("<7f", 0, 0, 0, 7, 8, 9, 0.25))
            f.write(struct.pack("<7f", 1, 0, 0, 7, 8, 9, 0.75))
        doc = App.newDocument("PointsIOBin")
        try:
            Points.insert(binary, doc.Name)
            self.assertEqual([round(v, 2) for v in doc.Objects[0].Intensity], [0.25, 0.75])
        finally:
            App.closeDocument(doc.Name)

    def testUnknownFileTypeRaisesPythonException(self):
        path = self._write("cloud.xyzz", ["0 0 0"])
        with self.assertRaises(Exception):
            Points.Points(path)

    def testGreyValueListAcceptsIntegers(self):
        obj = self.doc.addObject("Points::Feature", "Cloud")
        obj.addProperty("Points::PropertyGreyValueList", "Intensity")
        obj.Intensity = [1, 2.5, 3]
        self.assertEqual(list(obj.Intensity), [1.0, 2.5, 3.0])


class PointsExportOfSeveralClouds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = App.newDocument("PointsExport")

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def testOnlyTheFirstCloudIsWritten(self):
        # PIT-P1354: further clouds are reported and not written, the first one is exported
        first = self.doc.addObject("Points::Feature", "First")
        first.Points = Points.Points([(0, 0, 0), (1, 0, 0), (0, 1, 0)])
        second = self.doc.addObject("Points::Feature", "Second")
        second.Points = Points.Points([(5, 5, 5), (6, 5, 5)])
        path = os.path.join(self.tmp, "out.asc")
        Points.export([first, second], path)
        with open(path) as f:
            rows = []
            for line in f.read().splitlines():
                try:
                    rows.append([float(v) for v in line.split()[:3]])
                except ValueError:
                    pass  # a header line
        self.assertEqual(len([r for r in rows if len(r) == 3]), 3)
        self.assertTrue(all(r[0] < 5 for r in rows if len(r) == 3))

    def testAsciiWritersKeepTheStoredFloatValues(self):
        # PIT-P1358: 7 printed digits lost part of a float32 far from the origin
        pts = [(4512345.5, 5412345.25, 123.456789), (0.123456789, 1.0e-7, -98765.4321)]
        cloud = self.doc.addObject("Points::Feature", "Cloud")
        cloud.Points = Points.Points(pts)
        stored = [(v.x, v.y, v.z) for v in cloud.Points.Points]
        for ext in ("asc", "ply", "pcd"):
            path = os.path.join(self.tmp, "geo." + ext)
            Points.export([cloud], path)
            back = [(v.x, v.y, v.z) for v in Points.Points(path).Points]
            self.assertEqual(back, stored, ext)
