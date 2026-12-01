import FreeCAD, FreeCADGui as Gui
from PySide6 import QtWidgets, QtCore
out=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/probe.txt','w')
def p(*a): out.write(' '.join(str(x) for x in a)+'\n'); out.flush()
def go():
    cmds=Gui.listCommands()
    p('NCMDS',len(cmds)); p('SEARCHish',[c for c in cmds if any(k in c.lower() for k in ('search','find','command'))])
    p('USERHOME',FreeCAD.getUserAppDataDir(),FreeCAD.getUserConfigDir(),FreeCAD.getConfigDirectory() if hasattr(FreeCAD,'getConfigDirectory') else '')
    p('VER',FreeCAD.Version())
    mw=Gui.getMainWindow()
    p('SHORTCUT', [ (c,Gui.Command.get(c).getShortcut()) for c in ('Std_Delete','Std_Undo','Std_ViewFitAll','Std_Redo')])
    for w in mw.findChildren(QtWidgets.QLineEdit):
        p('LE',w.objectName(),w.placeholderText(),w.parent().__class__.__name__)
    for nm in ('NavigationStyle','ZoomAtCursor','InvertZoom','ZoomStep','PickRadius','NewDocumentCameraOrientation','RotationMode','SelectionStyle','ShowNaviCube','Gesture'):
        pg=FreeCAD.ParamGet('User parameter:BaseApp/Preferences/View')
        p(nm,pg.GetContents() and [x for x in pg.GetContents() if x[1]==nm])
    p('NAVSTYLES', Gui.listNavigationStyles() if hasattr(Gui,'listNavigationStyles') else 'n/a')
    p('GUIATTRS',[a for a in dir(Gui) if 'avig' in a or 'earch' in a])
    out.close(); mw.close()
QtCore.QTimer.singleShot(3000,go)
