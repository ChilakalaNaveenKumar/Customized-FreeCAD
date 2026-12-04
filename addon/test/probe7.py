import sys, FreeCAD, FreeCADGui as Gui
from PySide6 import QtCore
def go():
    o=open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/probe7.txt','w')
    o.write('mods %s\n'%[m for m in sys.modules if 'acad' in m.lower()])
    o.write('cmds %s\n'%[c for c in Gui.listCommands() if c.startswith('ACAD')])
    o.write('path %s\n'%[x for x in sys.path if 'AutoCAD' in x])
    try:
        exec(open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/AutoCADFeel/InitGui.py').read())
    except Exception:
        import traceback; o.write(traceback.format_exc())
    o.close(); Gui.getMainWindow().close()
QtCore.QTimer.singleShot(3000,go)
