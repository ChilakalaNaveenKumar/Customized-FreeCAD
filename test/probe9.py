import FreeCAD, FreeCADGui as Gui
from PySide6 import QtCore, QtWidgets, QtGui
o=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/probe9.txt','w')
def p(*a): o.write(' '.join(map(str,a))+'\n'); o.flush()
def go():
    c=Gui.Command.get('ACADFeel_Search')
    p('before', repr(c.getShortcut()), c.getInfo())
    acts=c.getAction(); p('actions',acts, [a.shortcut().toString() for a in acts])
    p('after', repr(c.getShortcut()))
    mw=Gui.getMainWindow()
    p('in mw actions', [a for a in acts if a in mw.actions()])
    p('shortcut ctx', [a.shortcutContext() for a in acts])
    o.close(); Gui.getMainWindow().close()
QtCore.QTimer.singleShot(4000,go)
