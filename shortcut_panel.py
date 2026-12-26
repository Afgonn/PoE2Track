"""Settings for Windows global shortcuts. Editing a draft never dispatches a command."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import hotkeys
from visuals import GOLD, GRAY, MINT

NAMES={
    "overlay":"Показать / скрыть оверлей", "editor":"Отметить прогресс",
    "compact":"Сменить вид оверлея", "section":"Сменить раздел", "next":"Следующая цель",
    "quick":"Быстрая проверка", "trade":"Сравнить лот",
    "save":"Записать вещь", "undo":"Отменить замену",
}
RED="#ff9988"


class ShortcutPanel(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        self.setObjectName("hotkeyDialog")
        self.setWindowTitle("Горячие клавиши")
        area=self.screen().availableGeometry()
        small=area.height()<650
        box=QVBoxLayout(self)
        pad=14 if small else 22
        box.setContentsMargins(pad,pad,pad,pad)
        box.setSpacing(6 if small else 12)
        top=QHBoxLayout()
        title=QLabel("Горячие клавиши")
        title.setStyleSheet("font:25px Constantia;color:"+GOLD)
        top.addWidget(title,1)
        self.recheck=QPushButton("Проверить заново")
        self.recheck.setObjectName("flat")
        self.recheck.clicked.connect(self.check)
        top.addWidget(self.recheck)
        box.addLayout(top)
        body=QWidget()
        grid=QGridLayout(body)
        grid.setContentsMargins(10,0,10,0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(3 if small else 6)
        grid.setColumnStretch(0,1)
        grid.setColumnMinimumWidth(3,197)
        for column,name in enumerate(("Команда","Модификаторы","Клавиша","Состояние")):
            heading=QLabel(name)
            heading.setStyleSheet("color:"+GOLD+";font-size:13px;border-bottom:1px solid #554b3b;padding-bottom:3px")
            grid.addWidget(heading,0,column)
        self.fields={}
        self.enabled={}
        self.states={}
        for i,(name,caption) in enumerate(NAMES.items(),1):
            if name in ("quick","trade"):
                label=QCheckBox(caption)
                label.setChecked(owner.s.quick if name=="quick" else owner.s.lot_shortcut)
                self.enabled[name]=label
                label.toggled.connect(self.check)
            else:label=QLabel(caption)
            grid.addWidget(label,i,0)
            prefix,key=owner.s.hotkeys[name].rsplit("+",1)
            fields=[]
            for column,options,value,width,title in (
                    (1,hotkeys.MODIFIERS,prefix,156,"Модификаторы"),(2,hotkeys.KEYS,key,84,"Клавиша")):
                field=QComboBox()
                field.setAccessibleName(caption+" · "+title)
                field.setStyleSheet("QComboBox {padding:3px 20px 3px 9px}")
                field.setFixedSize(width,29 if small else 34)
                field.addItems(list(options))
                field.setCurrentText(value)
                field.currentIndexChanged.connect(self.check)
                grid.addWidget(field,i,column)
                fields.append(field)
            self.fields[name]=fields
            state=QLabel()
            state.setStyleSheet("font-size:13px")
            self.states[name]=state
            grid.addWidget(state,i,3)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        body.setAutoFillBackground(False)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(scroll,1)
        self.message=QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.message)
        bottom=QHBoxLayout()
        self.reset=QPushButton("По умолчанию")
        self.reset.setObjectName("flat")
        self.reset.setToolTip("Вернуть девять сочетаний. Галочки включения сохранятся.")
        self.reset.clicked.connect(self.defaults)
        self.cancel=QPushButton("Отмена")
        self.cancel.clicked.connect(self.reject)
        self.save=QPushButton("Сохранить")
        self.save.setObjectName("primary")
        self.save.clicked.connect(self.apply)
        bottom.addWidget(self.reset)
        bottom.addStretch()
        bottom.addWidget(self.cancel)
        bottom.addWidget(self.save)
        box.addLayout(bottom)
        for button in (self.reset,self.recheck,self.cancel,self.save):button.setAutoDefault(False)
        self.resize(min(750,area.width()-24),min(460 if small else 575,area.height()-64))
        self.check()

    def values(self):
        return ({name:mods.currentText()+"+"+key.currentText() for name,(mods,key) in self.fields.items()},
                self.enabled["quick"].isChecked(),self.enabled["trade"].isChecked())

    def defaults(self):
        for name,(mods,key) in self.fields.items():
            for field,value in zip((mods,key),hotkeys.DEFAULTS[name].rsplit("+",1)):
                field.blockSignals(True)
                field.setCurrentText(value)
                field.blockSignals(False)
        self.check()

    def notice(self,message,color):
        self.message.setText(message)
        self.message.setStyleSheet("font-size:13px;color:"+color)

    def check(self):
        keys,quick,trade=self.values()
        errors=self.owner.keys.probe(keys)
        self.display(keys,quick,trade,errors)

    def display(self,keys,quick,trade,errors):
        w=self.owner
        required=w.required_keys(keys,quick,trade)
        invalid=hotkeys.validate(keys)
        blocked=bool(invalid or required.intersection(errors))
        for name,label in self.states.items():
            disabled=(name=="trade" and not trade) or (name in ("quick","save","undo") and not quick)
            if name in errors:
                state,color=errors[name],RED
                if disabled and name not in invalid:state="Выкл. · "+state
            elif disabled:state,color="Выключено",GRAY
            elif w.s.empty:state,color="После выбора билда",GRAY
            elif name in ("compact","section","next") and not w.hud.isVisible():
                state,color="При показе оверлея",GRAY
            elif name in ("save","undo"):
                change=w.pending_gear
                if "quick" in errors:state,color="Проверка недоступна",GOLD
                elif change and change.listing:state,color="Недоступно для Trade",GRAY
                elif not change or not change.current(w.s) or change.saved!=(name=="undo"):
                    state,color=("После записи" if name=="undo" else "При проверке вещи"),GRAY
                else:state,color="Доступно",MINT
            else:state,color="Доступно",MINT
            label.setText(state)
            label.setStyleSheet("font-size:13px;color:"+color)
            label.setAccessibleName(NAMES[name]+" · "+state)
            for field in self.fields[name]:
                field.setToolTip(state+" · "+keys[name])
        self.save.setEnabled(not blocked)
        if invalid:self.notice("Проверьте выделенные назначения. Причина указана в строке команды.",RED)
        elif blocked:self.notice("Windows не приняла новое сочетание. Измените его или проверьте ещё раз.",RED)
        elif errors:self.notice("Занятые сочетания можно заменить по одному. Остальные команды доступны мышью.",GOLD)
        else:self.notice("Флажки включают быструю проверку и сравнение лота. Изменения действуют после сохранения.",GRAY)

    def apply(self):
        values=self.values()
        try:errors=self.owner.apply_keys(*values)
        except OSError:
            self.notice("Не удалось записать настройки. Проверьте доступ к папке и повторите.",RED)
            return
        if errors:self.display(*values,errors)
        else:self.accept()
