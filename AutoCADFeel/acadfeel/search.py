"""Command search popup (Ctrl+K): filter box over every registered command."""
from PySide import QtCore, QtGui, QtWidgets

import FreeCADGui as Gui

from . import catalog, fuzzy, runner


class SearchDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent, QtCore.Qt.Popup)
        self.setMinimumWidth(560)
        lay = QtWidgets.QVBoxLayout(self)
        self.edit = QtWidgets.QLineEdit()
        self.edit.setPlaceholderText("Search commands...")
        self.list = QtWidgets.QListWidget()
        lay.addWidget(self.edit)
        lay.addWidget(self.list)
        self.edit.textChanged.connect(self.refill)
        self.edit.returnPressed.connect(self.run_current)
        self.list.itemActivated.connect(lambda _i: self.run_current())
        self.edit.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QtCore.QEvent.KeyPress:
            if ev.key() in (QtCore.Qt.Key_Down, QtCore.Qt.Key_Up):
                step = 1 if ev.key() == QtCore.Qt.Key_Down else -1
                row = max(0, min(self.list.count() - 1, self.list.currentRow() + step))
                self.list.setCurrentRow(row)
                return True
        return super().eventFilter(obj, ev)

    def refill(self, text=""):
        self.list.clear()
        found = fuzzy.rank(text, catalog.entries(), limit=30) if text.strip() else []
        for name, menu, tip, sc in found:
            item = QtWidgets.QListWidgetItem("%s    [%s]%s" % (menu or name, name, "   " + sc if sc else ""))
            item.setData(QtCore.Qt.UserRole, name)
            item.setToolTip(tip)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def run_current(self):
        item = self.list.currentItem()
        if item is None:
            return
        name = item.data(QtCore.Qt.UserRole)
        self.close()
        QtCore.QTimer.singleShot(0, lambda: runner.run_command(name))

    def popup(self):
        mw = Gui.getMainWindow()
        geo = mw.geometry()
        self.move(geo.center().x() - self.width() // 2, geo.top() + 90)
        self.edit.clear()
        self.refill("")
        self.show()
        self.edit.setFocus()


_dlg = None


def show():
    global _dlg
    if _dlg is None:
        _dlg = SearchDialog(Gui.getMainWindow())
    _dlg.popup()
