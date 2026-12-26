"""Mouse actions for the comparison. The read-only portion stays click-through."""
from PySide6.QtCore import Qt, QRectF, QTimer, QEasingCurve, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget, QPushButton, QHBoxLayout, QVBoxLayout, QSizePolicy
from catalog import SLOTS, HAND_SETS
from item_card import GOLD, WHITE
from visuals import font

# DESIGN.md / comparison
WIDTH, PAD, GAP, HEIGHT, RADIUS = 490, 16, 8, 36, 0
BASE, RIM, RULE = "#111417", "#997749", "#544b3f"
BUTTON, HOVER, PRESS = "#252422", "#34302a", "#49121a"
PRIMARY, ACTIVE, EDGE = "#702531", "#913542", "#d4a665"
PUSH, HOLD, RETURN, FADE = 80, 90, 450, 160


class Action(QPushButton):
    """Native button semantics with paint-only, interruptible press and hover."""
    def __init__(self,caption,primary=False):
        super().__init__(caption)
        self.primary=primary
        self.setFont(font(14,True))
        self.setFixedHeight(HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.motion=True
        self.depth=self.light=0.
        self.touch=None
        self.spring=QVariantAnimation(self)
        self.spring.valueChanged.connect(self._depth)
        self.fade=QVariantAnimation(self)
        self.fade.valueChanged.connect(self._light)
        self.delay=QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self._return)
        self.pressed.connect(self._press)
        self.released.connect(self._release)

    def _depth(self,value):
        self.depth=value
        self.update()

    def _light(self,value):
        self.light=value
        self.update()

    def _animate(self,fx,start,end,duration,curve=QEasingCurve.Type.OutCubic):
        fx.stop()
        fx.setDuration(duration)
        fx.setEasingCurve(curve)
        fx.setStartValue(start)
        fx.setEndValue(end)
        fx.start()

    def _press(self):
        if self.motion:
            self.delay.start(HOLD)
            self._animate(self.spring,self.depth,1.,PUSH)
        else:self._depth(1.)

    def _release(self):
        if not self.delay.isActive():self._return()

    def _return(self):
        if self.isDown():return
        if self.motion:self._animate(self.spring,self.depth,0.,RETURN,QEasingCurve.Type.OutBack)
        else:self._depth(0.)

    def reset(self):
        self.delay.stop()
        self.spring.stop()
        self.fade.stop()
        self.setDown(False)
        self.depth=self.light=0.
        self.touch=None
        self.update()

    def hideEvent(self,event):
        self.reset()
        super().hideEvent(event)

    def mousePressEvent(self,event):
        self.touch=event.position()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self,event):
        # The second click of a double click must not undo the first one.
        event.accept()

    def keyPressEvent(self,event):
        self.touch=None
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
            if not event.isAutoRepeat():self.click()
            return
        super().keyPressEvent(event)

    def enterEvent(self,event):
        super().enterEvent(event)
        if self.motion:self._animate(self.fade,self.light,1.,FADE)
        else:self._light(1.)

    def leaveEvent(self,event):
        super().leaveEvent(event)
        if self.motion:self._animate(self.fade,self.light,0.,FADE)
        else:self._light(0.)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(self.rect()).adjusted(1,1,-1,-1)
        if self.motion:
            amount=max(.015,min(.10,8/(r.width()+r.height())))*self.depth
            p.translate(r.center())
            p.scale(1-amount,1-amount)
            p.translate(-r.center())
        selected=self.primary or self.isChecked()
        if not self.isEnabled():
            p.setPen(QColor(RULE))
            p.drawRect(r)
            p.setFont(font(14,True))
            p.setPen(QColor("#858886"))
            p.drawText(r,Qt.AlignmentFlag.AlignCenter,self.text())
            p.end()
            return
        p.setPen(QPen(QColor(GOLD if self.hasFocus() or selected else EDGE),2 if self.hasFocus() else 1))
        p.setBrush(QColor(PRESS if self.isDown() else PRIMARY if self.primary else "#47331f" if self.isChecked() else BUTTON))
        p.drawRoundedRect(r,RADIUS,RADIUS)
        p.setPen(Qt.PenStyle.NoPen)
        if self.light or self.depth>0:
            overlay=QColor(ACTIVE if self.primary else HOVER)
            overlay.setAlphaF(min(1.,max(self.light,self.depth)))
            p.setBrush(overlay)
            inner=r.adjusted(1,1,-1,-1)
            p.drawRoundedRect(inner,RADIUS,RADIUS)
            if self.depth>0 and self.motion:
                glow=QRadialGradient(self.touch or r.center(),r.width()/2)
                tint=QColor(GOLD)
                tint.setAlphaF(.25*self.depth)
                glow.setColorAt(0,tint)
                tint.setAlpha(0)
                glow.setColorAt(1,tint)
                p.setBrush(glow)
                p.drawRoundedRect(inner,RADIUS,RADIUS)
        p.setFont(font(14,True))
        p.setPen(QColor(GOLD if selected else WHITE))
        caption=p.fontMetrics().elidedText(self.text(),Qt.TextElideMode.ElideRight,int(r.width())-10)
        p.drawText(r,Qt.AlignmentFlag.AlignCenter,caption)
        p.end()


