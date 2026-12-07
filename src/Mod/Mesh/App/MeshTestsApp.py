# SPDX-License-Identifier: LGPL-2.1-or-later

#  Copyright (c) 2007 Jürgen Riegel <juergen.riegel@web.de>
#  LGPL

import os
import sys
import io
import FreeCAD, unittest, Mesh
import MeshEnums
from FreeCAD import Base
import time, tempfile, math, shutil

# http://python-kurs.eu/threads.php
try:
    import _thread as thread
except Exception:
    import thread

from os.path import join

# ---------------------------------------------------------------------------
# define the functions to test the FreeCAD mesh module
# ---------------------------------------------------------------------------


class MeshTopoTestCases(unittest.TestCase):
    def setUp(self):
        # set up a planar face with 18 triangles
        self.planarMesh = []
        for x in range(3):
            for y in range(3):
                self.planarMesh.append([0.0 + x, 0.0 + y, 0.0000])
                self.planarMesh.append([1.0 + x, 1.0 + y, 0.0000])
                self.planarMesh.append([0.0 + x, 1.0 + y, 0.0000])
                self.planarMesh.append([0.0 + x, 0.0 + y, 0.0000])
                self.planarMesh.append([1.0 + x, 0.0 + y, 0.0000])
                self.planarMesh.append([1.0 + x, 1.0 + y, 0.0000])

    def testCollapseFacetsSingle(self):
        for i in range(18):
            planarMeshObject = Mesh.Mesh(self.planarMesh)
            planarMeshObject.collapseFacets([i])

    def testCollapseFacetsMultible(self):
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        planarMeshObject.collapseFacets(range(7))

    def testCollapseFacetsAll(self):
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        planarMeshObject.collapseFacets(range(18))

    # fmt: off
    def testCorruptedFacet(self):
        v = FreeCAD.Vector
        mesh = Mesh.Mesh()
        mesh.addFacet(
        v(1.0e1, -1.0e1, 1.0e1),
        v(1.0e1, +1.0e1, 1.0e1),
        v(0.0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(-1.0e1, -1.0e1, 1.0e1),
        v(-1.0e1, +1.0e1, 1.0e1),
        v(0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(+1.0e1, +1.0e1, 1.0e1),
        v(-1.0e1, +1.0e1, 1.0e1),
        v(.0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(+1.0e1, -1.0e1, 1.0e1),
        v(-1.0e1, -1.0e1, 1.0e1),
        v(.0e0, 0.0e0, 1.0e1))

        mesh.addFacet(
        v(-1.0e1, +1.0e1, 1.0e1),
        v(+1.0e1, +1.0e1, 1.0e1),
        v(+1.0e1, +1.0e1, 1.0e1))

        mesh.addFacet(
        v(+1.0e1, +1.0e1, 1.0e1),
        v(+1.0e1, 00.0e1, 1.0e1),
        v(+1.0e1, -1.0e1, 1.0e1))

        self.assertEqual(mesh.CountFacets, 6)
        mesh.fixIndices()
        self.assertEqual(mesh.CountFacets, 5)


# fmt: on


class MeshSplitTestCases(unittest.TestCase):
    def setUp(self):
        self.mesh = Mesh.createBox(1.0, 1.0, 1.0)

    def testSplitFacetOnOneEdge(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, p1, (p2 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_21(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p3) / 2, (p2 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_12(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p2 + p3) / 2, (p1 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_01(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p2) / 2, (p2 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_10(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p2 + p3) / 2, (p1 + p2) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_02(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p2) / 2, (p1 + p3) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_20(self):
        p1 = self.mesh.Points[0].Vector
        p2 = self.mesh.Points[1].Vector
        p3 = self.mesh.Points[2].Vector
        self.mesh.splitFacet(0, (p1 + p3) / 2, (p1 + p2) / 2)
        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testSplitFacetOnTwoEdges_5teps(self):
        Vec3d = FreeCAD.Vector
        for i in range(5):
            f = self.mesh.Facets[0]
            p1 = Vec3d(f.Points[0])
            p2 = Vec3d(f.Points[1])
            p3 = Vec3d(f.Points[2])
            self.mesh.splitFacet(0, (p1 + p3) / 2, (p2 + p3) / 2)

        self.assertFalse(self.mesh.hasNonManifolds())
        self.assertFalse(self.mesh.hasInvalidNeighbourhood())
        self.assertFalse(self.mesh.hasPointsOutOfRange())
        self.assertFalse(self.mesh.hasFacetsOutOfRange())
        self.assertFalse(self.mesh.hasCorruptedFacets())
        self.assertTrue(self.mesh.isSolid())

    def testFindNearest(self):
        self.assertEqual(len(self.mesh.nearestFacetOnRay((-2, 2, -6), (0, 0, 1))), 0)
        self.assertEqual(len(self.mesh.nearestFacetOnRay((0.5, 0.5, 0.5), (0, 0, 1))), 1)
        self.assertEqual(
            len(self.mesh.nearestFacetOnRay((0.5, 0.5, 0.5), (0, 0, 1), -math.pi / 2)), 0
        )
        self.assertEqual(
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, 1))),
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, -1))),
        )
        self.assertEqual(
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, 1), math.pi / 2)),
            len(self.mesh.nearestFacetOnRay((0.2, 0.1, 0.2), (0, 0, -1), math.pi / 2)),
        )
        # Apply placement to mesh
        plm = Base.Placement(Base.Vector(1, 2, 3), Base.Rotation(1, 1, 1, 1))
        pnt = Base.Vector(0.5, 0.5, 0.5)
        vec = Base.Vector(0.0, 0.0, 1.0)

        self.mesh.Placement = plm
        self.assertEqual(len(self.mesh.nearestFacetOnRay(pnt, vec)), 0)

        # Apply the placement on the ray as well
        pnt = plm.multVec(pnt)
        vec = plm.Rotation.multVec(vec)
        self.assertEqual(len(self.mesh.nearestFacetOnRay(pnt, vec)), 1)

    def testForaminate(self):
        class FilterAngle:
            def __init__(self, mesh, vec, limit):
                self.myMesh = mesh
                self.vec = vec
                self.limit = limit

            def check_angle(self, item):
                angle = self.myMesh.Facets[item].Normal.getAngle(self.vec)
                return angle < self.limit

        results = self.mesh.foraminate((0.0, 0.0, 0.0), (0, 1, 1))
        filtered_result = list(
            filter(
                FilterAngle(self.mesh, FreeCAD.Vector(0, 1, 1), math.pi / 2).check_angle,
                results.keys(),
            )
        )

        self.assertEqual(
            filtered_result, list(self.mesh.foraminate((0.0, 0.0, 0.0), (0, 1, 1), math.pi / 2))
        )

    def testForaminatePlacement(self):
        pnt = Base.Vector(0.0, 0.0, 0.0)
        vec = Base.Vector(0.0, 1.0, 1.0)
        results = self.mesh.foraminate(pnt, vec)
        self.assertEqual(len(results), 4)

        # Apply placement to mesh
        plm = Base.Placement(Base.Vector(1, 2, 3), Base.Rotation(1, 1, 1, 1))
        self.mesh.Placement = plm
        self.assertEqual(len(self.mesh.foraminate(pnt, vec)), 0)

        # Apply the placement on the ray as well
        pnt = plm.multVec(pnt)
        vec = plm.Rotation.multVec(vec)
        results2 = self.mesh.foraminate(pnt, vec)
        self.assertEqual(len(results2), 4)
        self.assertEqual(list(results), list(results2))


