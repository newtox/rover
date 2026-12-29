import io

from PySide6 import QtCore, QtGui, QtWidgets

from ..i18n import tr
from .icons import icon

try:
    import segno
except ImportError:
    segno = None

PIN_SECONDS = 300


def qr_pixmap(text, scale=6):
    """The text as a QR code, or None if segno isn't installed."""
    if segno is None:
        return None
    out = io.BytesIO()
    segno.make(text, error="m").save(out, kind="png", scale=scale, border=3)
    px = QtGui.QPixmap()
    px.loadFromData(out.getvalue())
    return px


class PairDialog(QtWidgets.QDialog):
    """Shows the QR code, the address and the PIN. Devices can only connect while this is open.
    It closes when a new device has connected.
    """

    def __init__(self, parent, pairing, address):
        super().__init__(parent)
        self.pairing = pairing
        self.known = {device["id"] for device in pairing.deck.cfg["devices"]}
        self.setWindowTitle(tr("Connect device"))
        box = QtWidgets.QVBoxLayout(self)
        box.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetFixedSize)
        box.setSpacing(12)
        center = QtCore.Qt.AlignmentFlag.AlignCenter
        pin = pairing.open()
        code = qr_pixmap(f"{address}/#{pin}")
        hint = tr("Scan the code with your phone. Both have to be in the same network.") if code else tr(
            "Open this address in the browser of your phone. Both have to be in the same network.")
        for text, name, widget in ((hint, "", None), ("", "", code), (address, "address", None),
                                   (tr("PIN"), "sub", None), (pin, "pin", None)):
            label = QtWidgets.QLabel(text)
            label.setObjectName(name)
            label.setAlignment(center)
            label.setWordWrap(not name)
            if name in ("address", "pin"):
                label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            if widget is not None:
                label.setPixmap(widget)
            if text or widget is not None:
                box.addWidget(label)
        self.setMinimumWidth(380)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._check)
        self.timer.start(300)
        QtCore.QTimer.singleShot(PIN_SECONDS * 1000, self, self.reject)

    def _check(self):
        """Closes when a device has connected, or when the PIN was used up by wrong tries."""
        if any(device["id"] not in self.known for device in self.pairing.deck.cfg["devices"]):
            self.accept()
        elif not self.pairing.pin:
            self.timer.stop()
            QtWidgets.QMessageBox.warning(self, tr("Connect device"), tr("Too many wrong PINs. Try again in a minute."))
            self.reject()

    def done(self, result):
        self.timer.stop()
        self.pairing.close()
        super().done(result)


class DevicesDialog(QtWidgets.QDialog):
    """Lists the paired devices, with what they may do and a button to remove them."""

    def __init__(self, parent, pairing, server):
        super().__init__(parent)
        self.pairing, self.server = pairing, server
        self.setWindowTitle(tr("Devices"))
        self.setMinimumWidth(460)
        self.box = QtWidgets.QVBoxLayout(self)
        self.box.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetFixedSize)
        self.rows = QtWidgets.QWidget()
        self.box.addWidget(self.rows)
        close = QtWidgets.QPushButton(tr("Close"))
        close.clicked.connect(self.accept)
        self.box.addWidget(close, 0, QtCore.Qt.AlignmentFlag.AlignRight)
        self._fill()

    def _fill(self):
        rows = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(rows)
        grid.setHorizontalSpacing(14)
        grid.setColumnStretch(0, 1)
        connected = self.server.connected()
        devices = [dict(device) for device in self.pairing.deck.cfg["devices"]]
        if not devices:
            grid.addWidget(QtWidgets.QLabel(tr("No device is connected yet.")), 0, 0)
        for row, device in enumerate(devices):
            state = tr("connected now") if device["id"] in connected else tr("since {date}", date=device["added"])
            name = QtWidgets.QLabel(f"{device['name']}\n{state}")
            edit = QtWidgets.QCheckBox(tr("May edit"))
            edit.setChecked(device["edit"])
            edit.setToolTip(tr("Without this, the device can only press buttons."))
            edit.toggled.connect(lambda on, d=device["id"]: self.pairing.set_edit(d, on))
            remove = QtWidgets.QPushButton(icon("trash"), tr("Remove"))
            remove.setAutoDefault(False)
            remove.clicked.connect(lambda _=False, d=device["id"]: self._remove(d))
            for column, widget in enumerate((name, edit, remove)):
                grid.addWidget(widget, row, column)
        self.box.replaceWidget(self.rows, rows)
        self.rows.deleteLater()
        self.rows = rows

    def _remove(self, device_id):
        self.pairing.remove(device_id)
        self._fill()
