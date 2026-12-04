import FreeCAD, FreeCADGui as Gui
from PySide6 import QtWidgets, QtCore
out=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/probe2.txt','w')
def p(*a): out.write(' '.join(str(x) for x in a)+'\n'); out.flush()
def go():
    mw=Gui.getMainWindow()
    for w in mw.findChildren(QtWidgets.QLineEdit):
        a=w; chain=[]
        while a: chain.append(a.__class__.__name__+':'+a.objectName()); a=a.parent()
        p('LE',w.placeholderText(),chain[:5], w.isVisible())
    for a in mw.findChildren(QtWidgets.QAction) if hasattr(QtWidgets,'QAction') else []: pass
    from PySide6 import QtGui
    for a in mw.findChildren(QtGui.QAction):
        t=a.text()
        if 'earch' in t or 'ommand' in t: p('ACT',a.objectName(),t,a.shortcut().toString())
    QtCore.QTimer.singleShot(1500,go2)
    Gui.runCommand('Std_DlgPreferences')
def go2():
    p('TOP',[(d.metaObject().className(),d.windowTitle()) for d in QtWidgets.QApplication.topLevelWidgets()])
    for dlg in QtWidgets.QApplication.topLevelWidgets():
        if dlg.metaObject().className().endswith('DlgPreferences') or 'Preferences' in dlg.windowTitle():
            for w in dlg.findChildren(QtWidgets.QWidget):
                pe=w.property('prefEntry')
                if pe in ('NavigationStyle','OrbitStyle','RotationMode','NewDocumentCameraOrientation','ZoomAtCursor','InvertZoom','ZoomStep','PickRadius','NewDocumentCameraScale','CubeSize') or (pe and 'ick' in str(pe)):
                    items=[ (w.itemText(i),w.itemData(i)) for i in range(w.count())] if isinstance(w,QtWidgets.QComboBox) else ''
                    p('PREF',pe,w.property('prefPath'),w.metaObject().className(),items)
            for w in dlg.findChildren(QtWidgets.QWidget):
                pe=w.property('prefEntry')
                if pe and ('ick' in str(pe) or 'Select' in str(pe) or 'Radius' in str(pe)): p('PICK',pe,w.property('prefPath'))
    out.close(); Gui.getMainWindow().close()
QtCore.QTimer.singleShot(3000,go)
