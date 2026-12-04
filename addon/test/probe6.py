import FreeCAD, FreeCADGui as Gui
from PySide6 import QtCore
def go():
    Gui.activateWorkbench('DraftWorkbench'); Gui.updateGui()
    with open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/draftcmds.txt','w') as f:
        for c in sorted(Gui.listCommands()):
            if c.startswith('Draft_'):
                i=Gui.Command.get(c).getInfo(); f.write('%s|%s|%s\n'%(c,i.get('menuText'),i.get('toolTip','').replace('\n',' ')[:80]))
    Gui.getMainWindow().close()
QtCore.QTimer.singleShot(3000,go)