class MeshGeoTestCases(unittest.TestCase):
    def setUp(self):
        # set up a planar face with 2 triangles
        self.planarMesh = []

    def testTorusIsCentredOnOrigin(self):
        box = Mesh.createTorus(10.0, 2.0, 16).BoundBox
        self.assertAlmostEqual(box.Center.x, 0.0, 4)
        self.assertAlmostEqual(box.XLength, 4.0, 4)
        self.assertAlmostEqual(box.YLength, 24.0, 4)

    def testRegularGeomRejectsZeroEdgeLength(self):
        import BuildRegularGeoms

        with self.assertRaises(ValueError):
            BuildRegularGeoms.Cylinder(5.0, 10.0, True, 0.0, 8)

    def testIntersection(self):
        self.planarMesh.append([0.9961, 1.5413, 4.3943])
        self.planarMesh.append([9.4796, 10.024, -3.0937])
        self.planarMesh.append([1.4308, 11.3841, 2.6829])
        self.planarMesh.append([2.6493, 2.2536, 3.0679])
        self.planarMesh.append([13.1126, 0.4857, -4.4417])
        self.planarMesh.append([10.2410, 8.9040, -3.5002])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 0)

    def testIntersection2(self):
        self.planarMesh.append([-16.097176, -29.891157, 15.987688])
        self.planarMesh.append([-16.176304, -29.859991, 15.947966])
        self.planarMesh.append([-16.071451, -29.900553, 15.912505])
        self.planarMesh.append([-16.092241, -29.893408, 16.020439])
        self.planarMesh.append([-16.007210, -29.926180, 15.967641])
        self.planarMesh.append([-16.064457, -29.904951, 16.090832])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        # does definitely NOT intersect
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOfTransformedMesh(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        mat = Base.Matrix()
        mat.rotateX(1.0)
        mat.rotateY(1.0)
        mat.rotateZ(1.0)
        planarMeshObject.transformGeometry(mat)

        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertEqual(len(res), 2)

    def testIntersectionOfParallelTriangles(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.1])
        self.planarMesh.append([16.0, 8.0, 10.1])
        self.planarMesh.append([6.0, 18.0, 10.1])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        mat = Base.Matrix()
        mat.rotateX(1.0)
        mat.rotateY(1.0)
        mat.rotateZ(1.0)
        planarMeshObject.transformGeometry(mat)

        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOnEdge(self):
        self.planarMesh.append([5.0, -1.9371663331985474, 0.49737977981567383])
        self.planarMesh.append([4.0, -1.9371663331985474, 0.49737977981567383])
        self.planarMesh.append([5.0, -1.9842294454574585, 0.25066646933555603])
        self.planarMesh.append([4.6488823890686035, -1.7827962636947632, 0.4577442705631256])
        self.planarMesh.append([4.524135112762451, -2.0620131492614746, 0.5294350385665894])
        self.planarMesh.append([4.6488823890686035, -1.8261089324951172, 0.23069120943546295])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertEqual(len(res), 2)

    def testIntersectionCoplanar(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 2)

    def testIntersectionOverlap(self):
        self.planarMesh.append([0.0, 0.0, 0.0])
        self.planarMesh.append([5.0, 0.0, 0.0])
        self.planarMesh.append([8.0, 5.0, 0.0])
        self.planarMesh.append([4.0, 0.0, 0.0])
        self.planarMesh.append([10.0, 0.0, 0.0])
        self.planarMesh.append([9.0, 5.0, 0.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)
        f1 = planarMeshObject.Facets[0]
        f2 = planarMeshObject.Facets[1]
        res = f1.intersect(f2)
        self.assertTrue(len(res) == 2)

    def testIntersectionOfIntersectingEdges(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(2)
        edge2 = planarMeshObject.Facets[1].getEdge(2)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 1)
        self.assertEqual(res[0][0], 6.0)
        self.assertEqual(res[0][1], 10.0)
        self.assertEqual(res[0][2], 10.0)

    def testIntersectionOfParallelEdges(self):
        self.planarMesh.append([0.0, 10.0, 10.0])
        self.planarMesh.append([10.0, 0.0, 10.0])
        self.planarMesh.append([10.0, 10.0, 10.0])
        self.planarMesh.append([6.0, 8.0, 10.0])
        self.planarMesh.append([16.0, 8.0, 10.0])
        self.planarMesh.append([6.0, 18.0, 10.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(2)
        edge2 = planarMeshObject.Facets[1].getEdge(0)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOfCollinearEdges(self):
        self.planarMesh.append([0.0, 0.0, 0.0])
        self.planarMesh.append([6.0, 0.0, 0.0])
        self.planarMesh.append([3.0, 4.0, 0.0])
        self.planarMesh.append([7.0, 0.0, 0.0])
        self.planarMesh.append([13.0, 0.0, 0.0])
        self.planarMesh.append([10.0, 4.0, 0.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(0)
        edge2 = planarMeshObject.Facets[1].getEdge(0)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 0)

    def testIntersectionOfWarpedEdges(self):
        self.planarMesh.append([0.0, 0.0, 0.0])
        self.planarMesh.append([6.0, 0.0, 0.0])
        self.planarMesh.append([3.0, 4.0, 0.0])
        self.planarMesh.append([2.0, 2.0, 1.0])
        self.planarMesh.append([8.0, 2.0, 1.0])
        self.planarMesh.append([5.0, 6.0, 1.0])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        edge1 = planarMeshObject.Facets[0].getEdge(1)
        edge2 = planarMeshObject.Facets[1].getEdge(0)
        res = edge1.intersectWithEdge(edge2)
        self.assertTrue(len(res) == 0)

    def testSelfIntersection(self):
        s = b"""solid Simple
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 0.0e1 1.0e1
        vertex 0.0e1 +1.0e1 1.0e1
        vertex +1.0e1 0.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 +1.0e1 1.0e1
        vertex +1.0e1 0.0e1 1.0e1
        vertex 1.0e1 1.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 0.0e1 1.0e1
        vertex 0.0e1 +1.0e1 1.0e1
        vertex -1.0e1 1.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.0e1 0.0e1 1.0e1
        vertex +1.0e1 0.0e1 1.0e1
        vertex +1.0e1 -1.0e1 1.0e1
    endloop
endfacet
facet normal 0.0e0 0.0e0 1.0e1
    outer loop
        vertex 0.6e1 0.8e1 1.0e1
        vertex +1.6e1 0.8e1 1.0e1
        vertex +0.6e1 1.8e1 1.0e1
    endloop
endfacet
endsolid Simple"""
        mesh = Mesh.Mesh()
        data = io.BytesIO(s)
        mesh.read(Stream=data, Format="AST")
        self.assertTrue(mesh.hasSelfIntersections())


# Threads


def loadFile(name):
    # lock.acquire()
    mesh = Mesh.Mesh()
    # FreeCAD.Console.PrintMessage("Create mesh instance\n")
    # lock.release()
    mesh.read(name)
    # FreeCAD.Console.PrintMessage("Mesh loaded successfully.\n")


def createMesh(r, s):
    # FreeCAD.Console.PrintMessage("Create sphere (%s,%s)...\n"%(r,s))
    mesh = Mesh.createSphere(r, s)
    # FreeCAD.Console.PrintMessage("... destroy sphere\n")


class LoadMeshInThreadsCases(unittest.TestCase):
    def setUp(self):
        pass

    def testSphereMesh(self):
        for i in range(6, 8):
            thread.start_new(createMesh, (10.0, (i + 1) * 20))
        time.sleep(10)

    def testLoadMesh(self):
        mesh = Mesh.createSphere(10.0, 100)  # a fine sphere
        name = tempfile.gettempdir() + os.sep + "mesh.stl"
        mesh.write(name)
        # FreeCAD.Console.PrintMessage("Write mesh to %s\n"%(name))
        # lock=thread.allocate_lock()
        for i in range(2):
            thread.start_new(loadFile, (name,))
        time.sleep(1)

    def tearDown(self):
        pass


class PolynomialFitCases(unittest.TestCase):
    def setUp(self):
        pass

    def testFitGood(self):
        # symmetric
        v = []
        v.append(FreeCAD.Vector(0, 0, 0.0))
        v.append(FreeCAD.Vector(1, 0, 0.5))
        v.append(FreeCAD.Vector(2, 0, 0.0))
        v.append(FreeCAD.Vector(0, 1, 0.5))
        v.append(FreeCAD.Vector(1, 1, 1.0))
        v.append(FreeCAD.Vector(2, 1, 0.5))
        v.append(FreeCAD.Vector(0, 2, 0.0))
        v.append(FreeCAD.Vector(1, 2, 0.5))
        v.append(FreeCAD.Vector(2, 2, 0.0))
        d = Mesh.polynomialFit(v)
        c = d["Coefficients"]
        # print ("Polynomial: f(x,y)=%f*x^2%+f*y^2%+f*x*y%+f*x%+f*y%+f" % (c[0],c[1],c[2],c[3],c[4],c[5]))
        for i in d["Residuals"]:
            self.assertTrue(math.fabs(i) < 0.0001, "Too high residual %f" % math.fabs(i))

    def testFitExact(self):
        # symmetric
        v = []
        v.append(FreeCAD.Vector(0, 0, 0.0))
        v.append(FreeCAD.Vector(1, 0, 0.0))
        v.append(FreeCAD.Vector(2, 0, 0.0))
        v.append(FreeCAD.Vector(0, 1, 0.0))
        v.append(FreeCAD.Vector(1, 1, 1.0))
        v.append(FreeCAD.Vector(2, 1, 0.0))
        d = Mesh.polynomialFit(v)
        c = d["Coefficients"]
        # print ("Polynomial: f(x,y)=%f*x^2%+f*y^2%+f*x*y%+f*x%+f*y%+f" % (c[0],c[1],c[2],c[3],c[4],c[5]))
        for i in d["Residuals"]:
            self.assertTrue(math.fabs(i) < 0.0001, "Too high residual %f" % math.fabs(i))

    def testFitBad(self):
        # symmetric
        v = []
        v.append(FreeCAD.Vector(0, 0, 0.0))
        v.append(FreeCAD.Vector(1, 0, 0.0))
        v.append(FreeCAD.Vector(2, 0, 0.0))
        v.append(FreeCAD.Vector(0, 1, 0.0))
        v.append(FreeCAD.Vector(1, 1, 1.0))
        v.append(FreeCAD.Vector(2, 1, 0.0))
        v.append(FreeCAD.Vector(0, 2, 0.0))
        v.append(FreeCAD.Vector(1, 2, 0.0))
        v.append(FreeCAD.Vector(2, 2, 0.0))
        d = Mesh.polynomialFit(v)
        c = d["Coefficients"]
        # print ("Polynomial: f(x,y)=%f*x^2%+f*y^2%+f*x*y%+f*x%+f*y%+f" % (c[0],c[1],c[2],c[3],c[4],c[5]))
        for i in d["Residuals"]:
            self.assertFalse(math.fabs(i) < 0.0001, "Residual %f must be higher" % math.fabs(i))

    def tearDown(self):
        pass


class NastranReader(unittest.TestCase):
    def setUp(self):
        self.test_dir = join(FreeCAD.getHomePath(), "Mod", "Mesh", "App", "TestData")

    def testEightCharGRIDElement(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_GRID_CQUAD4.bdf")
        self.assertEqual(m.CountPoints, 10)
        self.assertEqual(m.CountFacets, 8)  # Quads split into two triangles

    def testDelimitedGRIDElement(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_Delimited_GRID_CQUAD4.bdf")
        self.assertEqual(m.CountPoints, 10)
        self.assertEqual(m.CountFacets, 8)  # Quads split into two triangles

    def testSixteenCharGRIDElement(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_GRIDSTAR_CQUAD4.bdf")
        self.assertEqual(m.CountPoints, 4)
        self.assertEqual(m.CountFacets, 2)  # Quads split into two triangles

    def testCTRIA3Element(self):
        m = Mesh.read(f"{self.test_dir}/NASTRAN_Test_GRID_CTRIA3.bdf")
        self.assertEqual(m.CountPoints, 3)
        self.assertEqual(m.CountFacets, 1)

    def tearDown(self):
        pass


class MeshSubElement(unittest.TestCase):
    def setUp(self):
        self.mesh = Mesh.createBox(1.0, 1.0, 1.0)

    def testCenterOfGravity(self):
        c = self.mesh.CenterOfGravity
        self.assertEqual(c, Base.Vector(0.0, 0.0, 0.0))

    def testSubElements(self):
        types = self.mesh.getElementTypes()
        self.assertIn("Mesh", types)
        self.assertIn("Segment", types)

    def testCountSubElements(self):
        self.assertEqual(self.mesh.countSubElements("Mesh"), 1)
        self.assertEqual(self.mesh.countSubElements("Segment"), 0)

    def testFacesFromSubElement(self):
        element = self.mesh.getFacesFromSubElement("Mesh", 0)
        self.assertIsInstance(element, tuple)
        self.assertEqual(len(element), 2)
        self.assertEqual(len(element[0]), 8)
        self.assertEqual(len(element[1]), 12)

    def testSegmentSubElement(self):
        self.mesh.addSegment([0, 2, 4, 6, 8])
        self.assertEqual(self.mesh.countSegments(), 1)
        self.assertEqual(self.mesh.countSubElements("Segment"), 1)
        element = self.mesh.getFacesFromSubElement("Segment", 0)
        self.assertIsInstance(element, tuple)
        self.assertEqual(len(element), 2)
        self.assertEqual(len(element[0]), 7)
        self.assertEqual(len(element[1]), 5)
        segment = self.mesh.meshFromSegment(self.mesh.getSegment(0))
        self.assertEqual(segment.CountPoints, 7)
        self.assertEqual(segment.CountFacets, 5)

    def tearDown(self):
        pass


class MeshProperty(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("MeshTest")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def testMaterial(self):
        mesh = self.doc.addObject("Mesh::Feature", "Sphere")
        mesh.Mesh = Mesh.createBox(1.0, 1.0, 1.0)
        len1 = int(mesh.Mesh.CountFacets / 2)
        len2 = int(mesh.Mesh.CountFacets - len1)
        material = {"transparency": [0.2] * len1 + [0.8] * len2}
        material["binding"] = MeshEnums.Binding.PER_FACE
        material["ambientColor"] = [(1, 0, 0)] * (len1 + len2)
        material["diffuseColor"] = [(0, 1, 0)] * (len1 + len2)
        material["specularColor"] = [(0, 0, 1)] * (len1 + len2)
        material["emissiveColor"] = [(1, 1, 1)] * (len1 + len2)
        material["shininess"] = [0.3] * (len1 + len2)

        mesh.addProperty("Mesh::PropertyMaterial", "Material")
        mesh.Material = material

        TempPath = tempfile.gettempdir()
        SaveName = TempPath + os.sep + "mesh_with_material.FCStd"
        self.doc.saveAs(SaveName)
        FreeCAD.closeDocument(self.doc.Name)

        self.doc = FreeCAD.openDocument(SaveName)
        mesh2 = self.doc.Sphere
        material2 = mesh2.Material

        self.assertEqual(int(material2["binding"]), int(MeshEnums.Binding.PER_FACE))
        self.assertEqual(len(material2["ambientColor"]), len1 + len2)
        self.assertEqual(len(material2["diffuseColor"]), len1 + len2)
        self.assertEqual(len(material2["specularColor"]), len1 + len2)
        self.assertEqual(len(material2["emissiveColor"]), len1 + len2)
        self.assertEqual(len(material2["shininess"]), len1 + len2)
        self.assertEqual(len(material2["transparency"]), len1 + len2)


class MeshRobustnessCases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name, text):
        path = join(self.tmp, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def _box(self):
        v = [Base.Vector(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
        f = [
            (0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
            (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5),
        ]  # fmt: skip
        return Mesh.Mesh((v, [f_[::-1] for f_ in f]))

    def _outward(self, mesh):
        c = mesh.BoundBox.Center
        return sum((fc.Normal.dot(Base.Vector(*fc.Points[0]) - c) for fc in mesh.Facets))

    def testNastranSparseNodeIds(self):
        path = self._write(
            "sparse.nas",
            "GRID    1               2.0     3.0     4.0\n"
            "GRID    5               7.0     3.0     4.0\n"
            "GRID    10              2.0     9.0     4.0\n"
            "CTRIA3  1       1       1       5       10\n",
        )
        mesh = Mesh.read(path)
        self.assertEqual(mesh.CountFacets, 1)
        self.assertAlmostEqual(mesh.Area, 15.0, 4)
        self.assertEqual(mesh.BoundBox.XMax, 7.0)
        self.assertEqual(mesh.BoundBox.YMax, 9.0)

    def testOffWithoutCountLine(self):
        path = self._write("broken.off", "OFF\nnot a count line\n")
        with self.assertRaises(Exception):
            Mesh.read(path)

    def testReadFailureRaises(self):
        path = self._write("broken2.off", "OFF\n0 0 0\n")
        with self.assertRaises(Exception):
            Mesh.read(path)
        with self.assertRaises(Exception):
            Mesh.Mesh(path)

    def testFixDegeneratedFirstFacet(self):
        pts = [
            (0, 0, 0),
            (0, 0, 0),
            (1, 0, 0),
            (0, 1, 0),
            (2, 0, 0),
            (2, 1, 0),
            (3, 0, 0),
            (3, 0, 0),
        ]
        v = [Base.Vector(*p) for p in pts]
        f = [(0, 1, 2), (2, 3, 0), (2, 4, 5), (4, 6, 7), (2, 5, 3)]
        mesh = Mesh.Mesh((v, f))
        mesh.fixDegenerations(0.001)
        for facet in mesh.Facets:
            self.assertFalse(facet.isDegenerated(0.001))

    def testNonManifoldEdgeSortedLast(self):
        v = [Base.Vector(*p) for p in [(0, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0), (2, 0, 0)]]
        f = [(3, 4, 0), (3, 4, 1), (3, 4, 2)]
        mesh = Mesh.Mesh()
        mesh.addFacets((v, f), False)
        self.assertEqual(mesh.CountFacets, 3)
        self.assertTrue(mesh.hasNonManifolds())

    def testMirrorKeepsOutwardNormals(self):
        mesh = self._box()
        self.assertGreater(self._outward(mesh), 0)
        m = Base.Matrix()
        m.A11 = -1
        mesh.transformGeometry(m)
        self.assertGreater(self._outward(mesh), 0)

    def testTrimByPlaneVertexOnPlane(self):
        mesh = Mesh.Mesh([(0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 1.0)])
        mesh.trimByPlane(Base.Vector(0, 0, 0), Base.Vector(0, 0, 1))
        self.assertEqual(mesh.CountFacets, 1)
        self.assertLessEqual(mesh.BoundBox.ZMax, 1e-6)

    def testTrimByPlaneEdgeOnPlane(self):
        mesh = Mesh.Mesh([(0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
        mesh.trimByPlane(Base.Vector(0, 0, 0), Base.Vector(0, 0, 1))
        self.assertEqual(mesh.CountFacets, 1)

    def testObjNormalsFollowPlacement(self):
        mesh = Mesh.Mesh([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
        mesh.Placement = FreeCAD.Placement(Base.Vector(), Base.Rotation(Base.Vector(1, 0, 0), 90))
        path = join(self.tmp, "n.obj")
        mesh.write(path)
        with open(path) as f:
            normals = [l.split() for l in f if l.startswith("vn ")]
        self.assertEqual(len(normals), 1)
        y = float(normals[0][2])
        self.assertAlmostEqual(abs(y), 1.0, 3)
        self.assertAlmostEqual(float(normals[0][3]), 0.0, 3)

    def testExportRaisesOnFailure(self):
        doc = FreeCAD.newDocument("MeshExportFail")
        obj = doc.addObject("Mesh::Feature", "M")
        obj.Mesh = self._box()
        with self.assertRaises(Exception):
            Mesh.export([obj], join(self.tmp, "no_such_dir", "x.stl"))
        FreeCAD.closeDocument(doc.Name)

    def testAddFacetsBadTripleCount(self):
        mesh = Mesh.Mesh()
        with self.assertRaises(ValueError):
            mesh.addFacets([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])

    def testRemoveFacetsOutOfRange(self):
        mesh = self._box()
        with self.assertRaises(IndexError):
            mesh.removeFacets([1000])
        with self.assertRaises(IndexError):
            mesh.meshFromSegment([-1])
        self.assertEqual(mesh.CountFacets, 12)

    def testSetOperationsRespectPlacement(self):
        doc = FreeCAD.newDocument("MeshSetOps")
        try:
            first = doc.addObject("Mesh::Feature", "First")
            first.Mesh = Mesh.createBox(1.0, 1.0, 1.0)
            second = doc.addObject("Mesh::Feature", "Second")
            second.Mesh = Mesh.createBox(1.0, 1.0, 1.0)
            second.Placement = FreeCAD.Placement(Base.Vector(0.5, 0.25, 0.1), Base.Rotation())
            op = doc.addObject("Mesh::SetOperations", "Union")
            op.Source1 = first
            op.Source2 = second
            op.OperationType = "intersection"
            doc.recompute()
            # overlap of the two unit boxes: 0.5 * 0.75 * 0.9
            self.assertAlmostEqual(op.Mesh.Volume, 0.3375, 3)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def testDefectFeatureWithoutMeshReportsError(self):
        doc = FreeCAD.newDocument("MeshDefectNoMesh")
        try:
            source = doc.addObject("App::FeaturePython", "NoMesh")
            fix = doc.addObject("Mesh::HarmonizeNormals", "Harmonize")
            fix.Source = source
            doc.recompute()
            self.assertFalse(fix.isValid())
        finally:
            FreeCAD.closeDocument(doc.Name)

    def testFacetEdgeIndexWrapsAround(self):
        mesh = self._box()
        facet = mesh.Facets[0]
        self.assertEqual(facet.getEdge(-1).Points, facet.getEdge(2).Points)
        self.assertEqual(facet.getEdge(-3).Points, facet.getEdge(0).Points)

    def testDecimateDropsStaleSegments(self):
        mesh = Mesh.createSphere(5.0, 3)
        mesh.addSegment(list(range(10)))
        self.assertEqual(mesh.countSegments(), 1)
        mesh.decimate(0.0, 0.5)
        self.assertEqual(mesh.countSegments(), 0)

    def testSetOperationsOnNestedMeshes(self):
        doc = FreeCAD.newDocument("MeshNested")
        try:
            outer = doc.addObject("Mesh::Feature", "Outer")
            outer.Mesh = Mesh.createBox(2.0, 2.0, 2.0)
            inner = doc.addObject("Mesh::Feature", "Inner")
            inner.Mesh = Mesh.createBox(1.0, 1.0, 1.0)
            expected = {"union": 8.0, "intersection": 1.0, "difference": 7.0}
            for kind, volume in expected.items():
                op = doc.addObject("Mesh::SetOperations", kind)
                op.Source1 = outer
                op.Source2 = inner
                op.OperationType = kind
                doc.recompute()
                self.assertAlmostEqual(op.Mesh.Volume, volume, 3, kind)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def testTransformFeatureMovesTheMesh(self):
        doc = FreeCAD.newDocument("MeshTransformFeature")
        try:
            source = doc.addObject("Mesh::Feature", "Source")
            source.Mesh = Mesh.createBox(1.0, 1.0, 1.0)
            move = Base.Matrix()
            move.move(Base.Vector(10, 0, 0))
            feature = doc.addObject("Mesh::Transform", "Moved")
            feature.Source = source
            feature.Position = move
            doc.recompute()
            self.assertTrue(feature.isValid())
            self.assertAlmostEqual(feature.Mesh.BoundBox.XMin, 9.5, 4)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def _insertObj(self, name, text):
        path = self._write(name, text)
        doc = FreeCAD.newDocument("ObjNames")
        try:
            Mesh.insert(path, doc.Name)
            return [o.Label for o in doc.Objects]
        finally:
            FreeCAD.closeDocument(doc.Name)

    def testObjGroupNamesBecomeObjectLabels(self):
        verts = "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nv 1 1 1\n"
        labels = self._insertObj("groups.obj", verts + "g first\nf 1 2 3\ng second\nf 2 3 4\n")
        self.assertEqual(labels, ["first", "second"])

    def testObjObjectLinesSplitTheMesh(self):
        verts = "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nv 1 1 1\n"
        labels = self._insertObj("objects.obj", verts + "o Left\nf 1 2 3\no Right\nf 2 3 4\n")
        self.assertEqual(labels, ["Left", "Right"])

    def testObjFaceBeforeFirstGroupKeepsNames(self):
        verts = "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nv 1 1 1\n"
        labels = self._insertObj("early.obj", verts + "f 1 2 3\ng second\nf 2 3 4\n")
        self.assertEqual(labels[1], "second")

    def testObjConcavePolygonIsTriangulatedInside(self):
        # OUR-BIM-06: an L-shaped face fanned from a reflex corner left facets outside, flipped
        verts = "v 2 1 0\nv 1 1 0\nv 1 2 0\nv 0 2 0\nv 0 0 0\nv 2 0 0\n"
        mesh = Mesh.Mesh(self._write("concave.obj", verts + "f 1 2 3 4 5 6\n"))
        self.assertEqual(mesh.CountFacets, 4)
        self.assertAlmostEqual(mesh.Area, 3.0, 5)
        for facet in mesh.Facets:
            self.assertGreater(facet.Normal.z, 0.99)

    def testObjConvexPolygonKeepsItsFan(self):
        verts = "v 0 0 0\nv 2 0 0\nv 3 1 0\nv 2 2 0\nv 0 2 0\n"
        mesh = Mesh.Mesh(self._write("convex.obj", verts + "f 1 2 3 4 5\n"))
        self.assertEqual(mesh.CountFacets, 3)
        self.assertAlmostEqual(mesh.Area, 5.0, 5)

    def testSegmentsSurviveSavingTheDocument(self):
        # PIT-P1307: only the kernel was written to the FCStd, segments (e.g. OBJ groups) were lost
        doc = FreeCAD.newDocument("MeshSegments")
        path = join(self.tmp, "segments.FCStd")
        try:
            mesh = Mesh.createBox(1, 1, 1)
            mesh.addSegment([0, 1, 2])
            mesh.addSegment([5, 7])
            doc.addObject("Mesh::Feature", "Box").Mesh = mesh
            doc.saveAs(path)
        finally:
            FreeCAD.closeDocument(doc.Name)
        doc = FreeCAD.openDocument(path)
        try:
            restored = doc.getObject("Box").Mesh
            self.assertEqual(restored.CountFacets, 12)
            self.assertEqual(restored.countSegments(), 2)
            self.assertEqual(sorted(restored.getSegment(0)), [0, 1, 2])
            self.assertEqual(sorted(restored.getSegment(1)), [5, 7])
        finally:
            FreeCAD.closeDocument(doc.Name)

    def testThreeMfObjectsStaySeparateOnInsert(self):
        # PIT-P1322: all objects of a 3MF file were merged into one mesh
        doc = FreeCAD.newDocument("ThreeMfOut")
        path = join(self.tmp, "two.3mf")
        try:
            first = doc.addObject("Mesh::Feature", "First")
            first.Mesh = Mesh.createBox(1, 1, 1)
            second = doc.addObject("Mesh::Feature", "Second")
            second.Mesh = Mesh.createSphere(1, 10)
            second.Placement.Base = FreeCAD.Vector(5, 0, 0)
            Mesh.export([first, second], path)
        finally:
            FreeCAD.closeDocument(doc.Name)
        doc = FreeCAD.newDocument("ThreeMfIn")
        try:
            Mesh.insert(path, doc.Name)
            meshes = [o for o in doc.Objects if o.isDerivedFrom("Mesh::Feature")]
            self.assertEqual(len(meshes), 2)
            counts = sorted(o.Mesh.CountFacets for o in meshes)
            self.assertEqual(counts[0], 12)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def _writeThreeMf(self, name, resources):
        import zipfile

        path = join(self.tmp, name)
        model = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<model unit="millimeter" xml:lang="en-US"'
            ' xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"'
            ' xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">\n'
            f"<resources>{resources}</resources>\n"
            '<build><item objectid="5"/></build>\n</model>\n'
        )
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels"'
                ' ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="model"'
                ' ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
            )
            archive.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Target="/3D/3dmodel.model" Id="rel0"'
                ' Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
                "</Relationships>",
            )
            archive.writestr("3D/3dmodel.model", model)
        return path

    THREE_MF_VERTICES = (
        '<vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/>'
        '<vertex x="0" y="1" z="0"/><vertex x="0" y="0" z="1"/></vertices>'
    )

    def _insertedFaceColors(self, path):
        doc = FreeCAD.newDocument("ThreeMfColour")
        try:
            Mesh.insert(path, doc.Name)
            (feature,) = [o for o in doc.Objects if o.isDerivedFrom("Mesh::Feature")]
            self.assertEqual(feature.Mesh.CountFacets, 4)
            self.assertIn("FaceColors", feature.PropertiesList)
            return [tuple(round(c, 2) for c in colour[:3]) for colour in feature.FaceColors]
        finally:
            FreeCAD.closeDocument(doc.Name)

    def testThreeMfTriangleColoursAreRead(self):
        # PIT-P1322: colours of a colour group, per triangle, with the object's as fallback
        path = self._writeThreeMf(
            "colour.3mf",
            '<m:colorgroup id="2"><m:color color="#FF0000"/><m:color color="#0000FF80"/>'
            '<m:color color="#00FF00FF"/></m:colorgroup>'
            f'<object id="5" type="model" pid="2" pindex="2"><mesh>{self.THREE_MF_VERTICES}'
            '<triangles><triangle v1="0" v2="2" v3="1" pid="2" p1="0"/>'
            '<triangle v1="0" v2="1" v3="3" pid="2" p1="1"/>'
            '<triangle v1="1" v2="2" v3="3"/>'
            '<triangle v1="0" v2="3" v3="2" p1="0"/></triangles></mesh></object>',
        )
        self.assertEqual(
            self._insertedFaceColors(path),
            [(1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)],
        )

    def testThreeMfBaseMaterialColoursTheObject(self):
        path = self._writeThreeMf(
            "material.3mf",
            '<basematerials id="1"><base name="a" displaycolor="#000000"/>'
            '<base name="b" displaycolor="#FF8000"/></basematerials>'
            f'<object id="5" type="model" pid="1" pindex="1"><mesh>{self.THREE_MF_VERTICES}'
            '<triangles><triangle v1="0" v2="2" v3="1"/><triangle v1="0" v2="1" v3="3"/>'
            '<triangle v1="1" v2="2" v3="3"/><triangle v1="0" v2="3" v3="2"/></triangles>'
            "</mesh></object>",
        )
        self.assertEqual(self._insertedFaceColors(path), [(1.0, 0.5, 0.0)] * 4)

    def testThreeMfKeepsCoordinatePrecision(self):
        mesh = Mesh.Mesh([(0.0, 0.0, 0.0), (12345.678, 0.0, 0.0), (0.0, 54321.123, 0.0)])
        path = join(self.tmp, "precision.3mf")
        mesh.write(path)
        back = Mesh.read(path)
        self.assertAlmostEqual(back.BoundBox.XMax, 12345.678, 2)
        self.assertAlmostEqual(back.BoundBox.YMax, 54321.123, 2)

    def testThreeMfUnitIsConvertedToMillimetres(self):
        import zipfile

        mesh = Mesh.Mesh([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
        plain = join(self.tmp, "plain.3mf")
        mesh.write(plain)
        inch = join(self.tmp, "inch.3mf")
        with zipfile.ZipFile(plain) as zin, zipfile.ZipFile(inch, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename.endswith(".model"):
                    text = data.decode("utf-8")
                    text = text.replace('unit="millimeter"', "")
                    text = text.replace("<model ", '<model unit="inch" ', 1)
                    data = text.encode("utf-8")
                zout.writestr(item, data)
        self.assertAlmostEqual(Mesh.read(inch).BoundBox.XLength, 2.0 * 25.4, 3)
        self.assertAlmostEqual(Mesh.read(plain).BoundBox.XLength, 2.0, 3)

    def testPlyPolygonsAreTriangulated(self):
        import struct

        verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)]
        header = (
            "ply\nformat {}\nelement vertex 4\nproperty float x\nproperty float y\n"
            "property float z\nelement face 1\nproperty list uchar uint vertex_indices\n"
            "end_header\n"
        )
        binary = join(self.tmp, "quad_binary.ply")
        with open(binary, "wb") as f:
            f.write(header.format("binary_little_endian 1.0").encode())
            for v in verts:
                f.write(struct.pack("<3f", *v))
            f.write(struct.pack("<B4I", 4, 0, 1, 2, 3))
        self.assertEqual(Mesh.read(binary).CountFacets, 2)

        body = ["0 0 0", "1 0 0", "1 1 0", "0 1 0", "4 0 1 2 3"]
        ascii_file = self._write(
            "quad_ascii.ply", header.format("ascii 1.0") + "\n".join(body) + "\n"
        )
        self.assertEqual(Mesh.read(ascii_file).CountFacets, 2)
