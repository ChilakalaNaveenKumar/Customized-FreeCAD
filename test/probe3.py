import FreeCAD, FreeCADGui as Gui
from PySide6 import QtWidgets, QtCore
out=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/probe3.txt','w')
def p(*a): out.write(' '.join(str(x) for x in a)+'\n'); out.flush()
def go():
    try:
        import pivy; from pivy import coin; p('pivy',pivy.__file__, coin.SoDB.getVersion())
        d=FreeCAD.newDocument('t'); Gui.activateWorkbench('DraftWorkbench')
        import Draft
        l=Draft.make_line(FreeCAD.Vector(0,0,0),FreeCAD.Vector(1000,0,0))
        d.recompute(); Gui.updateGui()
        v=Gui.ActiveDocument.ActiveView
        p([m for m in dir(v) if not m.startswith('_')])
        Gui.SendMsgToActiveView('ViewFit'); Gui.updateGui()
        p('size',v.getSize(), v.getPointOnViewport(FreeCAD.Vector(0,0,0)), v.getPointOnViewport(FreeCAD.Vector(1000,0,0)), v.getPointOnScreen(FreeCAD.Vector(0,0,0)))
        p('cam', v.getCameraType(), v.getCameraNode().getTypeId().getName())
        mw=Gui.getMainWindow()
        for w in mw.findChildren(QtWidgets.QWidget):
            n=w.metaObject().className()
            if 'View3D' in n or 'Quarter' in n or 'GraphicsView' in n: p('W',n,w.size(),w.parent().metaObject().className())
        p('NAVS', FreeCAD.ParamGet('User parameter:BaseApp/Preferences/View').GetString('NavigationStyle'))
        p([ (c, Gui.Command.get(c).getInfo().get('menuText')) for c in list(Gui.listCommands())[:3]])
        p(Gui.Command.get('Std_Delete').getInfo())
        p(sorted({(Gui.Command.get(c).getShortcut()) for c in Gui.listCommands()}))
    except Exception as e:
        import traceback; p(traceback.format_exc())
    out.close(); mw.close() if False else Gui.getMainWindow().close()
QtCore.QTimer.singleShot(3000,go)
