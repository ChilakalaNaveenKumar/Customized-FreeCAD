import FreeCAD, FreeCADGui as Gui
from PySide6 import QtCore
def go():
    with open('/Users/chilakalanaveenkumar/workarea/ai-cad/addon/test/cmds.txt','w') as f:
        for c in sorted(Gui.listCommands()):
            i=Gui.Command.get(c).getInfo(); f.write('%s|%s|%s\n'%(c,i.get('menuText'),i.get('shortcut')))
        Gui.activateWorkbench('DraftWorkbench'); Gui.updateGui()
        f.write('--- after draft\n')
        for c in sorted(Gui.listCommands()):
            if c.startswith(('Draft','Arch','BIM','Measure','Part_Measure')): f.write(c+'\n')
    Gui.getMainWindow().close()
QtCore.QTimer.singleShot(3000,go)
