"""PoE2Track desktop client for Windows."""
import ctypes
import hotkeys
from collections import Counter
from ctypes import wintypes
from html import escape
import json
from pathlib import Path
import sys
import time
from queue import SimpleQueue
from threading import Thread
import app_updates as releases
from catalog import TREE_INFO, MOD_INFO, MOD_INDEX, CURRENT
from catalog_updates import CACHE, INTERVAL, metadata, check_updates
from ru_catalog import INFO as RU_INFO, PASSIVES, from_en
from PySide6.QtCore import QPropertyAnimation, QEasingCurve, Qt, QTimer, QSize, QPointF, QAbstractNativeEventFilter, QUrl, QSignalBlocker, QStandardPaths, Signal
from PySide6.QtGui import QIcon, QDesktopServices, QShortcut, QKeySequence, QColor
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QFrame,QPushButton,QLineEdit,QComboBox,
    QVBoxLayout,QHBoxLayout,QScrollArea,QStackedWidget,QTextBrowser,QFileDialog,QInputDialog,
    QDialog,QMessageBox,QListWidget,QListWidgetItem,QSizePolicy,QStyleFactory,QMenu,QSlider,QProgressBar,QCheckBox,QSpacerItem)
from companion import title as target_title, caption as target_caption, status as target_status
from companion import settings as hud_settings, Hud,SECTIONS,LIMITS,DEFAULTS,plain_stat,node_positions,passive_effects
from catalog import ROOT, HASH, SLOTS, label, in_set, HAND_SETS
from model import SKILL,GEAR,TREE,KINDS,OK,NEED,EXTRA,EARLY,UNKNOWN,ABSENT,FIT
from equipment import PRIORITY
from item_card import ItemCard, item_lines
from loot_actions import LootActions, WIDTH
from session import QuickChange
from comparison_card import ComparisonCard, Comparison
from upgrade import Advice, advice, physical_dps
from build_profile import names_for, profile as analyze_stage, target_stat, effect_kind
from modifiers import TERMS
from session import Session,PRESETS,DEMO,APP_DIR,CONFIG
from guide import find_client_log,PLAN,NEW,REVISED,GUIDE,save_stage,check_find,compare_gear,CLASSES
from trade_clipboard import listing, looks_like_listing
from sources import link_key, pob
from build_library import canonical, downloaded, file_hands, matching_update, priority_hands
from session import now
from modifiers import russian,translated
from visuals import Board,PassiveMap,TreeProgress,PageTransition,Art,names,item_name,COLORS,WHITE,GOLD,GRAY,MINT,NODES,ALIASES,SYMBOL

from theme import STYLE, Portrait, RailButton, glyph
from gear_details import gear_summary
from trade import search as trade_search
from trade_dialog import TradeDialog
from trade_drop import TradeDrop


def layout(parent=None,h=False,pad=0,gap=8):
    result=(QHBoxLayout if h else QVBoxLayout)(parent)
    result.setContentsMargins(pad,pad,pad,pad)
    result.setSpacing(gap)
    return result


def text(s="",size=14,color=WHITE,bold=False,wrap=False):
    w=QLabel(s)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(wrap)
    w.setStyleSheet(f"color:{color};font-size:{size}px;font-weight:{600 if bold else 400};")
    w.setMinimumWidth(0)
    return w


def button(s,fn,style=""):
    w=QPushButton(s)
    w.setObjectName(style)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(lambda _:fn())
    w.setAutoDefault(False)
    return w


def panel(horizontal=False,pad=14,gap=6):
    w=QFrame()
    w.setObjectName("card")
    return w,layout(w,horizontal,pad,gap)


def combo(values):
    w=QComboBox()
    w.addItems(values)
    w.setMaxVisibleItems(14)
    return w