class LootActions(QWidget):
    """Dock below ComparisonCard. Never take focus from the game."""
    hover=Signal(bool)
    choose=Signal(str)
    commit=Signal()
    dismiss=Signal()

    def __init__(self):
        f=Qt.WindowType
        super().__init__(None,f.Tool|f.WindowStaysOnTopHint|f.FramelessWindowHint|f.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAccessibleName("Надетая вещь в трекере")
        box=QVBoxLayout(self)
        box.setContentsMargins(PAD,GAP,PAD,PAD)
        box.setSpacing(GAP)
        navigation=QHBoxLayout()
        navigation.setSpacing(GAP)
        self.more=Action("Подробнее")
        self.previous=Action("Назад")
        self.next_page=Action("Далее")
        for b in (self.more,self.previous,self.next_page):
            b.setFixedHeight(26)
            navigation.addWidget(b,1)
        box.addLayout(navigation)
        self.set_picker=QWidget()
        sets=QHBoxLayout(self.set_picker)
        sets.setContentsMargins(0,0,0,0)
        sets.setSpacing(GAP)
        self.set_tabs={}
        for i,roman in enumerate(("I","II","III"),1):
            b=Action("Набор "+roman)
            b.setCheckable(True)
            b.clicked.connect(lambda _,n=i:self.choose.emit(self.hand+str(n)))
            sets.addWidget(b,1)
            self.set_tabs[i]=b
        box.addWidget(self.set_picker)
        self.picker=QWidget()
        self.slots=QHBoxLayout(self.picker)
        self.slots.setContentsMargins(0,0,0,0)
        self.slots.setSpacing(GAP)
        box.addWidget(self.picker)
        self.tabs={}
        row=QHBoxLayout()
        row.setSpacing(GAP)
        self.save=Action("",True)
        self.save.clicked.connect(self.commit.emit)
        self.cancel=Action("Закрыть")
        self.cancel.clicked.connect(self.dismiss.emit)
        row.addWidget(self.save,3)
        row.addWidget(self.cancel,1)
        box.addLayout(row)

    def set_motion(self,enabled):
        for b in (self.more,self.previous,self.next_page,self.save,self.cancel,*self.tabs.values(),*self.set_tabs.values()):
            b.motion=enabled
            if not enabled:b.reset()

    def show_page(self,card):
        page=card.page
        pages=card.details.pageCount()
        self.more.setText(f"Сводка   ·   {page}/{pages}" if page else
                          f"Подробнее   ·   скрыто строк: {card.hidden}" if card.hidden else "Подробнее и источники")
        self.previous.setVisible(bool(page))
        self.next_page.setVisible(bool(page))
        self.previous.setEnabled(page>1)
        self.next_page.setEnabled(page<pages)
        self.layout().activate()

    def undo_time(self,seconds):
        state=f"{seconds} с" if seconds is not None else "пауза"
        self.save.setText("Отменить замену  ·  "+state+self.shortcut)

    def configure(self,change,shortcut,tone,failed):
        index=HAND_SETS.get(change.slot)
        show_sets=bool(index) and not change.saved
        self.set_picker.setVisible(show_sets)
        if index:
            self.hand=change.slot[:-1]
            for i,b in self.set_tabs.items():
                b.setChecked(i==index)
                b.setText(("✓  " if b.isChecked() else "")+"Набор "+("I","II","III")[i-1])
        keys=[key for key in SLOTS if key in change.options and HAND_SETS.get(key)==index]
        if len(keys)<2:keys=[]
        if list(self.tabs)!=keys:
            for b in self.tabs.values():
                self.slots.removeWidget(b)
                b.hide()
                b.deleteLater()
            self.tabs={}
            for key in keys:
                b=Action(SLOTS[key][0])
                b.setMinimumWidth(0)
                b.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
                b.setCheckable(True)
                b.clicked.connect(lambda _,k=key:self.choose.emit(k))
                b.motion=self.save.motion
                self.slots.addWidget(b,1)
                self.tabs[key]=b
        for key,b in self.tabs.items():
            b.setChecked(key==change.slot)
            caption=SLOTS[key][0]
            if index:
                equipped=change.before.get(change.options[key][0].entry.identity)
                name=(equipped.display_name or equipped.unique or equipped.item) if equipped else ""
                caption=("Основная" if key.startswith("Weapon") else "Вторая")+"  ·  "+(name or "нет записи")
            b.setText(("✓  " if b.isChecked() else "")+caption)
            b.setAccessibleName(caption)
        pick=bool(keys) and not change.saved
        self.picker.setVisible(pick)
        caption="Отменить замену" if change.saved else "Сохранить как надетую"
        if show_sets:caption="Записать  ·  "+SLOTS[change.slot][0]
        elif pick:caption="Записать в «"+SLOTS[change.slot][0]+"»"
        if failed:caption="Повторить отмену" if change.saved else "Повторить запись"
        elif not change.saved and tone=="worse" and not (show_sets or pick):
            caption="Записать в трекер вручную"
        hint=("    Ctrl+Alt+Shift+F11" if change.saved else "    Ctrl+Alt+F11") if shortcut else ""
        reserve="  ·  пауза" if change.saved and not failed else ""
        if self.save.fontMetrics().horizontalAdvance(caption+reserve+hint)>(self.width()-2*PAD-GAP)*.75-2*GAP:hint=""
        self.shortcut=hint
        self.save.primary=bool(change.listing or failed or (not change.saved and tone in ("better","neutral")))
        self.save.setText(caption+hint)
        self.save.setAccessibleName(caption+" в трекере, "+SLOTS[change.slot][0]+hint)
        if change.listing:
            self.save.setText("Сравнить следующий лот")
            self.save.setAccessibleName("Сравнить следующий лот из буфера")
        self.setFixedHeight(PAD+GAP+26+GAP+HEIGHT+(HEIGHT+GAP)*(int(pick)+int(show_sets)))
        self.layout().activate()

    def enterEvent(self,event):
        super().enterEvent(event)
        self.hover.emit(True)

    def leaveEvent(self,event):
        super().leaveEvent(event)
        self.hover.emit(False)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor(BASE))
        p.setPen(QColor(RIM))
        p.drawRect(0,-1,self.width()-1,self.height())
        p.end()
