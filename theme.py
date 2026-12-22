"""Desktop surface styles and reusable navigation for PoE2Track."""
import re
from html import escape
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPixmap, QPainter, QIcon, QPen, QColor, QLinearGradient, QPolygonF
from PySide6.QtWidgets import QPushButton, QSizePolicy
from visuals import ART, GOLD, WHITE, GRAY, MINT, font, write, sprite

STYLE="""
QWidget {font-family:"Segoe UI";font-size:14px;color:#f1ede4;selection-background-color:#614832;}
QWidget#app, QWidget#board {background:#121518;}
QDialog, QMessageBox, QInputDialog {background:#15191c;}
QFrame#card, QFrame#hud {background:#1b1f22;border:1px solid #695940;}
QFrame#rail {background:#171b1e;border-right:1px solid #594d3c;}
QFrame#mast {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #202326,stop:1 #15191c);border-bottom:1px solid #594d3c;}
QFrame#inspect {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #212427,stop:.36 #191c1f,stop:1 #171a1d);border-left:1px solid #594d3c;}
QFrame#rule {background:#46433b;}
QPushButton, QComboBox, QLineEdit, QPlainTextEdit {background:#252422;color:#f0dfc2;border:1px solid #715f46;padding:7px 10px;}
QLineEdit,QPlainTextEdit {background:#0e1114;color:#f1ede4;border-color:#494945;}
QPushButton {font-weight:600;}
QPushButton:hover, QComboBox:hover {background:#34302a;border-color:#bd9863;color:#ffdea4;}
QPushButton:pressed {background:#181818;}
QPushButton:checked,QPushButton#railLink:checked {background:#403323;border-color:#ae8957;color:#ffda87;}
QPushButton#mode {padding:6px 7px;font-size:14px;}
QPushButton#mode[choice="ok"]:checked {background:#22362b;border-color:#76987e;color:#b1e1b5;}
QPushButton#mode[choice="need"]:checked {background:#402b2a;border-color:#dc8975;color:#ffb49d;}
QPushButton#primary {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #842e37,stop:1 #551822);color:#fff1d2;border:1px solid #c18a51;}
QPushButton#primary:hover {background:#913542;}
QPushButton#primary:pressed {background:#49121a;}
QPushButton#flat,QPushButton#railLink {color:#ced0cc;padding:5px 8px;background:transparent;border:1px solid transparent;font-weight:400;}
QPushButton#railLink {text-align:left;padding-left:14px;font-size:15px;}
QPushButton#flat:hover,QPushButton#railLink:hover {color:#ffda87;background:#292826;}
QPushButton:focus,QPushButton#flat:focus,QPushButton#railLink:focus,QPushButton#primary:focus,QComboBox:focus,QLineEdit:focus {border-color:#f1cb85;}
QPushButton:disabled,QPushButton#primary:disabled,QPushButton#railLink:disabled,QComboBox:disabled {color:#858886;background:#191c1f;border-color:#363836;}
QComboBox {padding-right:20px;background:#191b1d;}
QComboBox QAbstractItemView,QListWidget,QMenu {background:#191c1f;color:#f1ede4;outline:none;border:1px solid #544b3f;selection-background-color:#493824;}
QListWidget::item {padding:6px;border-bottom:1px solid #36383a;}
QMenu::item {padding:7px 22px;}
QMenu::item:selected {background:#493824;}
QSlider::groove:horizontal {height:4px;background:#49443c;}
QSlider::sub-page:horizontal {background:#d2ae76;}
QSlider::handle:horizontal {background:#f5d399;border:1px solid #aa8757;width:13px;border-radius:7px;margin:-5px 0;}
QScrollArea,QTextBrowser {background:transparent;border:none;}
QScrollBar:vertical {width:8px;background:transparent;margin:0;}
QScrollBar::handle:vertical {background:#76634a;min-height:30px;}
QScrollBar::handle:vertical:hover {background:#b18a56;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
QToolTip {color:#f1e5d4;background:#191c1f;border:1px solid #946635;padding:6px;}
"""