def icon_into(widget,pix,size):
    widget.setFixedSize(size,size)
    if pix.isNull():
        widget.setText("?")
    else:
        widget.setPixmap(pix.scaled(size,size,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
    widget.setAlignment(Qt.AlignmentFlag.AlignCenter)


def clip(w,value):
    w.setToolTip(value)
    w.setText(w.fontMetrics().elidedText(value,Qt.TextElideMode.ElideRight,max(80,w.width()-2)))


def line_html(value,color=GRAY):
    return '<div style="color:'+color+'">'+escape(str(value)).replace("\n","<br>")+'</div>'


class PanelDialog(QDialog):
    """Keep long forms reachable on small screens and under display scaling."""
    def exec(self):
        content=self.layout()
        limit=max(320,self.screen().availableGeometry().height()-85)
        if content.totalHeightForWidth(self.width())>limit or content.minimumSize().height()>limit:
            panel=QWidget()
            panel.setLayout(content)
            scroll=QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(panel)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            layout(self).addWidget(scroll)
            self.resize(self.width(),limit)
        return super().exec()


class Hotkey(QAbstractNativeEventFilter):
    next_id=0x2000

    def __init__(self,chord):
        super().__init__()
        self.chord=chord
        self.call=None
        self.number=Hotkey.next_id
        Hotkey.next_id=0x2000 if self.number==0xbfff else self.number+1
        self.key=hotkeys.native_keys(chord)
        key,modifiers=self.key
        self.bound=bool(ctypes.windll.user32.RegisterHotKey(None,self.number,0x4000|modifiers,key))
        if self.bound:
            QApplication.instance().installNativeEventFilter(self)
        else:
            code=ctypes.GetLastError()
            self.error="Занято в Windows" if code==1409 else f"Отказ Windows ({code})"

    def nativeEventFilter(self,event,message):
        if event==b"windows_generic_MSG" or event==b"windows_dispatcher_MSG":
            msg=wintypes.MSG.from_address(int(message))
            if msg.message==0x312 and msg.wParam==self.number:
                call=self.call
                modal=QApplication.activeModalWidget()
                if call and not (modal and modal.objectName()=="hotkeyDialog"):
                    QTimer.singleShot(0,lambda:call() if self.bound and self.call is call else None)
                return True,0
        return False,0

    def close(self):
        if self.bound:
            ctypes.windll.user32.UnregisterHotKey(None,self.number)
            QApplication.instance().removeNativeEventFilter(self)
            self.bound=False
            self.call=None


class ProgressOverlay(QFrame):
    """Only this tool window accepts mouse input. Never activate the main window."""
    def __init__(self,owner):
        f=Qt.WindowType
        super().__init__(None,f.Tool|f.WindowStaysOnTopHint|f.FramelessWindowHint|f.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("hud")
        self.owner=owner
        self.rows=[]
        self.kind=SKILL
        box=layout(self,pad=14,gap=9)
        head=layout(h=True)
        box.addLayout(head)
        title=text("Прогресс этапа")
        title.setStyleSheet("font:22px Constantia;color:#e4c28a")
        head.addWidget(title,1)
        head.addWidget(button("Свернуть  ×",owner.toggle_editor,"flat"))
        self.stage=text("",15,WHITE,True)
        box.addWidget(self.stage)
        self.tabs={}
        tabs=layout(h=True,gap=0)
        box.addLayout(tabs)
        for k in KINDS:
            b=button(k,lambda k=k:self.fill(k),"mode")
            b.setCheckable(True)
            tabs.addWidget(b,1)
            self.tabs[k]=b
        self.items=QListWidget()
        self.items.setIconSize(QSize(30,30))
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.items.setStyleSheet("QListWidget::item:selected {background:#403323;border:1px solid #b5734c;}")
        box.addWidget(self.items,1)
        self.detail=QTextBrowser()
        self.detail.setStyleSheet("color:"+GOLD+";font-size:13px;border:none;background:transparent")
        self.detail.document().setDocumentMargin(0)
        self.detail.setFixedHeight(52)
        box.addWidget(self.detail)
        bar=layout(h=True)
        box.addLayout(bar)
        self.buttons={}
        for value,label,style in [(OK,"✓  Есть","ok"),(NEED,"+  Нужно","need"),(None,"Авто","auto")]:
            b=button(label,lambda v=value:self.change(v),"mode")
            b.setProperty("choice",style)
            b.setCheckable(True)
            b.setMinimumHeight(36)
            bar.addWidget(b,1)
            self.buttons[value]=b
        self.hint=text("",12,GRAY)
        box.addWidget(self.hint)
        self.items.currentRowChanged.connect(self.selected)

    def fill(self,kind,focus=None):
        s=self.owner.s
        hud=self.owner.hud
        area=hud.area()
        opts=hud.options
        scale=opts["scale"]/100
        self.setFixedSize(min(area.width()-16,max(380,round(420*scale))),
                          min(area.height()-16,max(370,round(500*scale))))
        self.move(area.x()+8+round((area.width()-self.width()-16)*opts["x"]/100),
                  area.y()+8+round((area.height()-self.height()-16)*opts["y"]/100))
        self.setWindowOpacity(max(0.8,opts["opacity"]/100))
        self.update_hint()
        old=self.items.currentRow()
        scroll=self.items.verticalScrollBar().value()
        keep=focus is None and self.kind==kind and 0<=old<len(self.rows)
        if keep:focus=self.rows[old].requirement
        self.kind=kind
        for k,b in self.tabs.items():b.setChecked(k==kind)
        self.rows=[r for r in s.rows if r.entry.kind==kind and not r.outside
                   and (kind!=GEAR or in_set(r.entry.key,s.weapon_set))]
        done=sum(r.state in (OK,FIT) for r in self.rows)
        self.stage.setText(f"{done} / {len(self.rows)}    ·    "+self.stage.fontMetrics().elidedText(s.stage_label(s.stage),Qt.TextElideMode.ElideRight,self.width()-150))
        self.positions,_=node_positions(s.rows) if kind==TREE else ({},{})
        index=0
        with QSignalBlocker(self.items):
            self.items.clear()
            for i,r in enumerate(self.rows):
                if r.requirement==focus:index=i
                name=target_title(r)
                if kind==TREE:name=f"№{self.positions[r.requirement]}  ·  {name}"
                item=QListWidgetItem(QIcon(self.owner.art.icon(r.entry)),SYMBOL[r.state]+"  "+target_status(r)+"   ·   "+name+"\n"+target_caption(r))
                item.setForeground(QColor(COLORS.get(r.state,WHITE)))
                item.setToolTip(name+"   ·   "+r.entry.context)
                self.items.addItem(item)
            self.items.setCurrentRow(index)
        if keep:self.items.verticalScrollBar().setValue(scroll)
        elif self.items.currentItem():self.items.scrollToItem(self.items.currentItem())
        self.selected(self.items.currentRow())

    def update_hint(self):
        key=self.owner.s.hotkeys["editor"]
        self.hint.setText(key+"   ·   Свернуть и вернуться к игре" if "editor" in self.owner.keys.active
                          else key+" занято   ·   Нажмите «Свернуть»")

    def selected(self,i):
        row=self.rows[i] if 0<=i<len(self.rows) else None
        if row and row.entry.kind==TREE:
            heading=f"№{self.positions[row.requirement]}  ·  {row.entry.context}  ·  {target_status(row)}"
            self.detail.setPlainText("\n".join([heading,*passive_effects(row.entry)]))
        else:
            self.detail.setPlainText((target_title(row)+"  ·  "+target_status(row)+"\n"+target_caption(row)) if row else "В этом разделе пока нет целей")
        for value,b in self.buttons.items():
            b.setEnabled(bool(row))
            b.setChecked(bool(row and row.override==value))

    def change(self,value):
        i=self.items.currentRow()
        if 0<=i<len(self.rows):self.owner.mark(self.rows[i],value)


class Window(QWidget):
    key_context_changed=Signal()

    def __init__(self,state):
        super().__init__()
        self.s=state
        self.catalog_busy=False
        self.pending_catalogs=set()
        self.catalog_result=SimpleQueue()
        self.catalog_status=metadata(CACHE/"last-check.json")
        self.catalog_next=0
        self.release_last,self.release_info=releases.cached() if state.config else (0,None)
        self.release_events=SimpleQueue()
        self.release_job=self.release_error=""
        self.release_next=self.release_last+releases.DAY
        self.release_path=None
        self.download_percent=0
        self.art=Art()
        self.kind=SKILL
        self.pick=None
        self.rows=[]
        self.setObjectName("app")
        self.setWindowTitle("PoE2Track "+releases.VERSION+"  ·  Сравнение билда")
        geo=QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(915,geo.width()-45),min(456,geo.height()-60))
        self.resize(min(1440,geo.width()-45),min(900,geo.height()-60))
        self.hud=Hud(self.art,self.s.hud_options)
        self.keys=hotkeys.Bindings(Hotkey)
        self.editor=ProgressOverlay(self)
        self.restore_hud=False
        self.toast=QFrame(None,Qt.WindowType.Tool|Qt.WindowType.WindowStaysOnTopHint|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowDoesNotAcceptFocus|Qt.WindowType.WindowTransparentForInput)
        self.toast.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.toast.setObjectName("hud")
        self.toast.setFixedWidth(390)
        pop=layout(self.toast,pad=14)
        self.result_title=text("",16,GOLD,True,True)
        self.result_body=text("",14,WHITE,False,True)
        self.result_time=text("",12,GRAY,False,True)
        for field in (self.result_title,self.result_body,self.result_time):
            pop.addWidget(field)
        self.timeout=QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.dismiss_result)
        self.operation_error=False
        self.undo_clock=QTimer(self)
        self.undo_clock.setInterval(200)
        self.undo_clock.timeout.connect(self.update_undo_time)
        self.find_card=ComparisonCard()
        self.pending_gear=None
        self.actions=LootActions()
        self.trade_drop=TradeDrop()
        self.trade_drop.dropped.connect(self.drop_listing)
        self.trade_drop.compare.clicked.connect(self.check_listing)
        self.trade_drop.help.clicked.connect(self.extension_help)
        self.actions.more.clicked.connect(lambda:self.comparison_page(0))
        self.actions.previous.clicked.connect(lambda:self.comparison_page(-1))
        self.actions.next_page.clicked.connect(lambda:self.comparison_page(1))
        self.actions.hover.connect(self.hover_actions)
        self.actions.choose.connect(self.choose_slot)
        self.actions.commit.connect(self.card_action)
        self.actions.dismiss.connect(self.dismiss_result)
        self.tip=ItemCard()
        self.hover_row=None
        self.find_active=False
        self.tip_timer=QTimer(self)
        self.tip_timer.setSingleShot(True)
        self.tip_timer.timeout.connect(self.reveal_item)
        QApplication.instance().applicationStateChanged.connect(self.cancel_hover)
        self.build_ui()
        self.sync_keys()
        QApplication.instance().applicationStateChanged.connect(self.retry_keys)
        self.set_motion(self.s.animations)
        self.refresh()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.search_key=QShortcut(QKeySequence("Ctrl+F"),self)
        self.search_key.activated.connect(self.search.setFocus)
        self.finish_key=QShortcut(QKeySequence("Esc"),self)
        self.finish_key.activated.connect(self.finish_tree_edit)
        self.undo_key=QShortcut(QKeySequence("Ctrl+Z"),self.map)
        self.undo_key.setContext(Qt.ShortcutContext.WidgetShortcut)
        self.undo_key.activated.connect(self.undo_tree.click)

    def set_motion(self,enabled):
        self.s.animations=enabled
        self.board.set_motion(enabled)
        self.map.set_motion(enabled)
        self.progress.fill.set_enabled(enabled)
        self.page_fx.fx.set_enabled(enabled)
        if not enabled:self.page_fx.clear()
        self.hud.set_motion(enabled)
        self.actions.set_motion(enabled)
        if not enabled:
            for panel in (self,self.toast,self.find_card,self.actions):
                fade=getattr(panel,"_fade",None)
                if fade:
                    fade.stop()
                    panel.setWindowOpacity(fade.endValue())

    def appear(self,panel,opacity=1.,animate=True):
        fade=getattr(panel,"_fade",None)
        if fade:fade.stop()
        if (not animate or not self.s.animations or
                self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)):
            panel.setWindowOpacity(opacity)
            return
        if not fade:
            fade=panel._fade=QPropertyAnimation(panel,b"windowOpacity",panel)
            fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        fade.setDuration(125 if panel is not self else 175)
        fade.setStartValue(opacity*(.78 if panel.isVisible() else .28))
        fade.setEndValue(opacity)
        fade.start()

    def build_ui(self):
        shell=layout(self,h=True,gap=0)
        self.rail=QFrame()
        self.rail.setObjectName("rail")
        rail=layout(self.rail,gap=0)
        shell.addWidget(self.rail)
        def rule():
            line=QFrame()
            line.setObjectName("rule")
            line.setFixedHeight(1)
            rail.addWidget(line)
        brand=layout(h=True,gap=8)
        rail.addLayout(brand)
        brand.addStretch()
        mark=QLabel()
        icon_into(mark,QApplication.windowIcon().pixmap(86,86),36)
        brand.addWidget(mark)
        self.brand=text("PoE2Track")
        brand.addWidget(self.brand)
        brand.addStretch()
        self.portrait=Portrait(self.sources)
        rail.addWidget(self.portrait)
        self.current_source=text("",12,GRAY)
        self.current_source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rail.addWidget(self.current_source)
        self.rail_gaps=[QSpacerItem(0,h) for h in (10,8,8)]
        rail.addItem(self.rail_gaps[0])
        rule()
        sections=layout(gap=0)
        rail.addLayout(sections)
        self.tabs={}
        for k in KINDS:
            b=RailButton(lambda k=k:self.switch(k),QApplication.windowIcon().pixmap(40,40))
            self.tabs[k]=b
            sections.addWidget(b)
        rule()
        rail.addItem(self.rail_gaps[1])
        links=layout(gap=0)
        rail.addLayout(links)
        def link(title,fn,icon):
            b=button(title,fn,"railLink")
            b.setIcon(glyph(icon))
            b.setIconSize(QSize(21,21))
            b.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            links.addWidget(b)
            return b
        self.export_btn=link("Подсказки в игре",self.export_stage,"book")
        self.toggle_btn=link("Оверлей",self.toggle,"overlay")
        self.toggle_btn.setCheckable(True)
        self.catalog_btn=link("Базы данных",self.catalog_dialog,"data")
        self.catalog_btn.setToolTip("Дерево пассивок и свойства экипировки")
        self.settings_btn=link("Настройки",self.overlay_options,"settings")
        self.settings_btn.setToolTip("Настроить оверлей")
        self.keys_btn=link("Горячие клавиши",self.key_options,"keyboard")
        rail.addStretch()
        rule()
        footer=layout(gap=0)
        rail.addLayout(footer)
        self.release_btn=button("",self.release_dialog,"flat")
        self.release_btn.setToolTip("Обновления программы через GitHub Releases")
        self.footer_actions=[button("Журнал игры",self.events,"flat"),
                             button("Как пользоваться",self.help,"flat"),self.release_btn]
        for action in self.footer_actions:footer.addWidget(action)
        self.release_label()
        rail.addItem(self.rail_gaps[2])
        self.dashboard=QWidget()
        self.landing=QWidget()
        shell.addWidget(self.landing,1)
        shell.addWidget(self.dashboard,1)
        self.welcome_ui()
        root=layout(self.dashboard,gap=0)
        mast=QFrame()
        mast.setObjectName("mast")
        root.addWidget(mast)
        head=layout(mast,h=True,gap=14)
        self.head=head
        goal=layout(gap=5)
        head.addLayout(goal,1)
        self.title=text()
        goal.addWidget(self.title)
        phases=layout(h=True,gap=8)
        goal.addLayout(phases)
        self.stage=combo([])
        self.stage.setAccessibleName("Этап билда")
        self.stage.view().setMinimumWidth(295)
        self.stage.currentIndexChanged.connect(self.change_stage)
        phases.addWidget(self.stage)
        choose=button("Мои билды",self.library_dialog,"flat")
        choose.setFixedHeight(37)
        phases.addWidget(choose)
        self.analysis_button=button("Разбор билда",self.explain_build,"flat")
        self.analysis_button.setFixedHeight(37)
        phases.addWidget(self.analysis_button)
        phases.addStretch()
        self.clip=button("Проверить находку",self.check_or_next,"primary")
        self.clip.setMinimumHeight(44)
        self.clip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.clip.customContextMenuRequested.connect(lambda _:self.check_dialog())
        head.addWidget(self.clip)
        body=layout(h=True,gap=0)
        root.addLayout(body,1)
        west=layout(gap=10)
        self.west=west
        body.addLayout(west,1)
        bar=layout(h=True,gap=0)
        west.addLayout(bar)
        self.section=text()
        self.section.setStyleSheet("font:26px Constantia;color:#f4ead7")
        bar.addWidget(self.section,1)
        self.third_btn=button("Цели III…",self.edit_hands,"flat")
        bar.addWidget(self.third_btn)
        self.views=[]
        for i,name in enumerate(("Инвентарь","Список")):
            b=button(name,lambda i=i:self.change_view(bool(i)),"mode")
            b.setCheckable(True)
            self.views.append(b)
            bar.addWidget(b)
        self.progress=TreeProgress()
        self.progress.setToolTip("Подтверждённые цели всего этапа, включая все наборы оружия")
        bar.addWidget(self.progress)
        self.caption=text("",13,GRAY)
        bar.addWidget(self.caption)
        tools=layout(h=True,gap=10)
        west.addLayout(tools)
        self.set_strip=QWidget()
        strip=layout(self.set_strip,h=True,gap=0)
        strip.addWidget(text("Оружие  ",13,GRAY))
        self.set_buttons=[]
        for i,roman in enumerate(("I","II","III"),1):
            b=button(roman,lambda i=i:self.select_set(i),"mode")
            b.setFixedSize(34,37)
            b.setCheckable(True)
            strip.addWidget(b)
            self.set_buttons.append(b)
        tools.addWidget(self.set_strip)
        self.search=QLineEdit()
        self.search.setMinimumWidth(80)
        self.search.setPlaceholderText("Поиск RU / EN   ·   Ctrl+F")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        tools.addWidget(self.search,1)
        self.status=combo(["Все статусы",NEED,OK,EARLY,EXTRA,UNKNOWN])
        self.status.currentIndexChanged.connect(self.filter)
        tools.addWidget(self.status)
        self.notice=text("",13,GRAY,False,True)
        self.notice.setMaximumHeight(54)
        west.addWidget(self.notice)
        for w in [self.current_source,self.title,self.notice]:
            w.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        guide=layout(h=True,gap=5)
        west.addLayout(guide)
        self.weapon=combo(["Все наборы","Общие","Набор I","Набор II","Набор III"])
        self.weapon.currentIndexChanged.connect(self.filter)
        self.map=PassiveMap(self.art)
        self.map.selected.connect(self.select)
        self.map.painted.connect(self.paint_nodes)
        self.map.ambiguous.connect(self.choose_nodes)
        self.tree_undo=[]
        self.undo_scope=None
        self.edit_tree=button("Отмечать",self.change_mode,"mode")
        self.edit_tree.setCheckable(True)
        self.edit_tree.setToolTip("Кликните по узлу или проведите по ветке. Повторный клик снимает отметку.")
        self.undo_tree=button("↶",self.undo_nodes)
        self.undo_tree.setToolTip("Отменить последнее действие на дереве  ·  Ctrl+Z")
        self.tree_buttons=[self.progress,self.edit_tree,self.undo_tree,self.weapon,button("−",lambda:self.map.zoom(.78)),button("+",lambda:self.map.zoom(1.3)),button("Обзор",self.map.fit)]
        for w in self.tree_buttons[1:]:
            w.setFixedHeight(37)
            guide.addWidget(w,1 if w is self.weapon else 0)
        self.board=Board(self.art)
        self.board.setObjectName("board")
        self.board.selected.connect(self.select)
        self.board.trade.connect(self.open_trade)
        self.board.empty_hand.connect(self.copy_item)
        self.board.hovered.connect(self.hover_item)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.board)
        self.scroll.verticalScrollBar().valueChanged.connect(self.cancel_hover)
        self.board.setAutoFillBackground(False)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack=QStackedWidget()
        self.stack.addWidget(self.scroll)
        self.stack.addWidget(self.map)
        self.page_fx=PageTransition(self.stack)
        west.addWidget(self.stack,1)
        inspector,right=panel(False,16,8)
        inspector.setObjectName("inspect")
        body.addWidget(inspector,0)
        self.inspector=inspector
        self.side_heading=text("",16,GRAY,True)
        side=layout(h=True,gap=4)
        right.addLayout(side)
        side.addWidget(self.side_heading,1)
        self.pin_btn=button("В оверлей",self.pin_card,"flat")
        self.pin_btn.setIcon(glyph("pin"))
        self.pin_btn.setToolTip("Зона закреплённой цели не перехватывает мышь. Нажмите повторно для снятия.")
        side.addWidget(self.pin_btn)
        desc=layout(h=True,gap=10)
        self.description=desc
        right.addLayout(desc)
        self.picture=QLabel()
        desc.addWidget(self.picture)
        title=layout(gap=2)
        desc.addLayout(title,1)
        self.subject=text("",17,WHITE,True,True)
        self.alt=text("",13,GRAY,False,True)
        title.addWidget(self.subject)
        title.addWidget(self.alt)
        self.state=text("",14,WHITE,True,True)
        right.addWidget(self.state)
        self.meter=QProgressBar()
        self.meter.setRange(0,100)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(3)
        right.addWidget(self.meter)
        trade_actions=layout(h=True,gap=6)
        self.trade_btn=button("PoE2 Trade ↗",lambda:self.open_trade(self.pick),"primary")
        self.trade_options=button("Фильтры…",lambda:self.open_trade(self.pick,True))
        self.lot_btn=button("Сравнить лот",self.check_listing)
        for btn in (self.trade_options,self.lot_btn,self.trade_btn):
            btn.setStyleSheet("padding:7px 4px;font-size:13px")
        trade_actions.addWidget(self.trade_btn,1)
        trade_actions.addWidget(self.trade_options)
        trade_actions.addWidget(self.lot_btn)
        right.addLayout(trade_actions)
        controls=layout(h=True,gap=0)
        right.addLayout(controls)
        self.modes={}
        for value,title,code,hint in [
                (None,"Авто","auto","Вернуть план или данные героя. Перенос прежней отметки прекратится с этого этапа."),
                (OK,"✓ Есть","ok","Засчитать для этого героя и этапа. Камни и пассивки сохраняют отметки, пока связка или набор оружия остаются прежними."),
                (NEED,"＋ Нужно","need","Отметить как недостающее. Камни и пассивки сохранят отметку на следующих этапах при совпадении связки или набора оружия.")]:
            btn=button(title,lambda v=value:self.mark(self.pick,v),"mode")
            btn.setProperty("choice",code)
            btn.setCheckable(True)
            btn.setToolTip(hint)
            self.modes[value]=btn
            controls.addWidget(btn,1)
        self.manage_slot=button("Указать надетую вещь…",self.copy_item)
        self.manage_slot.setToolTip("Сохранить параметры вещи с помощью Ctrl+C или убрать её из трекера")
        right.addWidget(self.manage_slot)
        self.details=QTextBrowser()
        self.expanded=False
        self.details.anchorClicked.connect(self.toggle_details)
        self.details.setOpenLinks(False)
        self.details.setOpenExternalLinks(False)
        self.details.setMinimumSize(0,48)
        self.details.horizontalScrollBar().rangeChanged.connect(self.details_overflow)
        right.insertWidget(5,self.details,1)
        self.tree_list=QListWidget()
        self.tree_list.setMinimumHeight(48)
        self.tree_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree_list.setIconSize(QSize(26,26))
        self.tree_list.setStyleSheet("QListWidget::item:selected {background:#403323;border:1px solid #e4c28a;}")
        self.tree_list.currentRowChanged.connect(self.from_list)
        for widget in (self.board,self.map,self.tree_list.viewport()):
            widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            widget.customContextMenuRequested.connect(lambda p,w=widget:self.status_menu(w,p))
        right.addWidget(self.tree_list,1)
        self.provenance=text("",12,GRAY,False,True)
        self.provenance.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        right.addWidget(self.provenance)
        self.provenance.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.tally=text("",13,GRAY,False,True)
        self.tally.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.tally.setAlignment(Qt.AlignmentFlag.AlignCenter)
        west.addWidget(self.tally)
        trade_links=layout(h=True,gap=2)
        right.addLayout(trade_links)
        self.grade_help=button("Как оценить вещь",self.explain_gear,"flat")
        self.drop_btn=button("Лоты поверх окон",self.toggle_drop,"flat")
        self.drop_btn.setToolTip("Перетащите текст с Trade на плавающую кнопку. Нажмите ? на ней для настройки расширения.")
        self.drop_btn.setCheckable(True)
        self.trade_drop.closed.connect(lambda:self.drop_btn.setChecked(False))
        for link in (self.grade_help,self.drop_btn):
            link.setStyleSheet("font-size:13px;padding:5px 2px")
            trade_links.addWidget(link,1)
        self.resize_panels()

    def change_view(self,ledger):
        if self.s.gear_list!=ledger:
            self.page_fx.capture(1 if ledger else -1)
            self.s.gear_list=ledger
            try:self.s.save()
            except OSError as exc:
                self.s.gear_list=not ledger
                QMessageBox.warning(self,"Не удалось сохранить вид",str(exc))
        self.filter()
        self.reveal_pick()

    def reveal_pick(self):
        if self.kind==TREE or not self.pick:return
        rect=next((rect for rect,r in self.board.hit if r is self.pick),None)
        if rect:
            margin=min(self.scroll.viewport().height()//2,round(rect.height()/2)+3)
            self.scroll.ensureVisible(round(rect.center().x()),round(rect.center().y()),0,margin)

    def welcome_ui(self):
        page=layout(self.landing)
        page.addStretch()
        card,box=panel(pad=32,gap=14)
        card.setFixedWidth(620)
        page.addWidget(card,0,Qt.AlignmentFlag.AlignCenter)
        logo=QLabel()
        icon_into(logo,QApplication.windowIcon().pixmap(192,192),88)
        box.addWidget(logo,0,Qt.AlignmentFlag.AlignCenter)
        box.addSpacing(9)
        title=text("С какого билда начнём?")
        title.setStyleSheet("font:30px Constantia;color:#e4c28a;")
        title.setMinimumHeight(40)
        box.addWidget(title,0,Qt.AlignmentFlag.AlignCenter)
        box.addWidget(text("Загрузите план прокачки, затем выберите этап. Можно сразу отмечать камни, экипировку и пассивки без подключения аккаунта.",15,WHITE,False,True))
        actions=layout(h=True,gap=12)
        box.addLayout(actions)
        self.file_btn=button("Открыть файл",self.open_build_file,"primary")
        self.site_btn=button("По ссылке Mobalytics",self.import_build)
        for btn in (self.file_btn,self.site_btn):
            btn.setMinimumHeight(44)
            actions.addWidget(btn,1)
        box.addWidget(text("Файлы .build, ZIP и PoB2  ·  Для нового гайда понадобится экспорт с сайта.",13,GRAY,False,True))
        self.start_error=text("",13,GOLD,False,True)
        box.addWidget(self.start_error)
        self.saved_builds=button("Мои билды",self.library_dialog)
        box.addWidget(self.saved_builds)
        box.addWidget(button("Перенести вещи и настройки из local.json…",self.migrate,"flat"))
        page.addStretch()

    def open_build_file(self):
        try:
            if self.pick_build(self):
                self.refresh()
        except Exception as exc:
            QMessageBox.warning(self,"Проверьте файл",str(exc)[:350])

    def pick_build(self,parent,link=""):
        path=QFileDialog.getOpenFileName(parent,"Выберите билд",str(Path.home()/"Downloads"),"Экспорт (*.build *.zip *.xml *.pob *.txt)")[0]
        if not path:return False
        self.s.select_build(path,link)
        return True

    def refresh(self):
        s=self.s
        if self.pending_gear and not self.pending_gear.current(s):self.dismiss_result()
        self.dashboard.setVisible(not s.empty)
        if s.empty and self.trade_drop.isVisible():self.trade_drop.close()
        self.landing.setVisible(s.empty)
        self.saved_builds.setVisible(bool(s.books))
        self.toggle_btn.setEnabled(not s.empty)
        self.overlay_hint()
        self.start_error.setText(s.initial_error or s.problem)
        self.start_error.setVisible(bool(self.start_error.text()))
        self.export_btn.setVisible(bool(s.build.planner_bytes))
        for kind,b in self.tabs.items():
            b.setVisible(not s.empty)
            if kind==GEAR:b.image=self.art.packed("items","visored helm")
            elif kind==SKILL:b.image=self.art.packed("gems","SkillGemBloodiedBlade")
            else:
                node=next((r.entry for r in s.rows if r.entry.kind==TREE),None)
                if node and not self.art.icon(node).isNull():b.image=self.art.icon(node)
        self.find_label()
        values=["Все статусы",NEED,OK,EARLY,EXTRA,UNKNOWN]
        if s.guide:
            values=["Весь этап"]+(["Что нового"] if s.stage else [])+[EARLY,OK,NEED,UNKNOWN,EXTRA]
        values.extend([FIT,"Вручную"])
        if values!=[self.status.itemText(i) for i in range(self.status.count())]:
            with QSignalBlocker(self.status):
                self.status.clear()
                self.status.addItems(values)
        with QSignalBlocker(self.stage):
            self.stage.clear()
            self.stage.addItems([s.stage_label(i) for i in range(len(s.goal.data))])
            self.stage.setCurrentIndex(s.stage)
        self.stage.setToolTip(self.stage.currentText()+"  ·  "+s.build.name)
        self.portrait.name=s.hero_title
        self.portrait.level="Уровень "+str(s.current.level) if s.current.level else "Мой персонаж"
        src=s.current.level_source or (s.current.source if s.current.level else "Нет данных")
        self.portrait.setToolTip(f"{s.hero_title}  ·  Мой персонаж\nУровень · {src}\nОпыт до следующего уровня недоступен")
        self.portrait.update()
        self.update_header()
        note=s.problem or s.initial_error or " · ".join(s.current.warnings+s.build.warnings)
        if not note and s.marked:
            profile="общий профиль без имени" if s.guide and not s.name else "выбранный персонаж"
            count=f"  ·  Из прошлых этапов {s.inherited}" if s.inherited else ""
            note=f"Вручную отмечено {s.marked}{count}  ·  {profile}  ·  «Авто» возвращает результат проверки или план."
        elif not note and s.copies and self.kind==GEAR:
            note="Баллы показывают близость к свойствам этапа."
        elif not note and s.guide:
            note="Правый клик по камню, вещи или узлу меняет статус."
        self.notice.setText(note)
        self.notice.setToolTip(note)
        self.notice.setVisible(bool(note))
        self.hud.refresh(s)
        if self.editor.isVisible():self.editor.fill(self.editor.kind)
        self.filter()

    def update_header(self):
        s=self.s
        clip(self.title,s.title)
        self.title.setToolTip(s.title+"  ·  "+str(s.build.source))
        line="Уровень не указан" if s.guide and not s.current.level else str(s.current.level_source or s.current.source)
        if s.log and s.log.level:
            line="Уровень  ·  "+str(s.current.level_source or s.current.source)
        elif s.log:
            line="Ждём повышения уровня" if s.name else "Журнал подключён без имени"
        if s.demo:
            line="Демо  ·  "+line.replace("ТЕСТ · ","")
        clip(self.current_source,line)

    def resize_panels(self):
        narrow=self.width()<1170
        low=self.height()<840
        compact=self.height()<640
        changed=getattr(self,"compact",compact)!=compact
        self.compact=compact
        self.head.setContentsMargins(*((10,4,10,4) if compact else (22,12,22,12)))
        self.title.setStyleSheet("font:"+("23" if compact else "29")+"px Constantia;color:#f4ead7")
        self.map.setMinimumHeight(140 if compact else 260)
        self.subject.setStyleSheet("font:"+("18" if compact else "23")+"px Constantia;color:#ffda87;")
        for label in (self.subject,self.alt):
            label.setWordWrap(not compact)
            label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.provenance.setVisible(not compact)
        width=max(176,min(264,round(self.width()*.184)))
        self.rail.setFixedWidth(width)
        self.clip.setStyleSheet("" if narrow else "font-size:15px;padding:8px 14px;")
        self.brand.setStyleSheet("font:bold "+("18" if width<222 else "23")+"px Georgia;color:#e4c28a")
        self.brand.setFixedHeight(36 if compact else 50 if low else 66)
        self.portrait.setFixedHeight(78 if compact else min(133 if low else 215,round(width*.8)))
        for b in self.tabs.values():b.setFixedHeight(36 if compact else 44 if low else 61)
        for gap,height in zip(self.rail_gaps,(10,8,8)):
            gap.changeSize(0,0 if compact else height)
        for b in (self.catalog_btn,self.toggle_btn,self.settings_btn,self.export_btn,self.keys_btn):
            b.setFixedHeight(28 if compact else 36 if low else 46)
            b.setStyleSheet("padding-left:6px;font-size:13px" if width<222 else "")
        for b in self.footer_actions:
            b.setStyleSheet("padding:2px 6px;font-size:13px" if compact else "")
        self.inspector.setFixedWidth(max(300,min(472,int(self.width()*.32))))
        self.inspector.layout().setContentsMargins(*((8,5,8,5) if compact else (12,10,12,10) if narrow or low else (22,18,22,14)))
        self.inspector.layout().setSpacing(4 if compact else 5 if low else 10)
        margin=10 if narrow else 22
        self.west.setContentsMargins(margin,10 if low else 20,margin,10)
        self.west.setSpacing(6 if low else 12)
        self.search.setPlaceholderText("Поиск RU / EN" if narrow else "Поиск RU / EN   ·   Ctrl+F")
        self.stage.setFixedWidth(145 if narrow else 241)
        if changed and self.pick:self.select(self.pick)
        elif compact and self.pick:self.fit_inspector_names()

    def resizeEvent(self,event):
        self.resize_panels()
        QTimer.singleShot(0,self.update_header)
        QTimer.singleShot(0,self.reveal_pick)

    def check_catalog(self,force=False):
        if self.catalog_busy:return
        self.catalog_busy=True
        self.catalog_btn.setText("Базы …")
        result=self.catalog_result
        def run():
            try:result.put(check_updates(force=force))
            except Exception:result.put(dict(tree="failed",mods="failed",ru="failed",date="ошибка доступа к папке"))
        Thread(target=run,daemon=True,name="PoE2Track catalogs").start()

    def catalog_pending(self):
        return bool(self.pending_catalogs)

    def tick(self):
        self.release_tick()
        if self.catalog_busy and not self.catalog_result.empty():
            self.catalog_status=self.catalog_result.get()
            for key,info in (("tree",TREE_INFO),("mods",MOD_INFO),("ru",RU_INFO)):
                if self.catalog_status.get(key)=="updated":
                    field="hash" if key=="ru" else "digest"
                    if metadata(CACHE/(key+".json")).get(field)!=info[field]:
                        self.pending_catalogs.add(key)
                    else:self.pending_catalogs.discard(key)
            self.catalog_busy=False
            self.catalog_next=time.time()+INTERVAL
            self.catalog_btn.setText("Базы данных •" if self.catalog_pending() else "Базы данных")
        if self.s.config and self.s.catalog_auto and not self.catalog_busy and time.time()>=self.catalog_next:
            last=self.catalog_status.get("time")
            if not isinstance(last,(int,float)) or not 0<=time.time()-last<INTERVAL:
                self.check_catalog()
            else:self.catalog_next=last+INTERVAL
        if self.s.poll():
            self.refresh()

    def change_stage(self,i):
        if i>=0:
            if i!=self.s.stage:self.page_fx.capture(1 if i>self.s.stage else -1)
            self.s.stage=i
            self.s.change()
            self.pick=None
            self.scroll.verticalScrollBar().setValue(0)
            self.refresh()

    def select_set(self,index):
        old=self.s.weapon_set
        if old!=index:self.page_fx.capture(1 if index>old else -1)
        self.s.weapon_set=index
        try:self.s.save()
        except OSError as exc:
            self.s.weapon_set=old
            QMessageBox.warning(self,"Не удалось сохранить набор",str(exc))
        self.s.rebuild()
        self.dismiss_result()
        self.pick=None
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh()
        row=next((r for r in self.rows if r.entry.key in HAND_SETS),None)
        if row:
            self.board.pick=row
            self.select(row)
            self.board.update()

    def switch(self,k):
        if self.kind!=k:
            self.page_fx.capture(1 if KINDS.index(k)>KINDS.index(self.kind) else -1)
            self.edit_tree.setChecked(False)
        self.kind=k
        self.pick=None
        with QSignalBlocker(self.status), QSignalBlocker(self.search):
            self.status.setCurrentIndex(0)
            self.search.clear()
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh()
        if self.page_fx.isVisible():self.page_fx.raise_()

    def filter(self,*args):
        s=self.s
        scope=(id(s),s.scope,s.build.tree_version)
        if self.undo_scope!=scope:
            self.undo_scope=scope
            self.tree_undo.clear()
            self.edit_tree.setChecked(False)
        self.map.set_edit(self.edit_tree.isChecked())
        self.undo_tree.setEnabled(bool(self.tree_undo))
        active=[r for r in s.rows if r.entry.kind!=GEAR or in_set(r.entry.key,s.weapon_set)]
        gear_counts=Counter(r.state for r in active if r.entry.kind==GEAR)
        self.set_strip.setVisible(self.kind==GEAR)
        third=self.kind==GEAR and s.weapon_set==3
        self.third_btn.setVisible(third and not file_hands(s.build) and not s.empty)
        if third:
            hands=[r.entry for r in active if HAND_SETS.get(r.entry.key)==3 and not r.outside]
            if not hands or any(e.source for e in hands):
                note="В файле нет оружия III. Вставьте список из гайда через «Цели III»."
                if hands:
                    note="Набор III  ·  "+str(next(e.source for e in hands if e.source))+"  ·  Снимок"
                elif file_hands(s.build):
                    note="В файле нет активных целей III на этом уровне."
                elif s.extra_hands(include_stale=True):
                    note="Билд обновлён. Прежние цели III отключены. Сверьте их через «Цели III»."
                self.notice.setText(note)
                self.notice.setToolTip(note)
                self.notice.show()
        for i,b in enumerate(self.set_buttons,1):
            b.setChecked(i==s.weapon_set)
            hands=[r for r in s.rows if HAND_SETS.get(r.entry.key)==i and not r.outside]
            hint="  ·  ".join(item_name(r.entry) or names(r.entry)[0] for r in hands) or "В этом этапе нет целей для оружия"
            b.setToolTip("Набор "+b.text()+"  ·  "+hint+("\nIII доступен при наличии дополнительного набора." if i==3 else ""))
        for k,b in self.tabs.items():
            c=gear_counts if k==GEAR else s.counts[k]
            total=c[OK]+c[FIT]+c[NEED]
            fraction=f"{c[OK]+c[FIT]}/{total}" if total else "—"
            title={SKILL:"Камни",GEAR:"Экипировка",TREE:"Пассивки"}[k]
            label_count=str(sum(c.values())) if s.guide else fraction
            if s.guide and (s.marked or s.observed or s.copies):
                goals=sum(not r.outside for r in active if r.entry.kind==k)
                label_count=f"{c[OK]+c[FIT]}/{goals}"
            b.setText(title+"    "+label_count)
            b.setChecked(k==self.kind)
            b.setToolTip("Подтверждено из целей этапа" if s.guide and (s.marked or s.observed or s.copies) else "Позиций в разделе" if s.guide else "Совпадения из проверяемых требований этапа")
        tree=self.kind==TREE
        self.section.setText({GEAR:"Экипировка",TREE:"Пассивки",SKILL:"Камни"}[self.kind])
        self.caption.setVisible(self.kind==SKILL)
        self.board.ledger=s.gear_list
        for i,b in enumerate(self.views):
            b.setVisible(self.kind==GEAR)
            b.setChecked(i==int(s.gear_list))
        if tree:
            goals=[r for r in active if r.entry.kind==TREE and not r.outside]
            self.progress.set_counts(sum(r.state==OK for r in goals),len(goals))
            self.edit_tree.setText("✓ Готово" if self.map.editing else "Отмечать")
            self.show_edit_hint()
        self.analysis_button.setVisible(self.kind==GEAR)
        self.grade_help.setVisible(self.kind==GEAR)
        self.drop_btn.setVisible(self.kind==GEAR)
        self.clip.setVisible(not tree)
        self.tree_list.setVisible(tree)
        self.stack.setCurrentIndex(int(tree))
        for w in self.tree_buttons:
            w.setVisible(tree)
        guide={SKILL:"Навык    →    привязанные поддержки     ·     выберите камень для сравнения",
               GEAR:"Наведите на слот для сравнения",
               TREE:"Дерево "+s.build.tree_version.replace("_",".")+"   ·   колесо — масштаб   ·   перетащите для сдвига"}[self.kind]
        if s.guide and not s.observed and not tree:
            guide="Навык   →   камни поддержки" if self.kind==SKILL else "Наведите на слот для сравнения"
        self.caption.setText("Навык   →   Поддержки")
        self.caption.setToolTip(guide)
        q=self.search.text().strip().casefold()
        state=self.status.currentText()
        self.rows=[r for r in active if r.entry.kind==self.kind and (not self.status.currentIndex() or r.state==state or (state=="Вручную" and r.automatic) or (state=="Что нового" and (r.automatic or r).state in (NEW,REVISED)))
                   and (not tree or not self.weapon.currentIndex() or r.entry.weapon==self.weapon.currentIndex()-1)
                   and (q in " ".join((r.entry.title,*names(r.entry),r.entry.key,r.entry.context,r.actual,r.target,r.detail,r.entry.note,*r.entry.mods)).casefold()
                        or (tree and any(q in raw.casefold() or q in (from_en(raw) or russian(raw)).casefold()
                                for raw in map(plain_stat,NODES.get(HASH.get(r.entry.key),{}).get("stats",[]))))
                        or (r.entry.kind==GEAR and q in translated("\n".join((r.detail,r.entry.note,*r.entry.mods))).casefold()))]
        current=self.pick.requirement if self.pick else None
        row=next((r for r in self.rows if r.requirement==current),None)
        if not row:
            row=next((r for r in self.rows if r.state in (NEED,NEW,REVISED)),self.rows[0] if self.rows else None)
        if tree:
            self.map.set_rows(self.rows,row,s.goal.path in PRESETS or "duelist" in s.build.name.lower())
            with QSignalBlocker(self.tree_list):
                self.tree_list.clear()
                positions,_=node_positions(s.rows)
                for r in self.rows:
                    n=positions.get(r.requirement)
                    prefix=(f"№{n}  ·  " if n else "")+r.entry.context
                    it=QListWidgetItem(QIcon(self.art.icon(r.entry)),SYMBOL[r.state]+(" ✎ " if r.automatic else "  ")+prefix+"  ·  "+names(r.entry)[0])
                    it.setForeground(QColor(COLORS[r.state]))
                    it.setToolTip(r.entry.title+"  ·  "+r.state)
                    self.tree_list.addItem(it)
        else:
            self.board.weapon_set=s.weapon_set
            self.board.filtered=bool(q or self.status.currentIndex())
            self.board.set_rows(self.kind,self.rows,row)
        self.select(row)
        counts=gear_counts if self.kind==GEAR else s.counts[self.kind]
        self.tally.setText("    ".join(f"{SYMBOL[key]} {key}  {counts[key]}" for key in (*GUIDE,OK,FIT,NEED,EARLY,EXTRA,UNKNOWN,ABSENT) if counts[key]))
        self.tally.setToolTip("По текущему набору до фильтрации" if self.kind==GEAR else "По всему разделу текущего этапа, до фильтрации")

    def from_list(self,i):
        if 0<=i<len(self.rows):
            self.map.focus(self.rows[i])
            self.select(self.rows[i])

    def show_edit_hint(self):
        if self.map.editing:
            self.notice.setText("Нажмите на узел или проведите по ветке. Начните со взятого узла, чтобы снять отметки. За фон можно двигать карту.")
            self.notice.setToolTip(self.notice.text())
            self.notice.show()

    def change_mode(self):
        self.refresh()
        if self.map.editing:self.map.setFocus()

    def finish_tree_edit(self):
        if not self.map.editing:return
        if self.map.drawing:self.map.cancel()
        else:self.edit_tree.click()

    def choose_nodes(self,options):
        menu=QMenu(self)
        choices={menu.addAction(r.entry.context+"   ·   "+r.state):r for r in options}
        action=menu.exec(self.map.cursor().pos())
        menu.deleteLater()
        if action in choices:
            row=choices[action]
            self.paint_nodes([row],row.state!=OK)

    def paint_nodes(self,batch,adding):
        updates=[]
        for row in batch:
            if row.outside or row.entry.kind!=TREE or (row.state==OK)==adding:continue
            auto=row.automatic or row
            target=None if (auto.state==OK)==adding else OK if adding else NEED
            updates.append((row,target))
        if updates:self.apply_nodes(updates)

    def apply_nodes(self,updates,undo=False):
        try:previous=self.s.set_many(updates,restore=undo)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Не удалось сохранить статус",str(exc))
            self.refresh()
            return
        if undo:self.tree_undo.pop()
        elif previous:
            self.tree_undo.append(previous)
            self.tree_undo=self.tree_undo[-50:]
        self.pick=updates[-1][0]
        self.refresh()
        self.map.pulsed={HASH.get(r.entry.key) for r,_ in updates}
        self.map.burst.play()

    def undo_nodes(self):
        if not self.tree_undo:return
        previous=self.tree_undo[-1]
        rows={r.requirement:r for r in self.s.rows if r.entry.kind==TREE}
        if not previous.keys()<=rows.keys():
            self.tree_undo.clear()
            self.undo_tree.setEnabled(False)
            return
        self.apply_nodes([(rows[req],value) for req,value in previous.items()],True)

    def mark(self,row,value):
        if row is None:return
        if row.entry.kind==TREE:
            self.apply_nodes([(row,value)])
            return
        try:
            self.s.set_status(row,value)
            self.pick=row
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Не удалось сохранить статус",str(exc))
        self.refresh()

    def status_menu(self,widget,pos):
        if widget is self.board:
            rows=[widget.at(QPointF(pos))]
        elif widget is self.map:
            rows=widget.keys.get(widget.hit(QPointF(pos)),[])
        else:
            index=self.tree_list.indexAt(pos).row()
            rows=[self.rows[index]] if 0<=index<len(self.rows) else []
        if not rows or not rows[0]:return
        menu=QMenu(self)
        actions={}
        for row in rows:
            heading=names(row.entry)[0]
            if row.entry.kind==TREE or row.entry.parent:
                heading+="   ·   "+row.entry.context.split(" / ")[0]
            menu.addSection(heading)
            for value,title in [(OK,"Есть"),(NEED,"Нет" if row.outside else "Нужно"),(None,"Авто")]:
                action=menu.addAction(("✓  " if row.override==value else "     ")+title)
                actions[action]=(row,value)
        selected=menu.exec(widget.mapToGlobal(pos))
        if selected in actions:self.mark(*actions[selected])
        menu.deleteLater()

    def toggle_details(self,url):
        if url.toString()!="details" or not self.pick:return
        scroll=self.details.verticalScrollBar()
        pos=scroll.value()
        self.expanded=not self.expanded
        self.select(self.pick)
        scroll.setValue(pos)

    def trade_buttons(self,row):
        show=bool(row and row.entry.kind==GEAR and not row.outside)
        self.lot_btn.setVisible(bool(row and row.entry.kind==GEAR))
        self.lot_btn.setToolTip("Выделите один лот на сайте Trade от названия до цены, нажмите Ctrl+C и сравните без записи."+
            ("\n"+self.s.hotkeys["trade"] if "trade" in self.keys.active else ""))
        self.trade_btn.setVisible(show)
        self.trade_options.setVisible(show)
        if not show:return
        plan=trade_search(row.entry,self.s.trade_flexible)
        self.trade_btn.setEnabled(plan.available)
        self.trade_options.setText("Фильтры…" if not plan.skipped else f"Фильтры · −{len(plan.skipped)}")
        self.trade_options.setToolTip("Выбрать лигу, базу и минимальные значения. Проверить пропущенные свойства.")
        tip="Двойной клик по предмету билда открывает Trade · "+self.s.trade_league
        if plan.unique:tip+="\nУникальный предмет по имени"
        elif plan.base and (self.s.trade_exact or not plan.filters):tip+="\nТочная база · "+plan.base
        elif plan.filters:tip+="\nПо категории предмета"
        else:tip="Для поиска не хватает данных в билде."
        self.trade_btn.setToolTip(tip+"".join("\n• "+f.label for f in plan.filters))

    def open_trade(self,row,options=False):
        if not row or row.entry.kind!=GEAR or row.outside:return
        self.cancel_hover()
        plan=trade_search(row.entry,self.s.trade_flexible)
        if options or not plan.available or (plan.skipped and not plan.filters):
            dialog=TradeDialog(self,row.entry,self.s)
            accepted=dialog.exec()
            if not accepted:
                dialog.deleteLater()
                return
            self.s.trade_league=dialog.league.currentText().strip()
            self.s.trade_exact=dialog.exact.isChecked()
            self.s.trade_flexible=dialog.flexible.isChecked()
            self.s.save()
            self.trade_buttons(self.pick)
            link=dialog.link
            dialog.deleteLater()
        else:
            link=plan.url(self.s.trade_league,self.s.trade_exact)
        if not QDesktopServices.openUrl(QUrl(link)):
            QMessageBox.warning(self,"PoE2 Trade","Не удалось открыть браузер. Проверьте браузер по умолчанию в Windows.")

    def details_overflow(self,minimum,maximum):
        # Qt can round percentage-based table columns up by one pixel inside the document margin.
        policy=Qt.ScrollBarPolicy
        self.details.setHorizontalScrollBarPolicy(policy.ScrollBarAlwaysOff if maximum-minimum<=1 else policy.ScrollBarAsNeeded)

    def fit_inspector_names(self):
        margins=self.inspector.layout().contentsMargins()
        available=(self.inspector.contentsRect().width()-margins.left()-margins.right()
                   -self.picture.width()-self.description.spacing()-2)
        for label,value in zip((self.subject,self.alt),self.full_names):
            label.setText(label.fontMetrics().elidedText(value,Qt.TextElideMode.ElideRight,available))

    def select(self,row):
        if not row or self.pick is not row:self.expanded=False
        self.pick=row
        self.trade_buttons(row)
        self.side_heading.setText(names(row.entry)[0] if row and self.kind==GEAR else "Статус")
        self.side_heading.setToolTip("ПКМ по позиции для быстрой смены статуса")
        self.meter.hide()
        self.pin_label()
        for value,btn in self.modes.items():
            btn.setEnabled(row is not None)
            btn.setChecked(row is not None and row.override==value)
        self.modes[NEED].setText("− Нет" if row and row.outside else "＋ Нужно")
        self.modes[NEED].setToolTip("Исправить ложное распознавание" if row and row.outside else "Отметить как недостающее. Камни и пассивки сохранят отметку на следующих этапах при совпадении связки или набора оружия.")
        self.details.clear()
        self.picture.setVisible(row is not None)
        self.picture.setToolTip("Изображение цели этапа" if self.kind==GEAR else "")
        self.manage_slot.setVisible(self.kind==GEAR)
        saved=row and self.saved_item(row.entry.key)
        self.manage_slot.setText("Изменить надетую вещь…" if saved else "Указать надетую вещь…")
        if not row:
            self.subject.setText("Нет выбранной позиции")
            self.subject.setToolTip("")
            self.alt.setToolTip("")
            self.alt.clear()
            self.state.clear()
            self.provenance.clear()
            self.details.setPlainText("Очистите поиск или измените фильтр. Проверьте, есть ли данные в выбранном этапе.")
            return
        s=self.s
        e=row.entry
        if self.kind==TREE:
            with QSignalBlocker(self.tree_list):
                self.tree_list.setCurrentRow(self.rows.index(row))
        icon_into(self.picture,self.art.icon(e),44 if self.compact else 60)
        title,sub=names(e)
        self.subject.setText(title)
        self.alt.setText(sub or (e.context if e.kind==TREE else "Поддержка" if e.parent else e.kind))
        self.state.setStyleSheet(f"color:{COLORS[row.state]};font-weight:600;font-size:14px;")
        have=s.actual.get(e.identity)
        if e.kind==GEAR:
            actual=(have.display_name or have.unique or have.item) if have else ""
            self.subject.setText((actual or sub or title) if row.outside else (sub or title))
            self.side_heading.setText(title+("  ·  вне билда" if row.outside else "  ·  цель"))
            rarity=row.rating.rarity if row.rating else ""
            equipped="  ·  ".join(dict.fromkeys(filter(None,[rarity,actual,have.item]))) if have else ""
            self.alt.setText("Надето   "+(equipped or "нет данных"))
        self.full_names=(self.subject.text(),self.alt.text())
        self.subject.setToolTip(self.subject.text()+"\n"+e.key)
        self.alt.setToolTip(self.alt.text())
        if self.compact:self.fit_inspector_names()
        match={NEED:"Не хватает",OK:"Совпадает",FIT:"Подходит",ABSENT:"Нет у персонажа",EARLY:f"Рано  ·  с уровня {e.start}",EXTRA:"Вне выбранного этапа",UNKNOWN:"Укажите надетую вещь" if e.kind==GEAR else "Проверьте источник персонажа",
               PLAN:"По плану"+(f" с уровня {e.start}" if e.start else ""),NEW:"Добавлено на этом этапе",REVISED:"Изменились требования"}[row.state]
        if e.kind==GEAR:
            if row.rating and row.rating.score is not None and not row.automatic:
                score=row.rating.score
                match=f"{score} / 100   ·   "+(match if row.state==EARLY else row.rating.verdict)
                if row.state==UNKNOWN and s.current.level is None:
                    match=f"{score} / 100   ·   проверьте уровень"
                self.meter.setValue(score)
                color=MINT if row.rating.good else GOLD if score>=40 else COLORS[NEED]
                self.meter.setStyleSheet("QProgressBar{border:0;background:#403531;border-radius:3px} QProgressBar::chunk{background:"+color+";border-radius:3px}")
                self.state.setStyleSheet(f"color:{color};font-weight:600;font-size:17px")
                self.meter.setToolTip("Близость к свойствам этапа. Подробности в «Как оценить вещь».")
                self.meter.show()
            elif row.rating and have and row.state!=EARLY:
                match=row.rating.progress if row.rating.incomplete_plan else row.rating.verdict
            elif row.state==UNKNOWN and row.origin and not (e.mods or e.unique or e.item):
                match="В билде только подсказка"
        if row.automatic:
            match=("Есть  ·  вне цели" if row.state==EXTRA else row.state)+"  ·  вручную"
        self.state.setText(match if not self.meter.isHidden() else SYMBOL[row.state]+"  "+match)
        self.provenance.setText("Персонаж   ·   "+str(row.origin or "не проверено")+"\nЦель   ·   "+str((e.source if not row.outside else None) or s.build.source))
        parts=[]
        def part(title,body,color=WHITE):
            parts.append('<p style="font-size:12px;font-weight:600;color:#d4b989;margin:10px 0 3px">'+escape(title)+'</p>'+line_html(body,color))
        manual=row.automatic is not None
        if manual:
            if row.entry.kind in (SKILL,TREE) and row.origin.name.startswith("Вручную · "):
                part("ОТМЕТКА ИЗ ПРОШЛОГО ЭТАПА",row.origin.name.removeprefix("Вручную · ")+"   ·   "+row.origin.time,GOLD)
            row=row.automatic
            if row.origin:
                part("ПО ДАННЫМ ПЕРСОНАЖА",row.state+"  ·  "+str(row.origin),GRAY)
        if e.kind==SKILL:
            if (not s.guide or row.origin) and not manual:
                part("МОЙ ПЕРСОНАЖ",{"Есть":"Установлен","Нет":"Не установлен","Неизвестно":"Не проверено"}.get(row.actual,row.actual))
            part("ВЫБРАННЫЙ ЭТАП",row.target+("   →   "+label(e.parent).split(" / ")[0] if e.parent else ""),GOLD)
            if e.parent and any(r.entry.key==e.parent and r.state==NEED for r in s.rows) and row.state==NEED and not manual:
                part("СНАЧАЛА","Нужен основной навык «"+label(e.parent)+"»")
            related=[r for r in s.rows if r.entry.parent==(e.parent or e.key)]
            if related:
                part("ПОДДЕРЖКИ В СВЯЗКЕ","")
                for other in related:
                    parts.append(line_html(SYMBOL[other.state]+"  "+names(other.entry)[0]+"  ·  "+other.state,COLORS[other.state]))
            if s.guide:
                part("КАК ИСПОЛЬЗОВАТЬ","Установите этот камень в связку с навыком «"+label(e.parent).split(" / ")[0]+"»." if e.parent else "В меню навыков выберите этот камень. Поддержки справа относятся к нему.")
            if e.key in ALIASES:
                part("ИЗОБРАЖЕНИЕ","Общая иконка навыка. Отдельной иконки варианта нет.")
            if e.note:
                part("ПОДСКАЗКА",e.note)
        elif e.kind==GEAR and row.rating:
            grade=row.rating
            if manual and grade.score is not None:
                part("ОЦЕНКА СВОЙСТВ",f"{grade.score} / 100   ·   {grade.verdict}",GOLD)
            parts.append(gear_summary(e,grade,have))
            if grade.blocked or e.unique or not grade.affixes:
                part("ЧТО ВАЖНО",grade.tip)
            if e.note and e.source:
                part("ИСТОЧНИК",e.note)
            elif e.note and not e.mods and not e.unique:
                part("ПОДСКАЗКА АВТОРА",translated(e.note))
            if not have and e.mods:
                part("КАК ПРОВЕРИТЬ","Скопируйте вещь в игре через Ctrl+C и нажмите «Проверить находку».")
            if grade.affixes or have:
                parts.append('<p style="margin-top:16px"><a href="details" style="color:#e4c28a;text-decoration:none">'
                             +("−   Скрыть подробности" if self.expanded else "+   Как рассчитано и все свойства")+"</a></p>")
            if self.expanded:
                if grade.score is not None:
                    total=sum(a.weight for a in grade.affixes)
                    earned=sum(a.weight*a.ratio for a in grade.affixes)
                    part("СОВПАДЕНИЕ С ЦЕЛЬЮ",f"{earned:.2f} из {total}   ·   {grade.score} / 100")
                    parts.append(line_html("Сумма долей с учётом весов. Вес 4, 2 или 1 — ориентир трекера. Баллы не предсказывают итоговый урон.",GRAY))
                    if not grade.good and grade.score>=70:parts.append(line_html("Для статуса «Подходит» нужно 75% каждой главной цели.",GOLD))
                for a in grade.affixes:
                    parts.append('<p style="margin-top:10px;color:#f1ede4">'+escape(a.target)+'</p>')
                    if a.weight:
                        parts.append(line_html(f"Вес {a.weight}   ·   {a.ratio:.0%}" if have else f"Вес {a.weight}",GOLD))
                    parts.append(line_html(a.reason,GRAY))
                if grade.guide:part("ОСНОВНОЙ НАВЫК",grade.guide.summary)
                if have and physical_dps(have) is not None:part("ФИЗИЧЕСКИЙ DPS","Средний физический урон оружия × атак в секунду. Без навыков, критов и состояний.")
                if not grade.blocked and not e.unique:part("КАК СРАВНИВАТЬ",grade.tip)
                if grade.purpose:parts.append(line_html(grade.purpose,GRAY))
                if have:
                    part("НА ПЕРСОНАЖЕ","  ·  ".join(filter(None,[grade.rarity,have.display_name,have.item])))
                    if have.mods:part("ВСЕ СВОЙСТВА ПРЕДМЕТА",translated("\n".join(have.mods)))
                if e.note and e.mods:
                    extra=[t for t in e.note.splitlines() if t not in (e.item,e.unique) and not any(t.endswith(m) for m in e.mods)]
                    if extra:part("ПОДСКАЗКА АВТОРА",translated("\n".join(extra)))
        elif e.kind==GEAR:
            part("ВНЕ ЦЕЛИ",row.actual)
            if row.detail:part("СВОЙСТВА",translated(row.detail))
        else:
            node=NODES.get(HASH.get(e.key),{})
            lines=list(map(plain_stat,node.get("stats",[])))
            local=[from_en(line) or russian(line) for line in lines]
            part("ЭФФЕКТ","\n".join(local) or e.key,GOLD)
            if local!=lines:parts.append(line_html("\n".join(lines),GRAY))
            if s.guide or manual:
                part("НАБОР ОРУЖИЯ",e.context)
            else:
                part("МОЙ ПЕРСОНАЖ   /   ЭТАП",row.actual+"   /   "+row.target+"  ·  "+e.context)
            part("ВЕРСИЯ ДЕРЕВА",s.build.tree_version.replace("_",".")+
                 ("  ·  архив PoB2" if s.build.tree_version=="0_3" else "  ·  экспорт GGG") if e.key in HASH else "Узел не найден в этой версии",GRAY)
            if e.note:
                part("ПОДСКАЗКА",e.note)
        if e.kind==TREE:
            parts.append("<br>"+line_html(e.key,GRAY))
        if self.compact:part("ИСТОЧНИКИ",self.provenance.text(),GRAY)
        self.details.setHtml("".join(parts))
        self.details.verticalScrollBar().setValue(0)

    def pin_label(self):
        self.pin_btn.setEnabled(self.pick is not None)
        active=self.pick and self.hud.pin==self.pick.requirement
        self.pin_btn.setText("Открепить" if active else "В оверлей")

    def pin_card(self):
        if not self.pick:return
        self.hud.focus(None if self.hud.pin==self.pick.requirement else self.pick)
        if self.editor.isVisible():self.toggle_editor()
        if not self.hud.isVisible():self.toggle()
        self.pin_label()

    def store_overlay(self):
        self.s.hud_options=self.hud.options.copy()
        try:
            self.s.save()
        except OSError:
            self.notice.setText("Настройки оверлея действуют до выхода. Проверьте права на папку.")
            self.notice.show()

    def overlay_key(self,n):
        if not self.hud.isVisible():return
        h=self.hud
        if n==5:
            h.options["compact"]=1-h.options["compact"]
            h.position()
        elif n==6:
            h.category((h.options["section"]+1)%len(SECTIONS))
        else:h.advance()
        self.pin_label()
        if n!=7:self.store_overlay()

    def toggle_editor(self):
        if self.editor.isVisible():
            self.editor.hide()
            self.hud.setVisible(self.restore_hud)
            self.sync_keys()
            self.toggle_btn.setChecked(self.restore_hud)
            return
        if self.s.empty or QApplication.activeModalWidget():return
        self.restore_hud=self.hud.isVisible()
        row=self.hud.row if self.restore_hud else self.pick
        self.hud.hide()
        self.sync_keys()
        self.editor.fill(row.entry.kind if row else self.kind,row.requirement if row else None)
        self.editor.show()
        if self.editor.items.currentItem():self.editor.items.scrollToItem(self.editor.items.currentItem())
        self.toggle_btn.setChecked(True)

    def toggle(self):
        if self.s.empty:return
        show=not self.hud.isVisible() and not self.editor.isVisible()
        self.editor.hide()
        if show:self.hud.refresh(self.s)
        self.hud.setVisible(show)
        self.sync_keys()
        self.toggle_btn.setChecked(show)

    def newer_release(self):
        return bool(self.release_info and releases.numbers(self.release_info.version)>releases.numbers(releases.VERSION))

    def release_label(self):
        if self.newer_release():
            self.release_btn.setText("↑ Обновить до "+self.release_info.version)
            self.release_btn.setStyleSheet("color:#c3ef99;border:1px solid #658254;background:#263022;")
        else:
            self.release_btn.setText("Обновления  ·  "+releases.VERSION)
            self.release_btn.setStyleSheet("")

    def start_release(self,job):
        if self.release_job:return
        if job=="download" and not self.newer_release():return
        self.release_job=job
        self.release_error=""
        self.download_percent=0
        events=self.release_events
        release=self.release_info
        def run():
            try:
                if job=="check":
                    info=releases.latest()
                    try:releases.remember(info)
                    except OSError:pass
                    events.put(("checked",info))
                else:
                    path=releases.download(release,lambda v:events.put(("progress",v)))
                    events.put(("ready",path))
            except Exception as exc:
                reason="Ошибка проверки подписи, версии или файла." if isinstance(exc,ValueError) else "Проверьте доступ к GitHub и папке данных."
                events.put(("failed",reason+"  "+type(exc).__name__))
        Thread(target=run,daemon=True,name="PoE2Track update").start()

    def release_tick(self):
        while not self.release_events.empty():
            action,value=self.release_events.get()
            if action=="progress":
                self.download_percent=value
                continue
            self.release_job=""
            self.release_next=time.time()+releases.DAY
            if action=="checked":
                if value!=self.release_info:self.release_path=None
                self.release_info=value
                self.release_last=time.time()
            elif action=="ready":self.release_path=value
            else:self.release_error=value
            self.release_label()
        if self.s.config and self.s.release_auto and not self.release_job and time.time()>=self.release_next:
            self.start_release("check")

    def release_dialog(self):
        d,box=self.dialog("Обновления PoE2Track")
        box.addWidget(text("WINDOWS x64   ·   GitHub Releases",12,GOLD,True))
        box.addWidget(text("Текущая версия   "+releases.VERSION,18,WHITE,True))
        status=text("",15,MINT,True,True)
        box.addWidget(status)
        bar=QProgressBar()
        box.addWidget(bar)
        auto=QCheckBox("Проверять новые версии раз в сутки, пока трекер открыт")
        auto.setChecked(self.s.release_auto)
        def toggle(enabled):
            self.s.release_auto=enabled
            try:self.s.save()
            except OSError:
                self.s.release_auto=not enabled
                with QSignalBlocker(auto):auto.setChecked(not enabled)
                QMessageBox.warning(d,"Обновления","Не удалось сохранить настройку.")
        auto.toggled.connect(toggle)
        box.addWidget(auto)
        box.addWidget(text("Трекер запрашивает у GitHub номер выпуска без входа в аккаунт. Установщик скачивается только по кнопке. Перед запуском проверяются подпись выпуска и SHA-256 файла.",13,GRAY,False,True))
        if releases.APP_DIR==releases.BIN_DIR:
            box.addWidget(text("Вы используете переносную версию. MSI установит приложение отдельно. При первом запуске выберите «Перенести вещи и настройки» и укажите local.json из старой папки.",13,GOLD,False,True))
        box.addWidget(button("Открыть выпуски на GitHub ↗",lambda:QDesktopServices.openUrl(QUrl(releases.SITE)),"flat"))
        row=layout(h=True)
        box.addLayout(row)
        check=button("Проверить сейчас",lambda:self.start_release("check"))
        def apply():
            if not self.release_path:
                self.start_release("download")
                return
            if QMessageBox.question(d,"Обновить PoE2Track","Закрыть трекер и открыть установщик Windows? После установки запустите программу через «Пуск».")!=QMessageBox.StandardButton.Yes:return
            try:releases.install(self.release_info,self.release_path)
            except Exception:
                self.release_path=None
                self.release_error="Не удалось проверить или запустить MSI. Попробуйте загрузить файл заново."
                return
            d.accept()
            QTimer.singleShot(0,self.close)
        action=button("",apply,"primary")
        row.addWidget(check)
        row.addWidget(action)
        row.addStretch()
        row.addWidget(button("Закрыть",d.reject))
        def refresh():
            busy=self.release_job
            check.setEnabled(not busy)
            action.setVisible(self.newer_release() and not busy)
            action.setText("Установить" if self.release_path else "Скачать MSI")
            bar.setVisible(busy=="download")
            bar.setValue(self.download_percent)
            if busy=="check":msg="Проверяем GitHub…"
            elif busy:msg="Скачиваем и проверяем установщик…"
            elif self.release_error:msg=self.release_error
            elif self.release_path:msg="Установщик проверен. Версия "+self.release_info.version
            elif self.newer_release():msg=f"Доступна версия {self.release_info.version}   ·   {self.release_info.size/1048576:.1f} МБ"
            elif self.release_info:msg="Новых версий нет"
            else:msg="Обновления ещё не проверяли"
            if self.release_last and not busy:
                msg+="\nПоследняя проверка   ·   "+time.strftime("%d.%m.%Y %H:%M",time.localtime(self.release_last))
            status.setText(msg)
        timer=QTimer(d)
        timer.timeout.connect(refresh)
        timer.start(230)
        refresh()
        d.exec()

    def catalog_dialog(self):
        d,box=self.dialog("Базы игры")
        d.setObjectName("catalogDialog")
        box.addWidget(text("ПАССИВНЫЕ УМЕНИЯ",12,GOLD,True))
        revision=TREE_INFO["version"]+(" preview" if TREE_INFO.get("preview") else "")
        box.addWidget(text("GGG   ·   "+revision+"   ·   "+TREE_INFO["commit"][:8],16,WHITE,True))
        version=self.s.build.tree_version.replace("_",".")
        box.addWidget(text("Дерево выбранного билда   ·   "+version+
            "\nАрхивы для файлов PoB2   ·   0.3, 0.4, 0.5 и 1.0",13,GRAY,False,True))
        box.addWidget(text("СВОЙСТВА ЭКИПИРОВКИ",12,GOLD,True))
        box.addWidget(text(f"PoB2   ·   {len(MOD_INDEX)} шаблонов   ·   "+MOD_INFO["commit"][:8],16,WHITE,True))
        box.addWidget(text("РУССКИЙ ПЕРЕВОД",12,GOLD,True))
        box.addWidget(text(f"PoB Redux   ·   {RU_INFO['version']}   ·   {len(PASSIVES)} названий",15,WHITE,True))
        box.addWidget(text("Названия пассивок и свойства обновляются вместе с базами. Если перевода нет, остаётся оригинал. Правила оценки входят в программу.",13,GRAY,False,True))
        missing=[e.key for e in self.s.build.entries if e.kind==TREE and e.key not in HASH]
        extra=[m for e in self.s.build.entries if e.kind==GEAR and not e.unique
               for m in e.mods if target_stat(m)[0] not in TERMS]
        unknown=[m for m in extra if not effect_kind(m)]
        box.addWidget(text("ВЫБРАННЫЙ ЭТАП",12,GOLD,True))
        box.addWidget(text(f"Неизвестных узлов — {len(missing)}   ·   Неизвестных свойств — {len(unknown)}",14,
                           GOLD if missing or unknown else MINT,True,True))
        box.addWidget(text(f"Особые и служебные строки вне оценки — {len(extra)-len(unknown)}. Уникальные предметы считаются отдельно.",13,GRAY,False,True))
        if missing or unknown:
            details=QListWidget()
            details.setMaximumHeight(84)
            for entry in dict.fromkeys(["ID узла  ·  "+k for k in missing]+unknown):
                details.addItem(entry)
                details.item(details.count()-1).setToolTip(entry)
            box.addWidget(details)
        auto=QCheckBox("Проверять обновления раз в сутки, пока трекер открыт")
        auto.setChecked(self.s.catalog_auto)
        def change(enabled):
            self.s.catalog_auto=enabled
            try:self.s.save()
            except OSError:
                self.s.catalog_auto=not enabled
                with QSignalBlocker(auto):auto.setChecked(not enabled)
                QMessageBox.warning(d,"Базы игры","Не удалось сохранить настройку.")
            else:self.catalog_next=0
        auto.toggled.connect(change)
        box.addWidget(auto)
        box.addWidget(text("Источники — GitHub и art.pobredux.com. Данные героя, буфер и ваши файлы остаются на ПК.",13,GRAY,False,True))
        status=text("",14,WHITE,False,True)
        box.addWidget(status)
        controls=layout(h=True)
        box.addLayout(controls)
        check=button("Проверить сейчас",lambda:self.check_catalog(True),"primary")
        controls.addWidget(check)
        controls.addStretch()
        controls.addWidget(button("Закрыть",d.accept))
        def update():
            check.setEnabled(not self.catalog_busy)
            if self.catalog_busy:
                status.setText("Проверяем справочники… Окно можно закрыть.")
                return
            info=self.catalog_status
            state={"current":"актуально","updated":"обновлено","failed":"сохранена старая база, повторите позже"}
            line="Ещё не проверяли"
            if info:
                line="Последняя проверка   ·   "+str(info.get("date","—"))+"\n"
                line+="Дерево — "+state.get(info.get("tree"),"—")+"   ·   Свойства — "+state.get(info.get("mods"),"—")
                line+="\nПеревод — "+state.get(info.get("ru"),"ещё не проверяли")
            if self.catalog_pending():line+="\nПерезапустите программу, чтобы применить новые данные."
            status.setText(line)
        timer=QTimer(d)
        timer.timeout.connect(update)
        timer.start(400)
        update()
        d.exec()

    @property
    def equip_hot(self):
        return self.keys.active.get("save") or self.keys.active.get("undo")

    def key_callbacks(self,quick,trade):
        callbacks={"overlay":self.toggle,"editor":self.toggle_editor}
        if self.hud.isVisible():
            for n in (5,6,7):callbacks[hotkeys.HUD[n]]=lambda i=n:self.overlay_key(i)
        if trade:callbacks["trade"]=self.check_listing
        if quick:
            callbacks["quick"]=self.quick_check
            change=self.pending_gear
            if change and not change.listing and change.current(self.s):
                undo=change.saved
                def trigger():
                    if self.pending_gear is change and change.saved==undo:self.actions.save.click()
                callbacks["undo" if undo else "save"]=trigger
        return callbacks

    def retry_keys(self,state):
        if (state==Qt.ApplicationState.ApplicationActive and self.keys.failed
                and self.isVisible() and not QApplication.activeModalWidget()):
            self.sync_keys()

    def sync_keys(self):
        self.keys.sync(self.s.hotkeys,self.key_callbacks(self.s.quick,self.s.lot_shortcut))
        self.key_hints()
        self.key_context_changed.emit()

    def required_keys(self,keys,quick,trade):
        changed={name for name in keys if keys[name]!=self.s.hotkeys[name]}
        if quick and not self.s.quick:changed.add("quick")
        if trade and not self.s.lot_shortcut:changed.add("trade")
        return changed

    def apply_keys(self,keys,quick,trade,profile=None):
        keys={name:hotkeys.canonical(keys.get(name)) for name in hotkeys.DEFAULTS}
        target=profile or self.s
        previous=(target.hotkeys,target.quick,target.lot_shortcut)
        def persist():
            target.hotkeys,target.quick,target.lot_shortcut=keys.copy(),quick,trade
            try:target.save()
            except Exception:
                target.hotkeys,target.quick,target.lot_shortcut=previous
                raise
        required=self.required_keys(keys,quick,trade)
        errors=self.keys.sync(keys,self.key_callbacks(quick,trade),persist=persist,required=required)
        if not errors and profile is None:self.key_hints()
        return errors

    def key_options(self):
        from shortcut_panel import ShortcutPanel
        self.sync_keys()
        dialog=ShortcutPanel(self)
        self.key_context_changed.connect(dialog.check)
        self.appear(dialog)
        dialog.exec()
        dialog.deleteLater()

    def key_hints(self):
        self.hud.available={i for i,name in hotkeys.HUD.items() if name in self.keys.active}
        if self.hud.isVisible():self.hud.position()
        self.editor.update_hint()
        self.overlay_hint()
        self.find_label()
        self.trade_buttons(self.pick)
        if self.pending_gear and self.actions.isVisible():
            self.configure_actions(self.find_card.content.decision.tone)
            self.update_undo_time()

    def overlay_hint(self):
        def hint(name):
            return "   ·   "+self.s.hotkeys[name] if name in self.keys.active else " (занято)"
        toggle="Показать или скрыть"+hint("overlay")
        edit="Отметки через «Настройки»"+hint("editor")
        self.toggle_btn.setToolTip(toggle+"\n"+edit if not self.s.empty else "Сначала откройте билд")

    def overlay_options(self):
        if self.editor.isVisible():self.toggle_editor()
        d,box=self.dialog("Оверлей")
        h=self.hud
        shown=h.isVisible()
        if not shown:self.toggle()
        original=(h.options.copy(),h.pin,h.index,h.page)
        preview=("Предпросмотр уже на экране. Панель пропускает клики. Положение и размер меняются сразу."
                 if h.isVisible() else "Откройте билд для предпросмотра и отметок. Настройки можно сохранить заранее.")
        box.addWidget(text(preview,13,GRAY,False,True))
        def line(title):
            l=layout(h=True,gap=10)
            box.addLayout(l)
            name=text(title,14,WHITE,True)
            name.setFixedWidth(135)
            l.addWidget(name)
            return l
        controls={}
        def option(key,value):
            if key=="section":h.category(value)
            else:
                h.options[key]=value
                h.position()
            self.pin_label()
        for key,title,values in [
                ("screen","Монитор",[f"{i+1}   ·   {scr.name()}   {scr.size().width()} × {scr.size().height()}" for i,scr in enumerate(QApplication.screens())]),
                ("compact","Режим",["Карточка и прогресс","Мини • одна цель"]),
                ("section","Раздел",list(SECTIONS))]:
            c=combo(values)
            c.setCurrentIndex(min(h.options[key],len(values)-1))
            c.currentIndexChanged.connect(lambda i,k=key:option(k,i))
            l=line(title)
            l.addWidget(c,1)
            if key=="section":
                advance=button("Далее",lambda:(h.advance(),self.pin_label()))
                advance.setEnabled(not self.s.empty)
                l.addWidget(advance)
            controls[key]=c
        for key,title in [("scale","Размер"),("opacity","Непрозрачность"),("x","По горизонтали"),("y","По вертикали")]:
            l=line(title)
            slider=QSlider(Qt.Orientation.Horizontal)
            slider.setRange(*LIMITS[key])
            slider.setValue(h.options[key])
            value=text(str(slider.value())+"%",13,GOLD,True)
            value.setFixedWidth(43)
            slider.valueChanged.connect(lambda i,k=key,v=value:(option(k,i),v.setText(str(i)+"%")))
            l.addWidget(slider,1)
            l.addWidget(value)
            controls[key]=slider
        motion=QCheckBox("Анимации окон, переходов, дерева и оверлея")
        motion.setChecked(self.s.animations)
        box.addWidget(motion)
        active="     ".join(hotkeys.hud_hints(self.s.hotkeys,h.available))
        if active and not self.s.empty:box.addWidget(text(active,14,MINT,True,True))
        suffix="   ·   "+self.s.hotkeys["editor"] if "editor" in self.keys.active and not self.s.empty else ""
        edit=button("Отметить прогресс"+suffix,lambda:(d.accept(),QTimer.singleShot(0,self.toggle_editor)))
        edit.setEnabled(not self.s.empty)
        box.addWidget(edit)
        busy=[self.s.hotkeys[name] for name in hotkeys.HUD.values() if not self.s.empty and name in self.keys.failed]
        if busy:box.addWidget(text("Заняты сочетания · "+", ".join(busy),13,GOLD,False,True))
        box.addWidget(text("«В оверлей» закрепляет выбранную цель. Следующая цель или смена раздела снимет закрепление. Прогресс считает подтверждённые совпадения.",13,GRAY,False,True))
        actions=layout(h=True)
        box.addLayout(actions)
        def reset():
            motion.setChecked(True)
            for key,control in controls.items():
                if isinstance(control,QSlider):control.setValue(DEFAULTS[key])
                else:control.setCurrentIndex(DEFAULTS[key])
        actions.addWidget(button("По умолчанию",reset,"flat"))
        actions.addStretch()
        actions.addWidget(button("Отмена",d.reject))
        actions.addWidget(button("Сохранить",d.accept,"primary"))
        if d.exec():
            self.set_motion(motion.isChecked())
            self.store_overlay()
        else:
            h.options,h.pin,h.index,h.page=original
            h.refresh(self.s)
            self.pin_label()
            if not shown and h.isVisible():self.toggle()

    def closeEvent(self,event):
        self.editor.close()
        self.cancel_hover()
        self.tip.close()
        self.clear_actions()
        self.actions.close()
        self.trade_drop.close()
        self.find_card.close()
        self.toast.close()
        self.hud.close()
        self.keys.close()
        super().closeEvent(event)

    def dialog(self,title):
        d=PanelDialog(self)
        self.appear(d)
        d.finished.connect(d.deleteLater)
        d.setWindowTitle(title)
        d.setFixedWidth(min(570,self.width()-50))
        box=layout(d,pad=21,gap=10)
        heading=text(title,wrap=True)
        heading.setStyleSheet("font:25px Constantia;color:#e4c28a;padding-bottom:8px;border-bottom:1px solid #554b3b")
        box.addWidget(heading)
        return d,box

    def execute(self,d,fn):
        try:
            if fn() is False:
                return
            self.refresh()
            d.accept()
        except Exception as exc:
            QMessageBox.warning(d,"Проверьте источник",str(exc)[:350])

    def migrate(self):
        filename=QFileDialog.getOpenFileName(self,"Выберите свой local.json в папке старой версии","","local.json (local.json)")[0]
        if not filename:return
        try:
            restored=Session(Path(filename))
            if restored.initial_error:raise ValueError(restored.initial_error)
            restored.config=self.s.config
            errors=self.apply_keys(restored.hotkeys,restored.quick,restored.lot_shortcut,restored)
            if errors:raise ValueError("Горячие клавиши · "+next(iter(errors.values())))
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Проверьте настройки",str(exc)[:350])
            return
        self.s=restored
        self.hud.options=hud_settings(restored.hud_options)
        self.set_motion(restored.animations)
        self.sync_keys()
        self.refresh()

    def sources(self):
        d,box=self.dialog("Мой персонаж")
        s=self.s
        box.addWidget(text("Отслеживать уровень героя",15,MINT,True))
        box.addWidget(text("Введите имя персонажа, как в игре. Программа ищет сообщения о повышении уровня в местном журнале игры. Если записи ещё нет, уровень появится после повышения. Имя и путь сохраняются только на этом ПК.",13,GRAY,False,True))
        name=QLineEdit(s.name)
        name.setPlaceholderText("Имя героя в игре")
        box.addWidget(name)
        path=s.log.path if s.log else find_client_log()
        def start(log=None):
            if log and not name.text().strip() and not (s.log and not s.name):
                raise ValueError("Введите имя персонажа для отслеживания уровня или откройте только план.")
            s.connect(log,name.text().strip())
        if path and path.is_file():
            hint=text("Журнал игры найден. При подключении читаются уровень, сцена и выдача очков.",12,MINT,False,True)
            hint.setToolTip(str(path))
            box.addWidget(hint)
            box.addWidget(button("Отслеживать уровень",lambda:self.execute(d,lambda:start(path)),"primary"))
        else:
            box.addWidget(text("Журнал не найден. Можно выбрать logs / Client.txt из папки игры или пользоваться планом без него.",13,GOLD,False,True))
        def select_log():
            choice=QFileDialog.getOpenFileName(d,"Журнал игры","","Client.txt (*.txt)")[0]
            if choice:
                self.execute(d,lambda:start(choice))
        bar=layout(h=True)
        box.addLayout(bar)
        bar.addWidget(button("Указать журнал вручную…",select_log))
        if s.log:
            bar.addWidget(button("Отключить журнал",lambda:self.execute(d,lambda:s.connect(None,""))))
        box.addWidget(button("Дополнительные источники и демо",lambda:(d.accept(),self.advanced()),"flat"))
        d.exec()

    def advanced(self):
        d,box=self.dialog("Дополнительные источники")
        s=self.s
        box.addWidget(text("Снимок PoB2   ·   камни, предметы и дерево",15,MINT,True))
        box.addWidget(text("Выберите файл того же героя. Изменения появятся при сохранении файла в PoB2. Сам журнал не содержит экипировку и дерево.",13,GRAY,False,True))
        if s.hero:
            box.addWidget(text(str(s.hero.path),12,GRAY,False,True))
        def pick():
            p=QFileDialog.getOpenFileName(d,"Снимок персонажа","","PoB2 (*.xml *.pob *.txt)")[0]
            if p:
                self.execute(d,lambda:s.snapshot(p))
        box.addWidget(button("Выбрать файл PoB2 и следить за ним",pick))
        bar=layout(h=True)
        box.addLayout(bar)
        bar.addWidget(button("Вставить код PoB2",lambda:self.import_code(d,True)))
        bar.addWidget(button("Убрать снимок",lambda:self.execute(d,s.snapshot)))
        box.addWidget(button("Вернуться к тестовому герою без журнала",lambda:self.execute(d,lambda:s.snapshot(DEMO)),"flat"))
        d.exec()

    def import_code(self,d,hero):
        raw,accepted=QInputDialog.getMultiLineText(d,"Код PoB2","Вставьте код без ссылки. Для персонажа он действует до закрытия.\nКод цели сохраняется в папке данных программы.")
        if not accepted or not raw.strip():
            return
        def use_code():
            if len(raw)>12000000:
                raise ValueError("Код слишком большой")
            if hero:
                return self.s.snapshot(code=raw.strip())
            pob(raw.strip().encode(),now("Код PoB2"),"Код PoB2")
            APP_DIR.mkdir(parents=True,exist_ok=True)
            p=APP_DIR/f"PoB2-{time.time_ns()}.txt"
            with p.open("x",encoding="utf8") as f:
                f.write(raw.strip())
            self.s.select_build(p)
        self.execute(d,use_code)

    def edit_hands(self):
        s=self.s
        revision=s.hand_revision()
        d,box=self.dialog("Набор III  ·  "+s.stage_label(s.stage))
        box.addWidget(text("1. Откройте гайд и выберите нужный этап в разделе Equipment.\n2. Под картинкой экипировки нажмите Expand Priority.\n3. Нажмите Ctrl+A, затем Ctrl+C и вернитесь сюда.",14,WHITE,False,True))
        box.addWidget(text("Ищем строки вида «Main Hand ∙ Set3» или «Off Hand ∙ Set3» и название под ними.",13,GRAY,False,True))
        row=layout(h=True)
        box.addLayout(row)
        url=canonical(s.goal.data)
        if url:
            row.addWidget(button("Открыть гайд",lambda:QDesktopServices.openUrl(QUrl(url+"?weaponSet=set3"))))
        row.addWidget(button("Вставить список",lambda:paste(QApplication.clipboard().text())),1)
        status=text("",13,MINT,False,True)
        box.addWidget(status)
        fields=[]
        saved=s.extra_hands() or {}
        previous=s.extra_hands(include_stale=True)
        copied=bool(saved.get("copied"))
        if previous and not saved:
            status.setText("Прежние цели отключены. Проверьте их перед повторным сохранением.")
            row.addWidget(button("Вернуть прежние",lambda:fill((previous.get("Weapon3",""),previous.get("Offhand3","")),bool(previous.get("copied"))),"flat"))
            box.addWidget(text("Было   "+(previous["Weapon3"] or "—")+"   /   "+(previous["Offhand3"] or "—"),13,GRAY,False,True))
        else:
            status.setText("Проверьте названия перед сохранением. Пустая рука останется без цели.")
        for key,label in (("Weapon3","Оружие III"),("Offhand3","Вторая рука III")):
            box.addWidget(text(label,14,GOLD,True))
            field=QLineEdit(saved.get(key,""))
            field.setMaxLength(100)
            field.setPlaceholderText("Вручную — название уникального предмета")
            box.addWidget(field)
            fields.append(field)
        def duplicate():
            name=next(x.text().strip() for x in fields if x.text().strip())
            fill((name,name),copied)
        both=button("В обе руки",duplicate)
        box.addWidget(both)
        def edited():
            both.setVisible(sum(bool(x.text().strip()) for x in fields)==1)
            apply.setEnabled(True)
        def fill(pair,from_list):
            nonlocal copied
            copied=from_list
            for field,value in zip(fields,pair):field.setText(value)
            edited()
            status.setText("Проверьте обе руки." if all(pair) else "Есть одна цель. Если на картинке два одинаковых предмета, нажмите «В обе руки». Пустой слот сохранится без цели.")
        def paste(raw):
            try:fill(priority_hands(raw),True)
            except ValueError as exc:
                status.setText(str(exc))
                apply.setEnabled(False)
                both.hide()
        def save():
            if revision!=s.hand_revision():
                raise ValueError("Этап изменился. Откройте цели заново.")
            pair=tuple(x.text().strip() for x in fields)
            s.set_hands(*pair,copied=copied)
        box.addWidget(text("Снимок действует до обновления файла. Чтобы убрать цели, очистите оба поля и сохраните.",13,GRAY,False,True))
        apply=button("Сохранить цели",lambda:self.execute(d,save),"primary")
        box.addWidget(apply)
        for field in fields:field.textEdited.connect(edited)
        edited()
        d.exec()

    def library_dialog(self):
        s=self.s
        s.remember()
        d,box=self.dialog("Мои билды")
        view=QListWidget()
        view.setMinimumHeight(155)
        view.setTextElideMode(Qt.TextElideMode.ElideRight)
        box.addWidget(view)
        def fill():
            view.clear()
            for path,record in reversed(s.books.items()):
                title=record.get("title") or Path(path).stem
                current=Path(path)==s.goal.path
                info="  ·  ".join(filter(None,[record.get("label"),record.get("date")]))
                item=QListWidgetItem(("✓   " if current else "")+title+"\n"+(info or Path(path).name))
                item.setData(Qt.ItemDataRole.UserRole,path)
                item.setToolTip(path)
                item.setForeground(QColor(GOLD if current else WHITE))
                view.addItem(item)
            view.setCurrentRow(0)
        def selected():
            return view.currentItem().data(Qt.ItemDataRole.UserRole)
        def open_selected():
            if view.currentItem():
                self.execute(d,lambda:s.select_build(selected(),resume=True))
        def remove():
            s.forget(selected())
            fill()
            return False
        row=layout(h=True)
        box.addLayout(row)
        pick=button("Переключиться",open_selected,"primary")
        row.addWidget(pick,1)
        forget=button("Убрать из списка",lambda:self.execute(d,remove),"flat")
        forget.setToolTip("Файл и отметки останутся на диске.")
        row.addWidget(forget)
        def changed():
            active=bool(view.currentItem() and Path(selected())!=s.goal.path)
            forget.setEnabled(active)
            pick.setEnabled(active)
        view.currentRowChanged.connect(changed)
        view.itemDoubleClicked.connect(lambda *_:open_selected())
        fill()
        changed()
        box.addWidget(button("Добавить билд из файла или по ссылке",lambda:(d.accept(),self.import_build())))
        url=canonical(s.goal.data)
        if url:
            box.addWidget(text("Текущий билд  ·  "+s.title,14,GOLD,True,True))
            box.addWidget(button("Обновить с Mobalytics…",lambda:(d.accept(),self.refresh_guide(url))))
        elif not s.empty:
            box.addWidget(text("У билда нет общей ссылки Mobalytics. Изменения открытого файла подхватываются автоматически.",13,GRAY,False,True))
        d.exec()

    def refresh_guide(self,url):
        d,box=self.dialog("Обновить билд")
        box.addWidget(text(self.s.title,16,GOLD,True,True))
        box.addWidget(text("На странице гайда выберите Build Planner Export → Download Build File. Сохраните ZIP со всеми этапами в «Загрузки». Пока это окно открыто, трекер ищет новый экспорт с той же ссылкой.",14,WHITE,False,True))
        downloads=QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        folder=Path(downloads) if downloads else Path.home()/"Downloads"
        status=text("Ожидаю новый ZIP или .build…",14,GRAY,False,True)
        box.addWidget(status)
        timer=QTimer(d)
        seen=set()
        found=None
        def choose(path):
            nonlocal found
            data=matching_update(path,url)
            found=path
            timer.stop()
            status.setText(f"{path.name}\nЭтапов в плане   {len(self.s.goal.data)} → {len(data)}")
            apply.setEnabled(True)
        def manual():
            name=QFileDialog.getOpenFileName(d,"Свежий экспорт",str(folder),"Build Planner (*.zip *.build)")[0]
            if name:
                try:choose(Path(name))
                except Exception as exc:QMessageBox.warning(d,"Проверьте экспорт",str(exc)[:280])
        def scan():
            result=downloaded(folder,start,url,seen)
            if result:
                try:choose(result[0])
                except Exception:pass
        apply=button("Применить обновление",lambda:self.execute(d,lambda:self.s.update_build(found)),"primary")
        apply.setEnabled(False)
        box.addWidget(apply)
        row=layout(h=True)
        box.addLayout(row)
        row.addWidget(button("Открыть гайд",lambda:QDesktopServices.openUrl(QUrl(url))))
        row.addWidget(button("Выбрать файл…",manual))
        box.addWidget(text("Исходный файл и отметки совпадающих этапов сохранятся. Локальные цели III отключатся до сверки с гайдом.",13,GRAY,False,True))
        start=time.time_ns()
        timer.timeout.connect(scan)
        if downloads:timer.start(1500)
        if not QDesktopServices.openUrl(QUrl(url)):status.setText("Откройте гайд в браузере или выберите скачанный файл.")
        d.exec()

    def import_build(self):
        d,box=self.dialog("Импорт билда")
        box.addWidget(text("Публичная ссылка Mobalytics",14,MINT,True))
        field=QLineEdit()
        field.setPlaceholderText("https://mobalytics.gg/poe-2/builds/…")
        box.addWidget(field)
        def open_link(force=False):
            url=field.text().strip()
            link_key(url)
            if not force and self.s.by_link(url):
                return True
            if not QDesktopServices.openUrl(QUrl(url)):
                raise ValueError("Не удалось открыть браузер")
            return False
        def pick(linked):
            link=field.text().strip() if linked else ""
            if linked:
                link_key(link)
            return self.pick_build(d,link)
        row=layout(h=True)
        box.addLayout(row)
        row.addWidget(button("Открыть",lambda:self.execute(d,open_link),"primary"))
        row.addWidget(button("На сайт",lambda:self.execute(d,lambda:open_link(True))))
        row.addWidget(button("Связать с ZIP / .build",lambda:self.execute(d,lambda:pick(True))))
        box.addWidget(text("Для известной ссылки загрузится локальная копия. Новый гайд откроется в браузере. В разделе Build Planner Export нажмите Download Build File, затем свяжите скачанный файл со ссылкой.",13,GRAY,False,True))
        box.addSpacing(5)
        box.addWidget(button("Открыть .build, ZIP или файл PoB2",lambda:self.execute(d,lambda:pick(False))))
        box.addWidget(button("Вставить код PoB2",lambda:self.import_code(d,False)))
        d.exec()

    def export_stage(self):
        d,box=self.dialog("Подсказки в игре")
        s=self.s
        build=s.build
        box.addWidget(text(s.title+"   /   "+s.stage_label(s.stage),16,MINT,True,True))
        box.addWidget(text("Сохраните этот этап для встроенного планировщика Path of Exile 2. Затем в игре откройте дерево пассивок и выберите этот план в Build Planner. При смене этапа сохраните и выберите новый план.",14,WHITE,False,True))
        docs=Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
        directory=docs/"My Games"/"Path of Exile 2"/"BuildPlanner"
        box.addWidget(text("Игра подскажет, какие камни, предметы и узлы искать. Будет добавлен один файл .build. Существующие файлы останутся без изменений.",13,GRAY,False,True))
        box.addWidget(text(str(directory),12,GRAY,False,True))
        def save(folder):
            if not folder:
                return False
            dest,created=save_stage(build,folder)
            msg="План сохранён." if created else "Этот этап уже сохранён."
            QMessageBox.information(d,"Подсказки в игре",msg+"\n\nВ Build Planner выберите «"+build.name+"».\n\n"+str(dest))
        box.addWidget(button("Сохранить для игры",lambda:self.execute(d,lambda:save(directory)),"primary"))
        box.addWidget(button("Выбрать другую папку…",lambda:self.execute(d,lambda:save(QFileDialog.getExistingDirectory(d,"Выберите папку BuildPlanner",str(docs)))),"flat"))
        d.exec()

    def cancel_hover(self,*args):
        self.hover_item(None,None)

    def hover_item(self,row,point):
        if row is None:
            self.tip_timer.stop()
            self.hover_row=None
            self.tip.hide()
            return
        self.hover_point=point
        if row is self.hover_row:return
        self.tip.hide()
        self.hover_row=row
        self.tip_timer.start(160)

    def reveal_item(self):
        row=self.hover_row
        if not row or self.kind!=GEAR or not self.isVisible() or QApplication.activeModalWidget():return
        area=(QApplication.screenAt(self.hover_point) or self.screen()).availableGeometry()
        item=self.s.actual.get(row.entry.identity)
        self.tip.fill(item_lines(row,item,row.rating,self.s.stage_label(self.s.stage),
                                 (row.automatic or row).origin,self.s.build.source),area)
        self.tip.near(self.hover_point,area)

    def find_label(self):
        suffix="  ·  "+self.s.hotkeys['quick'] if 'quick' in self.keys.active else ""
        self.clip.setText(("Проверить следующую" if self.find_active else "Проверить находку")+suffix)
        self.clip.setToolTip("Снова прочитать буфер. Настройки доступны через ПКМ." if self.find_active else "Настроить и проверить находку")

    def check_or_next(self):
        if self.find_active:self.quick_check()
        else:self.check_dialog()

    def quick_check(self):
        if self.s.empty:return
        dialog=QApplication.activeModalWidget()
        if dialog and dialog.objectName()!="findDialog":return
        self.show_result(QApplication.clipboard().text())

    def check_listing(self):
        if self.s.empty or QApplication.activeModalWidget():return
        self.show_result(QApplication.clipboard().text(),trade=True)

    def toggle_drop(self):
        if self.trade_drop.isVisible():
            self.trade_drop.close()
        elif not self.s.empty:
            self.trade_drop.present(self.find_area(),self.s.find_x<50)
            self.drop_btn.setChecked(True)

    def drop_listing(self,raw):
        if self.s.empty or QApplication.activeModalWidget():return
        self.show_result(raw,trade=True,dropped=True)

    def extension_help(self):
        folder=ROOT/"extension"
        d,box=self.dialog("Расширение для PoE2 Trade")
        try:
            version=json.loads((folder/"manifest.json").read_text("utf8"))["version"]
            if not all((folder/name).is_file() for name in ("copy.js","select.css")):
                raise FileNotFoundError
        except (OSError,ValueError,TypeError,KeyError):
            QMessageBox.warning(self,"Расширение Trade","Не хватает файлов расширения. Восстановите установку PoE2Track.")
            d.deleteLater()
            return
        box.addWidget(text(f"В комплекте  ·  {version}",13,GOLD,True))
        shortcut=self.s.hotkeys['trade']+" или " if 'trade' in self.keys.active else ""
        box.addWidget(text(f"После подключения нажмите «Скопировать лот» под предметом, затем {shortcut}«Сравнить из буфера». Можно и перетащить выделение на панель.",14,WHITE,False,True))
        box.addWidget(text("1   Откройте страницу расширений в браузере",16,GOLD,True,True))
        urls={"Chrome":"chrome://extensions/","Edge":"edge://extensions/",
              "Brave":"brave://extensions/","Vivaldi":"vivaldi://extensions/"}
        row=layout(h=True)
        box.addLayout(row)
        browser=combo(list(urls))
        row.addWidget(browser,1)
        def copy_value(widget,value):
            QApplication.clipboard().setText(value)
            widget.setText("Скопировано")
        address=button("",lambda:copy_value(address,urls[browser.currentText()]))
        def update_address():
            address.setText("Копировать "+urls[browser.currentText()])
        address.clicked.connect(lambda:QTimer.singleShot(1700,address,update_address))
        browser.currentIndexChanged.connect(update_address)
        update_address()
        row.addWidget(address,2)
        box.addWidget(text("Вставьте адрес в адресную строку. Включите режим разработчика и нажмите «Загрузить распакованное расширение».",14,WHITE,False,True))
        box.addWidget(text("2   Выберите папку расширения",16,GOLD,True))
        path=QLineEdit(str(folder))
        path.setReadOnly(True)
        path.setCursorPosition(0)
        path.setToolTip(str(folder))
        box.addWidget(path)
        controls=layout(h=True)
        box.addLayout(controls)
        copy_path=button("Копировать путь",lambda:copy_value(copy_path,str(folder)),"primary")
        copy_path.clicked.connect(lambda:QTimer.singleShot(1700,copy_path,lambda:copy_path.setText("Копировать путь")))
        controls.addWidget(copy_path,1)
        controls.addWidget(button("Открыть папку",lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))),1)
        box.addWidget(text("Уже подключали из этой папки?",16,GOLD,True))
        box.addWidget(text("Нажмите ↻ на карточке PoE2Track в браузере. После установки или обновления нажмите F5 на открытой вкладке Trade один раз.",14,WHITE,False,True))
        box.addWidget(text("Копирование заменяет содержимое буфера. Если браузер его заблокировал, нажмите Ctrl+C. Цена вне описания не копируется.",13,GRAY,False,True))
        box.addWidget(button("Закрыть",d.accept))
        d.exec()

    def clear_actions(self):
        self.undo_clock.stop()
        self.operation_error=False
        self.pending_gear=None
        self.actions.hide()
        self.sync_keys()

    def comparison_page(self,step):
        if not self.pending_gear:return
        card=self.find_card
        card.page=max(1,min(card.page+step,card.details.pageCount())) if step else int(not card.page)
        self.actions.show_page(card)
        card.update()
        self.hover_actions(self.actions.underMouse())

    def update_undo_time(self):
        if self.pending_gear and self.pending_gear.saved and not self.operation_error:
            remaining=self.timeout.remainingTime()
            self.actions.undo_time(max(1,(remaining+999)//1000) if remaining>=0 else None)

    def result_timer(self,inside=False):
        self.timeout.stop()
        self.undo_clock.stop()
        change=self.pending_gear
        if change and (change.listing or self.operation_error):return
        if not (change and (inside or (self.find_card.page and not change.saved))):
            self.timeout.start(1000*self.s.find_seconds)
        if change and change.saved:
            self.update_undo_time()
            if self.timeout.isActive():self.undo_clock.start()

    def hover_actions(self,inside):
        if self.pending_gear and self.find_active:self.result_timer(inside)

    def choose_slot(self,slot):
        change=self.pending_gear
        if not change or change.saved or slot not in change.options:return
        if not change.current(self.s):
            self.dismiss_result()
            return
        change.slot=slot
        self.draw_change()
        self.popup(self.find_card,True,anchor=self.actions.y())

    def card_action(self):
        if self.pending_gear and self.pending_gear.listing:self.check_listing()
        else:self.commit_change()

    def commit_change(self):
        change=self.pending_gear
        if not change or change.listing or not self.actions.isVisible() or QApplication.activeModalWidget():return
        if not change.current(self.s):
            self.dismiss_result()
            return
        try:
            change.apply(self.s)
        except (ValueError,OSError) as exc:
            self.draw_change(error=str(exc) if isinstance(exc,ValueError) else
                             "Проверьте доступ к папке настроек и повторите попытку.")
        else:
            self.sync_keys()
            self.refresh()
            self.draw_change(undone=not change.saved)
        self.popup(self.find_card,True)

    def configure_actions(self,tone):
        name="undo" if self.pending_gear.saved else "save"
        key=self.s.hotkeys[name]
        bound=name in self.keys.active
        self.actions.configure(self.pending_gear,key if bound else "",tone,self.operation_error)
        tip=""
        if bound:tip=key+"   ·   доступно"
        elif name in self.keys.failed:tip=key+"   ·   "+self.keys.failed[name]
        self.actions.save.setToolTip(tip)

    def draw_change(self,error="",undone=False):
        change=self.pending_gear
        s=self.s
        row,report=change.options[change.slot]
        before=change.before.get(row.entry.identity)
        decision=advice(row,before,change.item,report,s.current.level)
        source=change.source
        if change.saved:source=s.copies[change.slot].source
        if error:
            decision=Advice("Не удалось отменить" if change.saved else "Не удалось сохранить",
                            error,"worse",decision.changes)
        elif change.saved:
            previous=before and (before.display_name or before.item or "прежнюю вещь")
            detail=f"Можно вернуть «{previous}»." if previous else "Слот теперь участвует в сравнении находок."
            decision=Advice("Сохранено в трекере",detail,"better",decision.changes)
        elif undone:
            decision=Advice("Замена отменена","Восстановлена прежняя запись." if before else
                            "Слот снова пуст.","neutral",decision.changes)
        elif change.listing and before is None:
            decision=Advice("Сравнение с этапом","Нет записи о надетой вещи. Сравнить можно только с целью билда."
                            if not row.outside else "Для этого слота нет цели и надетой вещи.","neutral")
        elif change.listing and change.listing.manual:
            decision=Advice("Проверьте слот","Тип лота не распознан. Показан выбранный вручную слот.","caution",decision.changes)
        elif change.listing and decision.tone=="better":
            decision=Advice("Лот ближе к цели","По распознанным свойствам. Проверьте цену и особые эффекты перед покупкой.","better",decision.changes)
        elif before is None:
            decision=Advice("В слоте нет записи","Если вещь уже надета, сохраните её для следующих сравнений.",
                            "neutral")
        self.actions.setFixedWidth(min(WIDTH,self.find_area().width()-24))
        self.operation_error=bool(error)
        self.configure_actions(decision.tone)
        self.result_title.setText(decision.title)
        self.find_card.fill(Comparison(row,change.item,report,s.stage_label(s.stage),source,
                                      row.entry.source or s.build.source,before,decision,change.saved,change.listing),self.card_area())

        self.actions.show_page(self.find_card)

    def card_area(self):
        area=self.find_area()
        return area.adjusted(0,0,0,-self.actions.height()) if self.pending_gear else area

    def show_result(self,raw,example=None,*,trade=False,dropped=False):
        self.clear_actions()
        s=example or self.s
        source=now("Пример" if example else "Буфер")
        stage="Пример" if example else s.stage_label(s.stage)
        panel=self.toast
        options={}
        try:
            lot=None
            if not example and (trade or looks_like_listing(raw)):
                lot=listing(raw,CLASSES,self.pick if trade else None)
                source=now("Trade · перетаскивание" if dropped else "Trade · буфер")
                row,verdict,item,report=compare_gear(lot.item,s.rows,self.pick,lot.slot,
                                                    weapon_set=s.weapon_set,options=options)
            else:
                row,verdict,item,report=check_find(raw,s.rows,self.pick,details=True,
                                                   weapon_set=s.weapon_set,options=options)
            self.result_title.setText("Предпросмотр" if example else "Проверка   ·   "+names(row.entry)[0])
            self.result_body.setText(translated(verdict))
            if item is not None:
                panel=self.find_card
                equipped=s.actual.get(row.entry.identity)
                decision=advice(row,equipped,item,report,s.current.level)
                self.result_body.setText(decision.title+"\n"+decision.reason+"\n"+verdict)
                if example:
                    equipped.source=source
                    decision=Advice("Пример · "+decision.title,"Проверьте положение окна и непрозрачность.",decision.tone,decision.changes)
                if not example and row.entry.key in options:
                    self.pending_gear=QuickChange(s,item,options,row.entry.key,source,lot)
                    self.sync_keys()
                    self.draw_change()
                else:
                    panel.fill(Comparison(row,item,report,stage,source,s.build.source,
                                          equipped,decision),self.find_area())
        except ValueError as exc:
            self.clear_actions()
            panel=self.toast
            self.result_title.setText("Не удалось сравнить")
            self.result_body.setText(str(exc))
        self.result_time.setText(f"{s.title}   /   {stage}\n{source}\nЦель · {s.build.source}")
        self.popup(panel,True)

    def dismiss_result(self):
        self.clear_actions()
        self.timeout.stop()
        self.toast.hide()
        self.find_card.hide()
        self.find_active=False
        self.find_label()

    def find_area(self):
        screens=QApplication.screens()
        i=self.s.find_screen
        return screens[i].availableGeometry() if 0<=i<len(screens) else self.hud.area()

    def position_result(self,panel,anchor=None):
        area=self.card_area() if panel is self.find_card else self.find_area()
        dx=max(0,area.width()-panel.width())
        dy=max(0,area.height()-panel.height())
        mx,my=min(12,dx//2),min(12,dy//2)
        y=my+round((dy-2*my)*self.s.find_y/100)
        if anchor is not None:
            # Keep the picker under the cursor when a new comparison is shorter.
            y=max(my,min(dy-my,anchor-area.top()-panel.height()))
        panel.move(area.left()+mx+round((dx-2*mx)*self.s.find_x/100),area.top()+y)
        if self.pending_gear and panel is self.find_card:
            self.actions.move(panel.x(),panel.y()+panel.height())
            self.appear(self.actions,self.s.find_opacity/100,animate=not self.actions.isVisible())
            self.actions.show()
            self.actions.raise_()

    def popup(self,panel=None,finding=False,*,anchor=None):
        self.cancel_hover()
        panel=panel or self.toast
        if panel is self.toast:self.clear_actions()
        self.timeout.stop()
        (self.find_card if panel is self.toast else self.toast).hide()
        self.find_active=finding
        self.find_label()
        self.appear(panel,self.s.find_opacity/100 if finding else 1,animate=anchor is None)
        if panel is self.toast:panel.adjustSize()
        if finding:
            self.position_result(panel,anchor)
        else:
            area=self.hud.area()
            x=area.right()-panel.width()-18
            if self.hud.isVisible() and self.hud.geometry().right()>=x:x=area.left()+18
            panel.move(x,area.top()+max(8,min(40,area.height()-panel.height()-8)))
        panel.show()
        panel.raise_()
        panel.repaint()
        if finding:self.result_timer(self.actions.underMouse())
        else:self.timeout.start(11000)

    def explain_build(self):
        d,box=self.dialog("Разбор билда")
        p=self.s.analysis
        keys=("",*p.choices)
        def note(body,color=WHITE):
            box.addWidget(text(body,13,color,False,True))
        confidence=text("",13,GRAY,False,True)
        summary=text("",14,GOLD,True,True)
        basis=text("",13,WHITE,False,True)
        for widget in (confidence,summary,basis):box.addWidget(widget)
        def preview(index):
            selected=analyze_stage(self.s.build,self.s.current.level,self.s.goal.data,keys[index],self.s.weapon_set)
            confidence.setText(self.s.stage_label(self.s.stage)+"   ·   "+("Ваш выбор" if index else "Автоматический выбор навыка"))
            summary.setText(selected.summary)
            basis.setText(selected.basis)
        choice=combo(["Автоматически",*(label(k) for k in p.choices)])
        current=self.s.main_choices.get(self.s.scope)
        if current in keys:choice.setCurrentIndex(keys.index(current))
        choice.currentIndexChanged.connect(preview)
        preview(choice.currentIndex())
        box.addWidget(choice)
        note("Выбор сохранится для этого героя и этапа. Он меняет приоритеты свойств, исходный билд останется прежним.",GRAY)
        box.addWidget(text("Что повлияло на приоритеты",15,GOLD,True))
        note("Защита  ·  "+names_for(p.defence))
        note("Два и более узла дерева  ·  "+names_for({k for k,n in p.passives.items() if n>=2}))
        repeats=sorted(p.repeated.items(),key=lambda x:-x[1])[:3]
        if repeats:
            def description(k):
                phrase=TERMS[k].replace("от # до # ","").replace("От # до # ","")
                return phrase.removeprefix("#% ").removeprefix("# ").removeprefix("к ").replace("#","…")
            note("Повторы по слотам  ·  "+"  ·  ".join(f"{description(k)} ×{n}" for k,n in repeats))
        note("Обоснование приоритетов раскрывается под списком свойств. Баллы показывают близость к цели этапа. Сверьте тип оружия и особые эффекты вручную.",GRAY)
        box.addWidget(button("Применить",lambda:self.execute(d,lambda:self.s.choose_main(keys[choice.currentIndex()])),"primary"))
        d.exec()

    def explain_gear(self):
        d,box=self.dialog("Как оценить вещь")
        for title,body in [
            ("1   Проверьте, можно ли её надеть","Сверьте тип оружия, требования навыка и характеристики героя. Для уникальной вещи проверьте её особый эффект. Название в гайде само по себе не доказывает, что замены нет."),
            ("2   Ищите главное для слота","Например, при цели 15% скорости сапоги с 10% уже дают две трети баллов за скорость. Дополнительная броня не заменяет скорость. Проверьте, какие сопротивления потеряете при замене."),
            ("3   Цвет не добавляет баллов","У волшебной вещи обычно до двух случайных свойств, у редкой до шести. Два подходящих свойства могут быть полезнее шести случайных. Бонус к редкости находок влияет на добычу."),
            ("Как читать шкалу","Вес главной цели 4, обычной 2, бонуса 1. Доля = факт / цель, до 100%. Для добавленного урона сравниваем средние значения. Балл — средняя доля с учётом весов. От 70 баллов и 75% каждой главной цели вещь подходит по свойствам. Для повторяющихся целей по сопротивлениям и характеристикам вес зависит от известных значений других слотов. Неизвестные данные отмечаются отдельно."),
            ("Границы оценки","Баллы показывают близость к свойствам этапа. Они не предсказывают итоговый урон, выживаемость и стоимость вещи. Сопротивления и требования к характеристикам проверяйте на всём комплекте.")]:
            box.addWidget(text(title,15,GOLD,True))
            box.addWidget(text(body,13,WHITE,False,True))
        box.addWidget(button("Понятно",d.accept,"primary"))
        d.exec()

    def check_dialog(self):
        d,box=self.dialog("Проверить находку")
        d.setObjectName("findDialog")
        instruction=text("",14,WHITE,False,True)
        box.addWidget(instruction)
        box.addWidget(text("Выберите набор и руку на карточке. Запись меняет только трекер. Доступное сочетание указано на кнопке записи или отмены.",13,GRAY,False,True))
        heading=layout(h=True)
        box.addLayout(heading)
        heading.addWidget(text("Окно результата",15,GOLD,True),1)
        def values():
            return (self.s.find_opacity,self.s.find_seconds,self.s.find_x,self.s.find_y,self.s.find_screen)
        original=values()
        previewing=False
        def save_display():
            if previewing and self.find_active and self.result_title.text().startswith("Предпросмотр"):self.dismiss_result()
            if original==values():return
            try:self.s.save()
            except OSError as exc:QMessageBox.warning(self,"Настройки не сохранены",str(exc))
        def preview():
            nonlocal previewing
            previewing=True
            sample=Session(None)
            sample.select_build(next(iter(PRESETS)))
            boots="Item Class: Boots\nRarity: Magic\nБотинки\n--------\n9% increased Movement Speed\n+6% to Lightning Resistance"
            sample.paste_item("Boots1",boots)
            sample.current.level=12
            self.show_result(boots.replace("Ботинки","Сапоги").replace("9%","12%"),sample)
        def reposition():
            if not self.find_active:
                preview()
                return
            for panel in (self.toast,self.find_card):
                if panel.isVisible():
                    self.appear(panel,self.s.find_opacity/100,animate=False)
                    if panel is self.find_card:
                        panel.fill(panel.content,self.card_area())
                        if self.pending_gear:self.actions.show_page(panel)
                    self.position_result(panel)
            self.result_timer(self.actions.underMouse())
        heading.addWidget(button("Показать пример",preview,"flat"))
        monitors=combo(["Монитор оверлея",*(f"{i+1}  ·  {scr.name()}   {scr.size().width()} × {scr.size().height()}" for i,scr in enumerate(QApplication.screens()))])
        monitors.setCurrentIndex(self.s.find_screen+1 if self.s.find_screen+1<monitors.count() else 0)
        def monitor(index):
            self.s.find_screen=index-1
            reposition()
        monitors.currentIndexChanged.connect(monitor)
        box.addWidget(monitors)
        def setting(title,key,minimum,maximum,unit):
            line=layout(h=True)
            box.addLayout(line)
            name=text(title,14,WHITE,True)
            name.setFixedWidth(150)
            line.addWidget(name)
            slider=QSlider(Qt.Orientation.Horizontal)
            slider.setObjectName(key)
            slider.setRange(minimum,maximum)
            slider.setValue(getattr(self.s,key))
            value=text(str(slider.value())+unit,13,GOLD,True)
            value.setFixedWidth(50)
            def change(n):
                setattr(self.s,key,n)
                value.setText(str(n)+unit)
                reposition()
            slider.valueChanged.connect(change)
            line.addWidget(slider,1)
            line.addWidget(value)
        setting("По горизонтали","find_x",0,100,"%")
        setting("По вертикали","find_y",0,100,"%")
        setting("Непрозрачность","find_opacity",35,100,"%")
        setting("Время показа","find_seconds",2,20," с")
        d.finished.connect(lambda _:save_display())
        box.addWidget(text("Настройки сохраняются при закрытии. ПКМ по кнопке проверки откроет их снова.",12,GRAY,False,True))
        def check():
            d.accept()
            self.show_result(QApplication.clipboard().text())
        box.addWidget(button("Прочитать буфер и проверить",check,"primary"))
        box.addWidget(text("На Trade выделите один лот от названия до цены и нажмите Ctrl+C. Сравнение лота не меняет экипировку.",13,GRAY,False,True))
        box.addWidget(button("Сравнить лот из буфера",lambda:(d.accept(),self.check_listing())))
        box.addWidget(button("Подключить расширение Trade…",self.extension_help,"flat"))
        def command(name):
            status="доступно" if name in self.keys.active else "занято" if name in self.keys.failed else "выключено"
            return self.s.hotkeys[name]+"   ·   "+status
        def lot_label():
            return "Лоты   ·   "+command("trade")
        lot_shortcut=QCheckBox(lot_label())
        lot_shortcut.setChecked(self.s.lot_shortcut)
        def enable(quick,trade):
            try:
                errors=self.apply_keys(self.s.hotkeys,quick,trade)
                if not errors:return True
                reason=next(iter(errors.values()))+". Выберите другое сочетание в «Горячих клавишах»."
            except OSError as exc:reason=str(exc)
            QMessageBox.warning(d,"Настройки не сохранены",reason)
            return False
        def bind_lot(on):
            if not enable(self.s.quick,on):
                with QSignalBlocker(lot_shortcut):lot_shortcut.setChecked(self.s.lot_shortcut)
            update_commands()
        lot_shortcut.toggled.connect(bind_lot)
        box.addWidget(lot_shortcut)
        def toggle_key():
            if enable(not self.s.quick,self.s.lot_shortcut):d.accept()
        quick_button=button("",toggle_key)
        box.addWidget(quick_button)
        def update_commands():
            key=" или "+self.s.hotkeys["quick"] if "quick" in self.keys.active else ""
            instruction.setText("Скопируйте вещь в игре через Ctrl+C. Нажмите кнопку проверки"+key+". Повторная проверка сразу заменяет результат.")
            action="Отключить" if self.s.quick else "Включить"
            quick_button.setText(action+" проверку   ·   "+command("quick"))
            lot_shortcut.setText(lot_label())
        update_commands()
        box.addWidget(button("Горячие клавиши…",lambda:(d.accept(),self.key_options()),"flat"))
        box.addWidget(button("Указать вещь как надетую…",lambda:(d.accept(),self.copy_item()),"flat"))
        d.exec()

    def saved_item(self,slot):
        return self.s.copies.get(slot) or self.s.observed.get((GEAR,slot,"",0))

    def copy_item(self,slot=None):
        d,box=self.dialog("Надетая вещь")
        profile=self.s.hero_title if (self.s.name or not self.s.guide) else "Общий профиль без имени"
        box.addWidget(text(profile+"   ·   набор "+("I","II","III")[self.s.weapon_set-1],14,GOLD,True,True))
        box.addWidget(text("Скопируйте надетую вещь через Ctrl+C и выберите её слот. Трекер сохранит свойства на этом ПК и восстановит их при запуске. Обновляйте запись после замены.",14,GRAY,False,True))
        slots=[k for k in SLOTS if in_set(k,self.s.weapon_set)]
        field=combo([label(k) for k in slots])
        if slot is None and self.pick:slot=self.pick.entry.key
        if slot in slots:field.setCurrentIndex(slots.index(slot))
        box.addWidget(field)
        current=text("",14,WHITE,False,True)
        box.addWidget(current)
        def key():return slots[field.currentIndex()]
        def paste():
            self.s.paste_item(key(),QApplication.clipboard().text())
        box.addWidget(button("Сохранить из буфера",lambda:self.execute(d,paste),"primary"))
        remove=button("Убрать сохранённую вещь",lambda:self.execute(d,lambda:self.s.clear_item(key())),"flat")
        box.addWidget(remove)
        def update():
            saved=self.saved_item(key())
            item=self.s.actual.get((GEAR,key(),"",0))
            remove.setVisible(bool(saved))
            name=(item.display_name or item.unique or item.item or "Частичное распознавание") if item else ""
            current.setText((name+"   ·   "+str(item.source or self.s.current.source)) if item else "Нет записи о надетой вещи")
        field.currentIndexChanged.connect(lambda _:update())
        update()
        d.exec()

    def events(self):
        d,box=self.dialog("События Client.txt")
        box.addWidget(text("Только повышение уровня фильтруется по имени. Область и последняя награда относятся ко всему клиенту.",13,GRAY,False,True))
        fields={}
        for key,title in [("level","Повышение уровня"),("scene","Сцена"),("area","Генерация области"),("reward","Выдача очков пассивок")]:
            box.addWidget(text(title,14,MINT,True))
            fields[key]=text("",14,WHITE,False,True)
            box.addWidget(fields[key])
        def update():
            for key,widget in fields.items():
                record=getattr(self.s.log,key,None)
                widget.setText(f"{record[0]}    ·    {record[1]}" if record else "Нет данных")
        update()
        timer=QTimer(d)
        timer.timeout.connect(update)
        timer.start(1000)
        d.exec()
        timer.stop()

    def help(self):
        d,box=self.dialog("Как пользоваться")
        for heading,body in [
            ("1    Выберите билд и акт","Смотрите навыки и их поддержки, вещи и дерево. «Что нового» показывает добавления и изменения по сравнению с предыдущим этапом. Для встроенной помощи нажмите «Подсказки в игре»."),
            ("2    Подключите уровень по желанию","Нажмите на портрет слева и введите имя героя. Журнал игры сообщает о повышении уровня, но не показывает надетые вещи, камни, взятые узлы и процент опыта."),
            ("3    Найдите и сравните вещь","Двойной щелчок по цели открывает PoE2 Trade. В «Фильтрах» выберите лигу и свойства. Скопируйте находку через Ctrl+C и нажмите «Проверить находку» или доступное сочетание на кнопке. Когда наденете её в игре, нажмите «Сохранить как надетую»."),
            ("4    Отмечайте прогресс","ПКМ по камню, вещи или узлу → «Есть» или «Нужно». Камни сохраняют статус в следующих актах при том же ранге и навыке. «Авто» снимает отметку с текущего этапа и дальше. Отметки вещей действуют на одном этапе."),
            ("5    Отметьте пассивки","Нажмите «Отмечать» и проведите по ветке с зажатой левой кнопкой. Начните с уже взятого узла, чтобы снять отметки. Стрелка отменяет одно действие. «Готово» возвращает просмотр. Узел сохранит отметку в следующих актах, пока остаётся в плане в том же наборе оружия."),
            ("Дерево и оверлей","Колесо меняет масштаб, двойной щелчок возвращает обзор. «В оверлей» закрепляет цель. Кнопка «Оверлей» показывает и скрывает панель. В «Настройках» слева можно открыть «Отметить прогресс» и посмотреть доступные сочетания."),
            ("Изображения","Дерево и игровые изображения © Grinding Gear Games. Использованы открытый экспорт GGG и каталог ferris-filter. Неизвестные иконки отмечены вопросом. Приложение не связано с Grinding Gear Games.")]:
            box.addWidget(text(heading,14,MINT,True))
            box.addWidget(text(body,13,WHITE,False,True))
        d.exec()


def main():
    app=QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(ROOT/"data/crest.svg")))
    check="--check-window" in sys.argv
    window=Window(Session(None if check else CONFIG))
    if check:
        from qt_smoke import run
        run(window,app)
        return 0
    window.appear(window)
    window.show()
    return app.exec()


if __name__=="__main__":
    sys.exit(main())

