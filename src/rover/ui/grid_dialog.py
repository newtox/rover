from PySide6 import QtWidgets

from ..config import MAX_SIDE
from ..i18n import tr


class GridDialog(QtWidgets.QDialog):
    """Asks for a grid of any size."""

    def __init__(self, parent, shape):
        super().__init__(parent)
        self.setWindowTitle(tr("Own grid"))
        box = QtWidgets.QVBoxLayout(self)
        box.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetFixedSize)
        box.setSpacing(12)
        form = QtWidgets.QFormLayout()
        self.sides = []
        for label, value in zip((tr("Rows"), tr("Columns")), shape, strict=True):
            side = QtWidgets.QSpinBox()
            side.setRange(1, MAX_SIDE)
            side.setValue(value)
            side.setMinimumWidth(110)
            form.addRow(label, side)
            self.sides.append(side)
        box.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox()
        save = buttons.addButton(tr("Save"), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        buttons.addButton(tr("Cancel"), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def shape(self):
        """The chosen rows and columns."""
        return [side.value() for side in self.sides]
