"""Selection rectangle drawn in the Coin scene graph (blue solid = window, green dashed = crossing)."""
from pivy import coin

BLUE = (0.25, 0.5, 1.0)
GREEN = (0.2, 0.8, 0.3)


class Overlay:
    def __init__(self, view):
        self.view = view
        self.root = None

    def _build(self, w, h):
        root = coin.SoAnnotation()
        cam = coin.SoOrthographicCamera()
        cam.position.setValue(0, 0, 1)
        cam.nearDistance.setValue(0.5)
        cam.farDistance.setValue(2)
        cam.height.setValue(h)
        cam.aspectRatio.setValue(w / float(h))
        cam.viewportMapping.setValue(coin.SoCamera.ADJUST_CAMERA)
        root.addChild(cam)
        lm = coin.SoLightModel()
        lm.model.setValue(coin.SoLightModel.BASE_COLOR)
        root.addChild(lm)
        fsep = coin.SoSeparator()
        self.fill_mat = coin.SoMaterial()
        self.fill_mat.transparency.setValue(0.82)
        fsep.addChild(self.fill_mat)
        self.coords = coin.SoCoordinate3()
        fsep.addChild(self.coords)
        fill = coin.SoFaceSet()
        fill.numVertices.setValue(4)
        fsep.addChild(fill)
        root.addChild(fsep)
        lsep = coin.SoSeparator()
        self.line_mat = coin.SoMaterial()
        lsep.addChild(self.line_mat)
        self.style = coin.SoDrawStyle()
        self.style.lineWidth.setValue(1.5)
        lsep.addChild(self.style)
        self.lcoords = coin.SoCoordinate3()
        lsep.addChild(self.lcoords)
        ls = coin.SoLineSet()
        ls.numVertices.setValue(5)
        lsep.addChild(ls)
        root.addChild(lsep)
        return root

    def show(self, p0, p1, crossing):
        w, h = self.view.getSize()
        if self.root is None:
            self.root = self._build(w, h)
            self.view.getSceneGraph().addChild(self.root)
        x0, y0 = p0[0] - w / 2.0, p0[1] - h / 2.0
        x1, y1 = p1[0] - w / 2.0, p1[1] - h / 2.0
        quad = [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)]
        self.coords.point.setValues(0, 4, quad)
        self.lcoords.point.setValues(0, 5, quad + [quad[0]])
        col = GREEN if crossing else BLUE
        self.fill_mat.diffuseColor.setValue(*col)
        self.line_mat.diffuseColor.setValue(*col)
        self.style.linePattern.setValue(0xF0F0 if crossing else 0xFFFF)

    def hide(self):
        if self.root is not None:
            try:
                self.view.getSceneGraph().removeChild(self.root)
            except Exception:
                pass
            self.root = None
