"""User-initiated text drops. The widget never polls the browser or clipboard."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout


class TradeDrop(QFrame):
    dropped = Signal(str)
    closed = Signal()

    def __init__(self):
        flags = Qt.WindowType
        super().__init__(None, flags.Tool | flags.FramelessWindowHint |
                         flags.WindowStaysOnTopHint | flags.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("PoE2Track · Сравнение лота")
        self.setObjectName("tradeDrop")
        self.setFixedSize(282,102)
        self.setAcceptDrops(True)
        self._offset = None
        self._placed = False
        self.setStyleSheet("""
            QFrame#tradeDrop {background:#15191c;border:1px solid #93774f}
            QFrame#tradeDrop[ready="true"] {background:#21382f;border:2px solid #b6dcac}
            QLabel {background:transparent}
            QPushButton#small {font-size:16px;padding:0;color:#e4c28a;background:transparent;border:0}
            QPushButton#small:hover {background:#493329;color:white}
        """)
        box = QVBoxLayout(self)
        box.setContentsMargins(10,5,10,7)
        box.setSpacing(3)
        header = QHBoxLayout()
        header.setSpacing(2)
        box.addLayout(header)
        title = QLabel("⠿   PoE2Track   /   Trade")
        title.setStyleSheet("color:#e4c28a;font:16px Constantia")
        title.setCursor(Qt.CursorShape.SizeAllCursor)
        title.setToolTip("Перетащите за заголовок, чтобы переместить окно")
        header.addWidget(title,1)
        self.help = QPushButton("?")
        hide = QPushButton("×")
        for b, tip in ((self.help,"Как выделить предмет одним щелчком"),(hide,"Закрыть панель")):
            b.setObjectName("small")
            b.setFixedSize(26,24)
            b.setAccessibleName(tip)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            header.addWidget(b)
        hide.clicked.connect(self.close)
        self.hint = QLabel()
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setStyleSheet("color:#e6dfd0;font-size:13px")
        box.addWidget(self.hint)
        self.compare = QPushButton("Сравнить из буфера")
        self.compare.setObjectName("primary")
        self.compare.setCursor(Qt.CursorShape.PointingHandCursor)
        box.addWidget(self.compare)
        self._highlight(False)

    def present(self, area, right):
        if not self._placed or not any(screen.availableGeometry().contains(self.frameGeometry().center())
                                       for screen in QGuiApplication.screens()):
            x = area.right()-self.width()-24 if right else area.left()+24
            self.move(x,area.bottom()-self.height()-36)
            self._placed=True
        self.show()
        self.raise_()

    def closeEvent(self,event):
        self.closed.emit()
        super().closeEvent(event)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self._offset=event.globalPosition().toPoint()-self.pos()
            event.accept()

    def mouseMoveEvent(self,event):
        if self._offset is None or not event.buttons() & Qt.MouseButton.LeftButton:return
        point=event.globalPosition().toPoint()
        screen=QGuiApplication.screenAt(point)
        if screen:
            rect=screen.availableGeometry()
            pos=point-self._offset
            self.move(max(rect.left(),min(pos.x(),rect.right()-self.width()+1)),
                      max(rect.top(),min(pos.y(),rect.bottom()-self.height()+1)))

    def mouseReleaseEvent(self,event):
        self._offset=None

    def _highlight(self,on):
        self.setProperty("ready",on)
        self.style().unpolish(self)
        self.style().polish(self)
        self.hint.setText("Отпустите для сравнения" if on else "Перетащите сюда текст лота")
        self.update()

    @staticmethod
    def _accept(event):
        mime=event.mimeData()
        if mime.hasText() and not mime.hasUrls() and event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            return True
        event.ignore()
        return False

    def dragEnterEvent(self,event):
        self._highlight(self._accept(event))

    def dragLeaveEvent(self,event):
        self._highlight(False)
        event.accept()

    def dropEvent(self,event):
        self._highlight(False)
        if self._accept(event):
            self.dropped.emit(event.mimeData().text())
