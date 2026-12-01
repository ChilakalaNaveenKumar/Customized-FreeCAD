import sys, FreeCAD, FreeCADGui as Gui
from PySide6 import QtCore
import faulthandler; fh=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/fault8.txt','w'); faulthandler.enable(fh)
o=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/probe8.txt','w')
def p(*a): o.write(' '.join(map(str,a))+'\n'); o.flush()
def go():
    from pivy import coin
    d=FreeCAD.newDocument('x'); Gui.updateGui()
    v=Gui.ActiveDocument.ActiveView
    from acadfeel import overlay
    ov=overlay.Overlay(v)
    p('build'); w,h=v.getSize(); r=ov._build(w,h); p('built')
    cam=coin.SoOrthographicCamera()
    p('A'); ov.coords=coin.SoCoordinate3()
    p('B'); ov.coords.point.setValues(0,4,[(0,0,0),(1,0,0),(1,1,0),(0,1,0)]); p('setValues ok')
    ov.show((100,100),(400,300),False); p('show ok'); Gui.updateGui(); p('upd ok')
    v.saveImage('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/ov.png',800,500,'Current'); p('saved')
    ov.show((400,300),(100,100),True); v.saveImage('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/ov2.png',800,500,'Current'); p('saved2')
    ov.hide(); p('hidden')
    FreeCAD.closeDocument('x'); o.close(); Gui.getMainWindow().close()
QtCore.QTimer.singleShot(3000,go)
