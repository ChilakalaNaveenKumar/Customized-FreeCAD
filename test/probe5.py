import FreeCAD, FreeCADGui as Gui
from PySide6 import QtWidgets, QtCore, QtGui
from pivy import coin
out=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/probe5.txt','w')
def p(*a): out.write(' '.join(str(x) for x in a)+'\n'); out.flush()
FreeCAD.ParamGet('User parameter:BaseApp/Preferences/View').SetString('NavigationStyle','Gui::RevitNavigationStyle')
def go():
    try:
        d=FreeCAD.newDocument('t'); Gui.activateWorkbench('DraftWorkbench')
        import Draft
        Draft.make_line(FreeCAD.Vector(0,0,0),FreeCAD.Vector(1000,0,0))
        Draft.make_line(FreeCAD.Vector(0,500,0),FreeCAD.Vector(1000,500,0))
        d.recompute(); Gui.updateGui(); Gui.SendMsgToActiveView('ViewFit'); Gui.updateGui()
        v=Gui.ActiveDocument.ActiveView
        def mcb(info):
            e=info.getEvent()
            if isinstance(e,coin.SoMouseButtonEvent): p('BTN',e.getButton(),e.getState(),e.getPosition().getValue(), e.wasShiftDown())
            else: p('MOVE',e.getPosition().getValue())
        v.addEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(),mcb)
        v.addEventCallbackPivy(coin.SoLocation2Event.getClassTypeId(),mcb)
        w=[x for x in Gui.getMainWindow().findChildren(QtWidgets.QWidget) if x.metaObject().className()=='Gui::View3DInventorViewer'][0]
        p('widget',w.size(),w.devicePixelRatioF(), 'vp', v.getSize())
        for pt in [(0,0,0),(1000,0,0),(0,500,0),(1000,500,0)]:
            p('PVP',pt,v.getPointOnViewport(FreeCAD.Vector(*pt)), v.getPointOnScreen(FreeCAD.Vector(*pt)))
        # find child that receives mouse: quarter widget viewport
        tgt=w
        for c in w.findChildren(QtWidgets.QWidget): p('child',c.metaObject().className(),c.size())
        vp=[c for c in w.findChildren(QtWidgets.QWidget) if c.metaObject().className()=='QWidget' or 'Viewport' in c.metaObject().className()]
        p('vps',[c.metaObject().className() for c in vp])
        # synthetic drag at logical coords
        def send(typ,x,y,btn,btns,target):
            pos=QtCore.QPointF(x,y)
            ev=QtGui.QMouseEvent(typ,pos,target.mapToGlobal(pos),btn,btns,QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(target,ev); Gui.updateGui()
        T=QtCore.QEvent
        target=vp[0] if vp else w
        p('TARGET',target.metaObject().className())
        L=QtCore.Qt.LeftButton
        send(T.MouseButtonPress,100,100,L,L,target)
        for i in range(1,6): send(T.MouseMove,100+i*30,100+i*20,QtCore.Qt.NoButton,L,target)
        send(T.MouseButtonRelease,250,200,L,QtCore.Qt.NoButton,target)
        p('sel',Gui.Selection.getSelection())
    except Exception:
        import traceback; p(traceback.format_exc())
    out.close(); Gui.getMainWindow().close()
QtCore.QTimer.singleShot(3000,go)
