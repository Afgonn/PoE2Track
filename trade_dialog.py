"""Preview of the exact website search before leaving the tracker."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)
from modifiers import russian
from trade import LEAGUES, search


def _label(value, color="#e7dfd1", size=14):
    w = QLabel(value)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(True)
    w.setMinimumWidth(0)
    w.setStyleSheet(f"font-size:{size}px;color:{color}")
    return w


class TradeDialog(QDialog):
    def __init__(self, parent, entry, session):
        super().__init__(parent)
        self.entry = entry
        self.setWindowTitle("Фильтры PoE2 Trade")
        self.resize(520, min(612, self.screen().availableGeometry().height()-60))
        root = QVBoxLayout(self)
        root.setContentsMargins(22,18,22,18)
        root.setSpacing(10)
        name = entry.unique or entry.item or (entry.note.splitlines() or [entry.key])[0]
        root.addWidget(_label(name, "#ffda87", 21))
        line = QHBoxLayout()
        line.addWidget(_label("Лига"))
        self.league = QComboBox()
        self.league.setEditable(True)
        self.league.addItems(LEAGUES)
        self.league.lineEdit().setMaxLength(63)
        self.league.setCurrentText(session.trade_league)
        line.addWidget(self.league, 1)
        root.addLayout(line)
        self.exact = QCheckBox("Только точная база из билда")
        self.exact.setChecked(session.trade_exact)
        self.flexible = QCheckBox("Считать сумму сопротивлений вместо отдельных стихий")
        self.flexible.setChecked(session.trade_flexible)
        for option in (self.exact, self.flexible):
            root.addWidget(option)
        self.summary = _label("", "#e7c68e")
        root.addWidget(self.summary)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        root.addWidget(self.scroll, 1)
        self.error = _label("", "#ff9d87")
        root.addWidget(self.error)
        self.error.hide()
        root.addWidget(_label("Лига и режим поиска сохраняются. Галочки свойств и минимумы действуют для одного поиска.", "#b6b7b7", 13))
        actions = QHBoxLayout()
        root.addLayout(actions)
        self.launch = QPushButton("Открыть PoE2 Trade ↗")
        self.launch.setObjectName("primary")
        self.launch.clicked.connect(self.submit)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        actions.addWidget(self.launch, 1)
        self.inputs = {}
        self.flexible.toggled.connect(self.populate)
        self.exact.toggled.connect(self.describe)
        self.populate()

    def describe(self):
        plan = self.plan
        if plan.unique:
            line = "Уникальный предмет по имени"
        elif not plan.available:
            line = "Не удалось определить базу или свойства для поиска."
        elif not plan.filters or (plan.base and self.exact.isChecked()):
            line = "База · "+plan.base
        else:
            line = "Любая база в категории предмета"
            if not plan.base:
                line += " · точная база неизвестна"
        self.summary.setText(line)

    def populate(self):
        old = {key:(box.isChecked(), field.text()) for key,(box,field) in self.inputs.items()}
        self.inputs = {}
        self.plan = plan = search(self.entry, self.flexible.isChecked())
        self.exact.setEnabled(bool(plan.base and plan.filters))
        self.flexible.setEnabled(not plan.unique and bool(self.entry.mods))
        self.launch.setEnabled(plan.available)
        self.describe()
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0,4,8,4)
        body.setSpacing(9)
        if plan.filters:
            head = QHBoxLayout()
            head.addWidget(_label("СВОЙСТВА БИЛДА", "#cdb284", 12), 1)
            head.addWidget(_label("МИНИМУМ", "#cdb284", 12))
            body.addLayout(head)
        for f in plan.filters:
            enabled, value = old.get(f.id, (True, f"{f.minimum:g}"))
            row = QHBoxLayout()
            box = QCheckBox()
            box.setAccessibleName(f.label)
            box.setChecked(enabled)
            row.addWidget(box)
            row.addWidget(_label(f.label), 1)
            field = QLineEdit(value)
            field.setAccessibleName("Минимум · "+f.label)
            field.setFixedWidth(78)
            field.setMaxLength(10)
            field.setEnabled(enabled)
            box.toggled.connect(field.setEnabled)
            row.addWidget(field)
            self.inputs[f.id] = (box, field)
            body.addLayout(row)
        if plan.skipped:
            body.addWidget(_label("Без фильтра · проверьте на сайте", "#f0ac86"))
            for line in plan.skipped:
                body.addWidget(_label("•  "+russian(line)))
        if plan.unique or not plan.filters and plan.base:
            body.addWidget(_label("Числовые свойства не ограничивают поиск."))
        elif plan.filters:
            if any(" to " in s and "damage" in s.lower() or "Добавляет от " in s for s in self.entry.mods):
                body.addWidget(_label("Для добавленного урона берётся первое число диапазона.", "#b6b7b7", 13))
            if any(f.reduction for f in plan.filters):
                body.addWidget(_label("Снижение указывайте положительным числом. В Trade оно передаётся как отрицательная прибавка.", "#b6b7b7", 13))
            if plan.base:
                body.addWidget(_label("Снимите все галочки свойств для поиска только по точной базе.", "#b6b7b7", 13))
        body.addStretch()
        self.scroll.setWidget(content)

    def submit(self):
        selected = {}
        for i, (box, field) in enumerate(self.inputs.values()):
            if box.isChecked():
                try:
                    selected[i] = float(field.text().strip().replace(",","."))
                except ValueError:
                    self.error.setText("Укажите число в поле минимума.")
                    self.error.show()
                    field.setFocus()
                    return
        try:
            self.link = self.plan.url(self.league.currentText().strip(), self.exact.isChecked(), selected)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()