def glyph(kind):
    icon=QPixmap(44,44)
    icon.fill(Qt.GlobalColor.transparent)
    p=QPainter(icon)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(22,22)
    p.scale(2,2)
    p.setPen(QPen(QColor(GOLD),1.4,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    def path(*points):
        p.drawPolyline(QPolygonF([QPointF(x,y) for x,y in points]))
    if kind=="book":
        p.drawRect(-8,-8,13,14)
        path((-7,7),(-6,9),(8,9),(8,-5))
        for y in (-4,0):p.drawLine(-4,y,1,y)
    elif kind=="overlay":
        p.drawRect(-9,-7,18,14)
        p.drawRect(-6,-4,8,8)
        for y in (-3,0):p.drawLine(4,y,6,y)
    elif kind=="settings":
        for r in (7,2):p.drawEllipse(QPointF(),r,r)
        for _ in range(8):
            p.rotate(45)
            p.drawLine(0,7,0,10)
    elif kind=="pin":
        path((-4,-9),(4,-9),(3,-7),(3,-2),(6,2),(-6,2),(-3,-2),(-3,-7),(-4,-9))
        p.drawLine(0,2,0,9)
    elif kind=="data":
        for y in (-5,0,5):path((-8,y),(0,y+4),(8,y))
        path((-8,-5),(0,-9),(8,-5))
    p.end()
    return QIcon(icon)


class RailButton(QPushButton):
    """Native focus, keyboard and accessibility with separate right-aligned counts."""
    def __init__(self,callback,image=None):
        super().__init__()
        self.image=image
        self.setCheckable(image is not None)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.clicked.connect(lambda _:callback())
        self.setAutoDefault(False)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w,h=self.width(),self.height()
        wide=w>=222
        inset=20 if wide else 9
        if self.isChecked():
            fill=QLinearGradient(0,0,w,0)
            for x,c in [(0,"#302a22"),(.55,"#3a3225"),(1,"#242323")]:fill.setColorAt(x,QColor(c))
            p.fillRect(self.rect(),fill)
            for y in (0,h-1):p.fillRect(0,y,w,1,QColor("#766043"))
        elif self.underMouse():
            p.fillRect(self.rect(),QColor("#292826"))
        if self.image is not None:
            size=36 if wide else 26
            sprite(p,self.image,inset+size/2,h/2,size)
            title,_,count=self.text().partition("    ")
            tone=GOLD if self.isChecked() else WHITE
            start=inset+size+(12 if wide else 5)
            n=16 if wide else 13
            p.setFont(font(n-2 if wide else 12))
            p.setPen(QColor(GOLD if self.isChecked() else GRAY))
            span=p.fontMetrics().horizontalAdvance(count)
            p.drawText(QRectF(w-span-inset-1,0,span+1,h),Qt.AlignmentFlag.AlignCenter,count)
            write(p,start,0,w-span-inset-start-3,h,title,tone,n,self.isChecked())
        else:
            self.paint_portrait(p,w,h,inset)
        if self.hasFocus() or self.isDown():
            p.setPen(QColor(GOLD))
            p.drawRect(self.rect().adjusted(0,0,-1,-1))
        p.end()


class Portrait(RailButton):
    def __init__(self,callback):
        super().__init__(callback)
        self.art=QPixmap(str(ART/"background-duelist.webp")).copy(274,212,1057,1057)
        self.setAccessibleName("Мой персонаж")
        self.name=self.level=""

    def paint_portrait(self,p,w,h,inset):
        p.drawPixmap(QRectF(0,0,w,h),self.art,QRectF(0,0,1057,1057*h/w))
        fade=QLinearGradient(0,0,0,h)
        for y,c in [(0,"#2013171a"),(.42,"#0013171a"),(.73,"#d414191c"),(1,"#ff15191c")]:
            fade.setColorAt(y,QColor(c))
        p.fillRect(self.rect(),fade)
        p.fillRect(0,0,w,1,QColor("#69573e"))
        p.setPen(QColor(WHITE))
        f=font(26 if w>=222 else 21)
        f.setFamily("Constantia")
        p.setFont(f)
        name=p.fontMetrics().elidedText(self.name,Qt.TextElideMode.ElideRight,w-2*inset)
        p.drawText(QRectF(inset,h-78,w-2*inset,40),Qt.AlignmentFlag.AlignVCenter,name)
        write(p,inset,h-38,w-2*inset-15,26,self.level,GOLD if self.underMouse() else WHITE,15)
        p.setPen(QPen(QColor(GOLD),1.6))
        x=w-inset-8
        p.drawPolyline(QPolygonF([QPointF(x-5,h-28),QPointF(x,h-23),QPointF(x+5,h-28)]))


def comparison_table(affixes):
    """Compact only the formats the existing comparison can express unambiguously."""
    def cells(values,color):
        return "<tr>"+"".join(
            f'<td align="{align}" style="color:{color};border-bottom:1px solid #393a39">{escape(value)}</td>'
            for align,value in zip(("left","right","right"),values))+"</tr>"
    rows=[]
    for affix in affixes:
        line=affix.comparison
        m=re.fullmatch(r"([+-]?\d+(?:[.–]\d+)?%?)(?: → ([+-]?\d+(?:[.–]\d+)?%?))? (.+)",line)
        if not m or "→" in m[3] or not affix.weight:
            return ""
        stat=m[3]
        rows.append(cells((stat[:1].upper()+stat[1:],m[1] if affix.found else "—",m[2] or m[1]),
                          MINT if affix.met else GOLD if affix.found else WHITE))
    if not rows:return ""
    return ('<table width="100%" cellspacing="0" cellpadding="6" style="border-collapse:collapse">'
            +cells(("Свойство","Надето","Цель"),GRAY)+"".join(rows)+"</table>")
