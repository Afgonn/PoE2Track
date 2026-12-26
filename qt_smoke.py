"""Exercise the actual Qt views with bundled exports and isolated sample files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtGui import QPixmap,QPainter
from PySide6.QtWidgets import QComboBox,QPushButton,QSlider
from session import APP_DIR, PRESETS, DEMO
from model import KINDS, GEAR, TREE, SKILL, OK, NEED
from sources import load


def check_tree_edit(w,app,directory):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from catalog import HASH
    from ru_catalog import PASSIVES
    assert len(PASSIVES)>1000
    w.switch(TREE)
    assert not w.map.editing
    w.edit_tree.click()
    app.processEvents()
    w.grab()
    assert w.map.editing
    view=w.map
    left=Qt.MouseButton.LeftButton
    none=Qt.MouseButton.NoButton
    def mouse(t,pt):
        ev=QMouseEvent(t,pt,QPointF(view.mapToGlobal(pt.toPoint())),left if t!=QEvent.Type.MouseMove else none,
                       none if t==QEvent.Type.MouseButtonRelease else left,Qt.KeyboardModifier.NoModifier)
        app.sendEvent(view,ev)
    def stroke(points):
        mouse(QEvent.Type.MouseButtonPress,points[0])
        for pt in points[1:]:mouse(QEvent.Type.MouseMove,pt)
        mouse(QEvent.Type.MouseButtonRelease,points[-1])
        app.processEvents()
        view.grab()
    pts=[view.pos(HASH[r.entry.key]) for r in w.rows if r.entry.key in HASH and len(view.keys[HASH[r.entry.key]])==1]
    assert len(pts)>6 and not w.progress.n
    stroke(pts[:1])
    assert w.progress.n==1
    stroke(pts[:1])
    assert w.progress.n==0
    stroke(pts[:7])
    assert w.progress.n>=7 and w.progress.total==len(w.rows)
    w.map.burst.reset()
    w.map.arrival.reset()
    w.progress.fill.reset()
    w.page_fx.clear()
    view.focus(w.pick)
    view.camera.reset()
    view.move_view(0.)
    assert w.grab().save(str(directory/"tree-edit.png"))
    view.fit()
    w.undo_tree.click()
    assert w.progress.n==0 and not w.s.marked
    stroke([QPointF(5,6),QPointF(7,22)])
    assert not w.s.marked
    view.fit()
    view.grab()
    stroke(pts[:7])
    taken={r.entry.identity for r in w.rows if r.override==OK}
    assert len(taken)>=7
    w.stage.setCurrentIndex(2)
    app.processEvents()
    assert not view.editing and w.progress.n==len(taken)==w.s.inherited
    assert {r.entry.identity for r in w.rows if r.override==OK}==taken
    first=next(r for r in w.rows if r.override==OK)
    w.select(first)
    assert "Акт 2" in w.provenance.text()
    w.modes[None].click()
    assert w.progress.n==len(taken)-1
    w.undo_tree.click()
    assert w.progress.n==len(taken)==w.s.inherited and "Акт 2" in w.provenance.text()
    view.focus(w.pick)
    view.camera.reset()
    view.move_view(0.)
    view.burst.reset()
    view.arrival.reset()
    w.progress.fill.reset()
    w.page_fx.clear()
    app.processEvents()
    assert w.grab().save(str(directory/"passives-act-3.png"))
    w.stage.setCurrentIndex(1)
    w.s.set_many([(r,None) for r in w.rows if r.automatic])
    w.refresh()
    assert not w.s.marked
    assert not view.editing
    w.switch(SKILL)


def capture_finding(w,path):
    # The transparent body and native mouse strip are two adjacent tool windows.
    card,actions=w.find_card,w.actions
    assert actions.isVisible() and actions.width()==card.width()
    assert actions.pos()==card.pos()+QPoint(0,card.height())
    assert actions.windowFlags()&Qt.WindowType.WindowDoesNotAcceptFocus
    assert not actions.windowFlags()&Qt.WindowType.WindowTransparentForInput
    image=QPixmap(card.width(),card.height()+actions.height())
    with QPainter(image) as p:
        card.render(p,QPoint())
        actions.render(p,QPoint(0,card.height()))
    assert image.save(str(path))


def check_mini(w,directory):
    from companion import passive_effects
    from visuals import font
    from PySide6.QtGui import QFontMetrics
    hud=w.hud
    original=hud.options.copy()
    rows=[r for r in w.s.rows if r.entry.kind==TREE and not r.outside]
    hud.refresh(w.s)
    hud.focus(next(r for r in rows if "урона снарядов" in passive_effects(r.entry)[0]))
    target=hud.row.entry.identity
    hud.reveal.reset()
    for scale in (75,100,150):
        for compact in (0,1):
            hud.options.update(scale=scale,compact=compact)
            hud.position()
            assert hud.row.entry.identity==target and hud.pin==hud.row.requirement
            assert hud.mini_effect()==passive_effects(hud.row.entry)[0]
            assert hud.grab().save(str(directory/f"node-{scale}-{compact}.png"))
    for stat in ("12% увеличение брони и уклонения","20% увеличение порога оглушения"):
        hud.first_effect=stat
        assert hud.mini_effect()==stat
    hud.first_effect="20% увеличение порога оглушения при наличии дополнительных зарядов выносливости"
    short=hud.mini_effect()
    assert "…" in short and short.startswith("20%") and short.endswith("выносливости")
    assert QFontMetrics(font(13)).horizontalAdvance(short)<=289
    hud.options=original
    hud.focus(None)


def check_node_identity(w,app,directory):
    from companion import passive_effects
    w.switch(TREE)
    w.weapon.setCurrentIndex(1)
    w.tree_list.setCurrentRow(3)
    target=w.rows[3]
    assert w.map.pick is target and "№4" in w.tree_list.currentItem().text()
    w.search.setText(target.entry.key)
    assert w.pick.requirement==target.requirement and "№4" in w.tree_list.currentItem().text()
    w.search.clear()
    w.page_fx.clear()
    w.map.camera.reset()
    w.map.focus(w.pick)
    app.processEvents()
    assert w.grab().save(str(directory/"fourth-map.png"))
    editor=w.editor
    for panel in (editor,w.hud):panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.pin_card()
    w.toggle_editor()
    assert editor.items.currentRow()==3
    for i in (2,3):
        editor.items.setCurrentRow(i)
        row=editor.rows[i]
        assert row.requirement==w.rows[i].requirement
        detail=editor.detail.toPlainText()
        assert f"№{i+1}" in detail and row.entry.context in detail and passive_effects(row.entry)[0] in detail
    assert editor.grab().save(str(directory/"fourth-node.png"))
    before={r.entry.identity:r.override for r in editor.rows}
    for status in (OK,None):
        editor.buttons[status].click()
        expected=dict(before)
        expected[target.entry.identity]=status
        assert {r.entry.identity:r.override for r in editor.rows}==expected
        assert editor.rows[editor.items.currentRow()].requirement==target.requirement
    w.toggle_editor()
    w.toggle()
    w.hud.focus(None)
    w.weapon.setCurrentIndex(0)
    w.switch(SKILL)


def check_comparison_sizes(w,directory,scenario):
    from dataclasses import replace
    from unittest.mock import patch
    from PySide6.QtCore import QRect
    card,actions=w.find_card,w.actions
    original=card.content
    content=original
    loss="↓  нет → -15%  сопротивление огню"
    if scenario=="sword":
        assert (card.old,card.new)==(48,54)
        content=replace(original,candidate=replace(original.candidate,
            display_name="Алый клинок мстительного возмездия древних воителей"))
    if scenario=="trade":
        advice=replace(original.decision,tone="caution",title="Проверьте потери",
                       reason="Снижается сопротивление огню.",changes=(loss,*original.decision.changes))
        content=replace(original,decision=advice)
    for width,height in ((800,450),(1024,576),(1366,768),(1920,1080),(3440,1440)):
        area=QRect(0,0,width,height)
        with patch.object(w,"find_area",return_value=area):
            card.fill(content,w.card_area())
            actions.show_page(card)
            w.position_result(card)
            actions.layout().activate()
            assert area.contains(card.geometry().united(actions.geometry()))
            assert card.windowFlags()&Qt.WindowType.WindowTransparentForInput
            assert not card.all_changes or card.lines
            if scenario=="trade":assert card.lines[0]==loss and not w.equip_hot
            if scenario=="sword":
                assert actions.set_tabs[2].isChecked() and actions.tabs["Weapon2"].isChecked()
                if width==800:assert card.hidden and str(card.hidden) in actions.more.text()
            for b in actions.findChildren(QPushButton):
                if b.isVisible():
                    assert actions.rect().contains(b.geometry().translated(b.parentWidget().mapTo(actions,QPoint())))
            capture_finding(w,directory/f"{scenario}-{width}.png")
            actions.more.click()
            assert card.page==1 and not w.timeout.isActive()
            text=card.details.toPlainText()
            assert all(line in text for line in [content.decision.reason,*card.all_changes,*card.full_sources])
            assert all(row[0] in text for row in card.all_goals)
            if scenario=="sword":assert content.candidate.display_name in text
            for page in range(1,card.details.pageCount()+1):
                assert card.page==page
                if width==800:capture_finding(w,directory/f"{scenario}-details-{page}.png")
                if actions.next_page.isEnabled():actions.next_page.click()
            if card.page>1:
                actions.previous.click()
                assert card.page==card.details.pageCount()-1
            actions.more.click()
            assert not card.page
            assert actions.more.width()>=actions.more.sizeHint().width()
    for score in (0,None):
        card.fill(replace(original,report=replace(original.report,score=score)),w.card_area())
        w.position_result(card)
        actions.show_page(card)
        assert card.new==score and actions.more.width()>=actions.more.sizeHint().width()
        if scenario=="sword":capture_finding(w,directory/f"score-{score}.png")
    card.fill(original,w.card_area())
    actions.show_page(card)
    w.position_result(card)


def check_retry(w,directory,better,lot):
    from unittest.mock import patch
    from PySide6.QtTest import QTest
    s=w.s
    a=w.actions
    old=s.copies.copy()
    w.show_result(better)
    for saved in (False,True):
        prior=s.copies.copy()
        with patch.object(s,"save",side_effect=OSError("test")):
            a.save.click()
        assert s.copies==prior and w.pending_gear.saved==saved
        assert w.operation_error and not w.timeout.isActive()
        a.hover.emit(True)
        a.hover.emit(False)
        assert not w.timeout.isActive()
        assert a.save.text().startswith("Повторить отмену" if saved else "Повторить запись")
        capture_finding(w,directory/("undo-error.png" if saved else "save-error.png"))
        QTest.qWait(10100)
        assert a.isVisible() and s.copies==prior
        a.save.click()
        assert not w.operation_error and w.pending_gear.saved!=saved
        if not saved:
            a.hover.emit(True)
            assert "пауза" in a.save.text() and not w.timeout.isActive()
            capture_finding(w,directory/"undo-paused.png")
            a.hover.emit(False)
            assert w.timeout.interval()==s.find_seconds*1000 and w.timeout.isActive()
            assert f"{s.find_seconds} с" in a.save.text()
            capture_finding(w,directory/"undo-clock.png")
    assert s.copies==old and w.result_title.text()=="Замена отменена"
    capture_finding(w,directory/"undone.png")
    for action in ("stage","set","hero","lot"):
        w.show_result(better)
        with patch.object(s,"save",side_effect=OSError("test")):a.save.click()
        assert w.operation_error
        if action=="stage":w.stage.setCurrentIndex(1)
        elif action=="set":w.set_buttons[1].click()
        elif action=="hero":
            s.snapshot(DEMO)
            w.refresh()
        else:
            w.show_result(lot,trade=True)
            assert w.pending_gear.listing and not w.operation_error and not w.equip_hot
            w.dismiss_result()
        assert not w.pending_gear and not a.isVisible()
        if action=="hero":
            s.snapshot()
            w.refresh()
        if action=="set":w.set_buttons[0].click()
        if action=="stage":w.stage.setCurrentIndex(0)
    assert s.copies==old


def dialog_labels(app,open_dialog,path,focus_save=False):
    from PySide6.QtWidgets import QLabel,QAbstractButton
    labels=[]
    def capture():
        dialog=app.activeModalWidget()
        if not dialog:return
        try:
            if focus_save:
                from PySide6.QtWidgets import QScrollArea
                from PySide6.QtTest import QTest
                save=next(b for b in dialog.findChildren(QPushButton) if b.text()=="Сохранить")
                for _ in range(24):
                    if dialog.focusWidget() is save:break
                    QTest.keyClick(dialog.focusWidget() or dialog,Qt.Key.Key_Tab)
                app.processEvents()
                if dialog.focusWidget() is not save or save.visibleRegion().boundingRect()!=save.rect():return
                if any(sc.horizontalScrollBar().maximum() for sc in dialog.findChildren(QScrollArea)):return
                if not dialog.screen().availableGeometry().contains(dialog.geometry()):return
            labels.extend(b.text() for b in dialog.findChildren(QLabel) if b.isVisible())
            labels.extend(b.text() for b in dialog.findChildren(QAbstractButton) if b.isVisible())
            if not dialog.grab().save(str(path)):labels.clear()
        finally:dialog.reject()
    QTimer.singleShot(100,capture)
    open_dialog()
    assert labels
    return "\n".join(labels)


def check_shortcuts(w,app,directory,better,lot):
    import hotkeys
    from unittest.mock import patch
    from shortcut_panel import ShortcutPanel
    from PySide6.QtWidgets import QScrollArea
    from PySide6.QtTest import QTest

    live=set()
    busy=set()
    class Registration:
        def __init__(self,chord):
            self.chord=chord
            self.bound=chord not in busy|live
            self.error="Занято в Windows"
            if self.bound:live.add(chord)
        def close(self):
            if self.bound:live.remove(self.chord)
            self.bound=False

    def simulate(*blocked):
        w.keys.close()
        assert not live
        busy.clear()
        busy.update(hotkeys.DEFAULTS[name] for name in blocked)
        w.sync_keys()

    def capture(panel,name):
        QTest.qWait(50)
        assert panel.screen().availableGeometry().width()>=panel.width()
        assert panel.screen().availableGeometry().height()>=panel.height()
        scroll=panel.findChild(QScrollArea)
        assert scroll.horizontalScrollBar().maximum()==0
        if panel.screen().availableGeometry().height()>=516:assert scroll.verticalScrollBar().maximum()==0
        assert panel.save.visibleRegion().boundingRect()==panel.save.rect()
        assert panel.grab().save(str(directory/f"hotkeys-{name}.png"))

    s=w.s
    original=s.copies.copy()
    with patch.object(w,"keys",hotkeys.Bindings(Registration)),patch.object(s,"quick",False), \
         patch.object(s,"hotkeys",s.hotkeys.copy()),patch.object(s,"lot_shortcut",True):
        for blocked in ((),*((n,) for n in hotkeys.HUD.values()),tuple(hotkeys.HUD.values())):
            simulate(*blocked)
            tag="-".join(blocked) or "free"
            captions=dialog_labels(app,w.overlay_options,directory/f"overlay-{tag}.png")
            assert not w.hud.isVisible()
            for n,name in hotkeys.HUD.items():
                hint=hotkeys.hud_hints(s.hotkeys,{n})[0]
                assert (hint in captions)==(name not in blocked)
            for name in ("overlay","editor"):
                assert (s.hotkeys[name] in w.toggle_btn.toolTip())==(name not in blocked)
            assert "Отметить прогресс" in captions
        for state,blocked in (("off",()),("quick",("quick",)),("trade",("trade",)),
                              ("both",("quick","trade")),("free",())):
            s.quick=s.lot_shortcut=state!="off"
            simulate(*blocked)
            labels=dialog_labels(app,w.check_dialog,directory/f"keys-{state}.png")
            for name in ("quick","trade"):
                status="выключено" if state=="off" else "занято" if name in blocked else "доступно"
                assert s.hotkeys[name]+"   ·   "+status in labels
            assert ("Ctrl+Alt+F9" in w.clip.text())==(state!="off" and "quick" not in blocked)
            w.show_result(better)
            assert ("save" in w.keys.active)==(state!="off" and "quick" not in blocked)
            w.dismiss_result()
        for blocked in ((),("save",),("undo",),("save","undo")):
            simulate(*blocked)
            w.show_result(better)
            save=w.keys.active.get("save")
            assert ("Ctrl+Alt+F11" in w.actions.save.text())==("save" not in blocked)
            previous=save.call if save else None
            if previous:previous()
            else:w.actions.save.click()
            assert "save" not in w.keys.active
            undo=w.keys.active.get("undo")
            assert ("Ctrl+Alt+Shift+F11" in w.actions.save.text())==("undo" not in blocked)
            if previous:previous()
            assert w.pending_gear.saved
            if undo:undo.call()
            else:w.actions.save.click()
            assert s.copies==original and not w.pending_gear.saved
            w.show_result(lot,trade=True)
            assert w.pending_gear.listing and not w.equip_hot and "F11" not in w.actions.save.text()
            w.dismiss_result()

        s.quick=False
        simulate("overlay")
        assert "overlay" in w.keys.failed
        busy.clear()
        w.retry_keys(Qt.ApplicationState.ApplicationActive)
        assert "overlay" in w.keys.active
        assert set(w.apply_keys(dict(s.hotkeys,quick=" alt + ctrl + f8 "),False,True))=={"overlay","quick"}
        panel=ShortcutPanel(w)
        panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        panel.show()
        assert len(panel.fields)==9 and not panel.enabled["quick"].isChecked()
        capture(panel,"default")
        panel.fields["quick"][1].setCurrentText("F8")
        assert not panel.save.isEnabled() and "Повтор" in panel.states["overlay"].text()
        capture(panel,"duplicate")
        panel.cancel.click()
        assert not s.quick and s.hotkeys==hotkeys.DEFAULTS
        panel.deleteLater()

        w.toggle()
        w.show_result(better)
        w.actions.hover.emit(True)
        panel=ShortcutPanel(w)
        panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        panel.show()
        panel.enabled["quick"].click()
        for name,letter in zip(hotkeys.DEFAULTS,"ABCDEFGHL"):
            panel.fields[name][1].setCurrentText(letter)
        draft=panel.values()[0]
        before=live.copy()
        busy.add(draft["overlay"])
        panel.save.click()  # A competing application acquired the chord since the last probe.
        assert panel.isVisible() and not panel.save.isEnabled() and "Windows" in panel.states["overlay"].text()
        assert live==before and not s.quick and s.hotkeys==hotkeys.DEFAULTS
        capture(panel,"busy")
        busy.clear()
        panel.recheck.click()
        with patch.object(s,"save",side_effect=OSError("test")):
            panel.save.click()
        assert live==before and panel.isVisible() and not s.quick and s.hotkeys==hotkeys.DEFAULTS
        capture(panel,"write-error")
        panel.recheck.click()
        capture(panel,"custom")
        panel.save.click()
        assert not panel.isVisible() and s.quick and s.hotkeys==draft
        assert set(w.keys.active)==set(hotkeys.DEFAULTS)-{"undo"}
        panel.deleteLater()
        assert draft["quick"] in w.clip.text() and draft["trade"] in w.lot_btn.toolTip()
        assert draft["save"] in w.actions.save.text() and "F11" not in w.actions.save.text()
        assert all(draft[name] in " ".join(w.hud.key_lines) for name in hotkeys.HUD.values())
        assert draft["editor"] in w.editor.hint.text()
        assert w.hud.grab().save(str(directory/"hotkeys-hud.png"))
        capture_finding(w,directory/"hotkeys-save.png")
        w.keys.active["save"].call()
        assert "save" not in w.keys.active and draft["undo"] in w.actions.save.text()
        capture_finding(w,directory/"hotkeys-undo.png")
        w.keys.active["undo"].call()
        assert s.copies==original
        w.dismiss_result()
        w.toggle_editor()
        assert not set(("compact","next","section")).intersection(w.keys.active)
        assert draft["editor"] in w.editor.hint.text()
        w.toggle_editor()
        assert "next" in w.keys.active
        w.toggle()
        assert "next" not in w.keys.active
        panel=ShortcutPanel(w)
        panel.reset.click()
        assert panel.values()==(hotkeys.DEFAULTS,True,True)
        panel.enabled["quick"].click()
        panel.save.click()
        assert s.hotkeys==hotkeys.DEFAULTS and not s.quick
        panel.deleteLater()
        w.keys.close()
        assert not live
    w.sync_keys()


def check_native_shortcuts(w,app,directory):
    """Use a separate Windows registration as a competitor, without sending keystrokes."""
    import ctypes
    from ctypes import wintypes
    from session import Session
    from unittest.mock import patch
    from shortcut_panel import ShortcutPanel

    def inspect():
        dialog=app.activeModalWidget()
        if isinstance(dialog,ShortcutPanel):
            try:
                status["panel"]=dialog.grab().save(str(directory/"hotkeys-windows.png"))
                status["bounds"]=dialog.screen().availableGeometry().contains(dialog.geometry())
            finally:dialog.reject()

    status={}
    QTimer.singleShot(100,inspect)
    w.keys_btn.click()
    assert status.get("panel") and status.get("bounds"),status
    register=w.keys.register
    for chord in ("Ctrl+Alt+Shift+F23","Ctrl+Alt+Shift+F24","Ctrl+Alt+Shift+F22"):
        other=register(chord)
        if not other.bound:continue
        defaults=w.s.hotkeys.copy()
        keys=dict(defaults,quick=chord)
        try:
            assert "quick" in w.keys.probe(keys)
            old=w.keys.active.copy()
            assert "quick" in w.apply_keys(keys,True,w.s.lot_shortcut)
            assert w.keys.active==old and not w.s.quick and w.s.hotkeys==defaults
            assert not set(old).intersection(w.keys.probe(keys))
            status["conflict"]=w.keys.probe(keys)["quick"]
        finally:other.close()
        assert "quick" not in w.keys.probe(keys)
        with TemporaryDirectory() as tmp,patch.object(w.s,"config",Path(tmp)/"local.json"):
            assert not w.apply_keys(keys,True,w.s.lot_shortcut)
            assert w.keys.active["quick"].chord==chord and chord in w.clip.text()
            status["rebound"]=chord
            # A local MSG structure exercises routing without posting input to any window.
            native=w.keys.active["quick"]
            calls=[]
            native.call=lambda:calls.append(1)
            msg=wintypes.MSG()
            msg.message=0x312
            msg.wParam=native.number
            assert native.nativeEventFilter(b"windows_dispatcher_MSG",ctypes.addressof(msg))[0]
            app.processEvents()
            assert calls==[1]
            native.nativeEventFilter(b"windows_dispatcher_MSG",ctypes.addressof(msg))
            w.sync_keys()
            app.processEvents()
            assert calls==[1]
            status["simulated_message"]=True
            profile=Session(w.s.config)
            assert profile.quick and profile.hotkeys==keys
            before=w.s.config.read_bytes()
            with patch.object(Path,"replace",side_effect=OSError("test")):
                try:w.apply_keys(defaults,False,w.s.lot_shortcut)
                except OSError:pass
                else:raise AssertionError("Expected failed settings write")
            assert w.s.config.read_bytes()==before and w.keys.active["quick"].chord==chord
            assert w.s.hotkeys==keys and w.s.quick
            assert not w.apply_keys(defaults,False,w.s.lot_shortcut)
            assert "quick" not in w.keys.active and not Session(w.s.config).quick
            assert "quick" not in w.keys.probe(keys)
            status["rollback"]=True
        status["released"]=chord
        break
    return status


def check_window_sizes(w,app,directory):
    from PySide6.QtCore import QRect
    from PySide6.QtTest import QTest
    from unittest.mock import patch

    def inside(window,controls):
        for widget in controls:
            rect=QRect(widget.mapTo(window,QPoint()),widget.size())
            assert widget.isVisible() and window.rect().contains(rect), (widget,rect,window.size())

    motion=w.s.animations
    w.set_motion(False)
    w.switch(GEAR)
    w.search.setText("Boots1")
    w.status.setCurrentText(NEED)
    w.search.setFocus(Qt.FocusReason.TabFocusReason)
    target=w.pick
    assert target.entry.key=="Boots1"
    for width,height in ((915,456),(960,516),(995,640),(1366,768),(1440,900)):
        w.resize(width,height)
        QTest.qWait(60)
        assert (w.width(),w.height())==(width,height)
        assert w.pick is w.board.pick is target and w.search.text()=="Boots1"
        assert w.status.currentText()==NEED and w.focusWidget() is w.search
        assert w.scroll.horizontalScrollBar().maximum()==0
        assert not w.details.horizontalScrollBar().isVisible()
        assert w.state.height()>=w.state.heightForWidth(w.state.width())
        inside(w,[w.rail,w.dashboard,w.stack,w.inspector,w.clip,w.search,w.status,w.settings_btn,w.keys_btn,*w.footer_actions])
        inside(w.inspector,[w.side_heading,w.pin_btn,w.subject,w.alt,w.state,w.details,
                            w.manage_slot,w.grade_help,w.drop_btn,*w.modes.values()])
        assert w.grab().save(str(directory/f"window-{width}.png"))
    w.search.clear()
    w.status.setCurrentIndex(0)
    w.board.pick=next(r for r in w.rows if r.entry.key=="Flask2")
    w.select(w.board.pick)
    w.resize(915,456)
    QTest.qWait(80)
    rect=next(rect for rect,row in w.board.hit if row is w.pick)
    viewport=w.scroll.viewport()
    assert viewport.rect().contains(rect.toAlignedRect().translated(w.board.mapTo(viewport,QPoint())))
    assert w.grab().save(str(directory/"lower-slot.png"))
    long_name="Сапоги неукротимой поступи последнего защитника древнего города"
    with patch.object(target.entry,"unique",long_name):
        w.board.pick=target
        w.select(target)
        w.reveal_pick()
        app.processEvents()
        assert w.subject.text().endswith("…") and long_name in w.subject.toolTip()
        assert "ИСТОЧНИКИ" in w.details.toPlainText()
        inside(w.inspector,[w.state,w.manage_slot,*w.modes.values()])
        assert w.grab().save(str(directory/"long-ru.png"))
        w.resize(995,640)
        QTest.qWait(60)
        assert w.subject.text()==long_name and w.provenance.isVisible()
        inside(w.inspector,[w.state,w.manage_slot,*w.modes.values()])
    w.resize(915,456)
    for kind in (SKILL,TREE):
        w.switch(kind)
        QTest.qWait(60)
        inside(w,[w.stack,w.inspector,w.tally,w.search,w.status])
        inside(w.inspector,[w.state,w.details,*w.modes.values()])
        assert w.grab().save(str(directory/("compact-tree.png" if kind==TREE else "compact-skills.png")))
    w.toggle_editor()
    app.processEvents()
    assert w.hud.area().contains(w.editor.geometry())
    inside(w.editor,[w.editor.items,w.editor.detail,*w.editor.buttons.values()])
    assert w.editor.grab().save(str(directory/"compact-editor.png"))
    w.toggle_editor()
    dialog_labels(app,w.overlay_options,directory/"settings-save.png",focus_save=True)
    w.set_motion(motion)


def run(w,app):
    report={"builds":{}, "hotkey":"overlay" in w.keys.active}
    directory=APP_DIR/"preview"
    directory.mkdir(parents=True,exist_ok=True)
    s=w.s
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.resize(1240,805)
    w.show()
    app.processEvents()
    assert not app.windowIcon().isNull()
    assert s.guide and not s.demo
    assert s.empty and not s.rows and w.landing.isVisible() and not w.dashboard.isVisible()
    assert w.grab().save(str(directory/"start.png"))
    w.resize(915,456)
    app.processEvents()
    assert w.landing.rect().contains(w.file_btn.mapTo(w.landing,w.file_btn.rect().bottomRight()))
    assert w.landing.rect().contains(w.site_btn.mapTo(w.landing,w.site_btn.rect().bottomRight()))
    assert w.grab().save(str(directory/"compact-start.png"))
    w.resize(1240,805)
    w.toggle_editor()
    assert not w.editor.isVisible()
    labels=dialog_labels(app,w.overlay_options,directory/"empty-settings.png")
    assert "Откройте билд для предпросмотра" in labels and "Ctrl+Alt" not in labels
    from PySide6.QtWidgets import QFileDialog
    original=QFileDialog.getOpenFileName
    try:
        QFileDialog.getOpenFileName=lambda *args:(str(next(iter(PRESETS))),"")
        w.file_btn.click()
    finally:
        QFileDialog.getOpenFileName=original
    assert w.dashboard.isVisible() and not w.landing.isVisible()
    report["empty_start"]=True
    from catalog import tree_for, MOD_INDEX
    for version,h in (("0_3","43155"),("0_4","39369"),("0_5","")):
        nodes=tree_for(version)
        assert any(k.startswith(version+":") for k in nodes)
        if h:assert nodes[version+":"+h]["name"]
    assert len(MOD_INDEX)>=200
    def capture_catalog():
        dialog=app.activeModalWidget()
        if dialog:
            try:report["catalog"]=dialog.grab().save(str(directory/"catalog.png"))
            finally:dialog.reject()
    QTimer.singleShot(90,capture_catalog)
    w.catalog_btn.click()
    assert report.get("catalog")
    def capture_updates():
        dialog=app.activeModalWidget()
        if dialog:
            try:report["updates"]=dialog.grab().save(str(directory/"updates.png"))
            finally:dialog.reject()
    QTimer.singleShot(90,capture_updates)
    w.release_btn.click()
    assert report.get("updates")
    w.stage.setCurrentIndex(1)
    app.processEvents()
    check_tree_edit(w,app,directory)
    report["passive_transfer"]=True
    assert any(r.state=="Новое" for r in w.rows)
    assert w.grab().save(str(directory/"guide.png"))
    w.status.setCurrentText("Что нового")
    assert w.rows and all(r.state in ("Новое","Изменено") for r in w.rows)
    w.status.setCurrentIndex(0)
    for key,status in [("SkillGemBloodiedBlade",OK),("SupportGemMartialTempo",NEED)]:
        row=next(r for r in w.rows if r.entry.key==key)
        w.select(row)
        w.modes[status].click()
    w.stage.setCurrentIndex(2)
    app.processEvents()
    check_mini(w,directory)
    check_node_identity(w,app,directory)
    report["node_identity"]=True
    report["mini_effect"]=True
    assert s.inherited==2
    assert {r.entry.key:r.state for r in w.rows if r.automatic}=={"SkillGemBloodiedBlade":OK,"SupportGemMartialTempo":NEED}
    w.status.setCurrentText("Вручную")
    assert len(w.rows)==2
    w.select(next(r for r in w.rows if r.state==NEED))
    assert "Акт 2" in w.provenance.text()
    assert w.grab().save(str(directory/"act-3.png"))
    w.status.setCurrentIndex(0)
    w.stage.setCurrentIndex(1)
    for key in ("SkillGemBloodiedBlade","SupportGemMartialTempo"):
        w.mark(next(r for r in w.rows if r.entry.key==key),None)
    assert not s.marked
    report["gem_transfer"]=True
    w.stage.setCurrentIndex(0)
    w.toast.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    for card in (w.tip,w.find_card,w.actions):
        card.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.show_result("Item Class: Boots\nRarity: Rare\nSample\nMail Sabatons\n--------\n10% increased Movement Speed")
    assert "1 из 2" in w.result_body.text()
    assert w.find_card.isVisible() and w.find_active and w.timeout.isActive()
    def adjust():
        dialog=app.activeModalWidget()
        if dialog:
            try:
                dialog.findChild(QSlider,"find_opacity").setValue(61)
                dialog.findChild(QSlider,"find_seconds").setValue(4)
                dialog.findChild(QSlider,"find_x").setValue(0)
                dialog.findChild(QSlider,"find_y").setValue(100)
                dialog.grab().save(str(directory/"find-options.png"))
            finally:dialog.reject()
    QTimer.singleShot(60,adjust)
    w.check_dialog()
    assert abs(w.find_card.windowOpacity()-.61)<.01
    area=w.find_area()
    assert abs(w.find_card.x()-area.left()-12)<3
    assert abs(w.actions.geometry().bottom()-area.bottom()+12)<3
    assert w.actions.y()==w.find_card.y()+w.find_card.height()
    assert abs(w.actions.windowOpacity()-.61)<.01
    report["find_position"]=True
    w.show_result("Класс предмета: Амулеты\nРедкость: Редкий\nПример\nАлый амулет\n--------\n+7(5-7) ко всем характеристикам")
    assert w.find_card.title=="Пример" and w.timeout.interval()==4000 and w.timeout.remainingTime()>2500
    assert w.find_card.windowFlags()&Qt.WindowType.WindowTransparentForInput
    w.dismiss_result()
    assert not s.copies and not w.find_card.isVisible() and not w.timeout.isActive()
    report["immediate_recheck"]=True
    def check_preview():
        dialog=app.activeModalWidget()
        if dialog:
            try:
                next(b for b in dialog.findChildren(QPushButton) if b.text()=="Показать пример").click()
                report["find_preview"]=w.find_card.isVisible() and w.result_title.text()=="Предпросмотр"
            finally:dialog.reject()
    QTimer.singleShot(60,check_preview)
    w.check_dialog()
    assert report.get("find_preview") and not s.copies
    boots="Item Class: Boots\nRarity: Magic\nOther boots\n--------\n9% increased Movement Speed\n+6% to Lightning Resistance"
    s.paste_item("Boots1",boots)
    w.refresh()
    w.switch(GEAR)
    item=next(r for r in w.rows if r.entry.key=="Boots1")
    w.select(item)
    app.processEvents()
    assert len(w.board.hit)==len(w.rows)
    pos=next(rect.center().toPoint() for rect,r in w.board.hit if r is item)
    w.board.hovered.emit(item,w.board.mapToGlobal(pos))
    w.reveal_item()
    assert w.tip.isVisible() and w.tip.grab().save(str(directory/"hover.png"))
    w.board.hovered.emit(None,None)
    assert not w.tip.isVisible()
    report["hover"]=True
    assert item.rating.good and not w.meter.isHidden() and w.meter.value()==item.rating.score
    assert "9% → 10%" in w.details.toPlainText()
    assert "НАДЕТО" in w.details.toPlainText() and "Скорость передвижения" in w.details.toPlainText()
    assert w.trade_btn.isEnabled() and w.trade_btn.isVisible()
    assert w.inspector.grab().save(str(directory/"trade-inspector.png"))
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QDesktopServices, QMouseEvent
    from trade import search as trade_search
    links=[]
    original=QDesktopServices.openUrl
    try:
        QDesktopServices.openUrl=lambda url:links.append(bytes(url.toEncoded()).decode()) or True
        w.trade_btn.click()
        left=Qt.MouseButton.LeftButton
        w.board.mouseDoubleClickEvent(QMouseEvent(QEvent.Type.MouseButtonDblClick,
            QPointF(pos),QPointF(w.board.mapToGlobal(pos)),left,left,Qt.KeyboardModifier.NoModifier))
        assert links==[trade_search(item.entry).url(s.trade_league)]*2
        def edit_trade():
            dialog=app.activeModalWidget()
            if not dialog:return
            try:
                dialog.league.setCurrentText("Standard")
                dialog.flexible.setChecked(False)
                dialog.exact.setChecked(True)
                first=next(iter(dialog.inputs.values()))
                first[1].setText("5")
                dialog.grab().save(str(directory/"trade-filters.png"))
                dialog.launch.click()
            finally:
                if dialog.isVisible():dialog.reject()
        QTimer.singleShot(60,edit_trade)
        w.trade_options.click()
        strict=trade_search(item.entry,False)
        options={i:f.minimum for i,f in enumerate(strict.filters)}
        options[0]=5
        assert len(links)==3 and links[-1]==strict.url("Standard",True,options)
        report["trade"]=True
    finally:
        QDesktopServices.openUrl=original
    from PySide6.QtCore import QUrl
    w.details.anchorClicked.emit(QUrl("details"))
    assert w.expanded and "СОВПАДЕНИЕ С ЦЕЛЬЮ" in w.details.toPlainText()
    w.details.anchorClicked.emit(QUrl("details"))
    assert not w.expanded and "СОВПАДЕНИЕ С ЦЕЛЬЮ" not in w.details.toPlainText()
    report["boots_score"]=item.rating.score
    for ledger in (True,False):
        w.views[int(ledger)].click()
        app.processEvents()
        assert w.board.ledger==ledger and w.pick is item and w.board.pick is item
        assert w.views[int(ledger)].isChecked() and not w.views[1-int(ledger)].isChecked()
        for rect,target in w.board.hit:
            assert w.board.at(rect.center()) is target
            assert not any(rect.intersects(other) for other,r in w.board.hit if target is not r)
        assert len(w.board.hit)==len(w.rows)
        if ledger:
            w.search.setText("Boots")
            assert w.pick is item and w.rows and len(w.board.hit)==len(w.rows)
            w.search.clear()
            w.page_fx.clear()
            assert w.grab().save(str(directory/"gear-list.png"))
    report["gear_views"]=True
    lot="SampleMail Sabatons\nBoots\nArmour: 25\n+6% to Lightning Resistance\n15% increased Movement Speed\n~b/o 3 exalted"
    saved_boots=s.copies["Boots1"]
    s.current.level=12
    w.show_result(lot)
    app.processEvents()
    assert w.pending_gear.listing.price=="3 exalted"
    assert w.find_card.content.candidate.item=="Mail Sabatons"
    assert not w.equip_hot and not w.timeout.isActive()
    assert w.find_card.goal_lines and "следующий лот" in w.actions.save.text()
    w.commit_change()
    assert s.copies["Boots1"]==saved_boots
    capture_finding(w,directory/"trade-preview.png")
    check_comparison_sizes(w,directory,"trade")
    w.show_result(lot.replace("15%","5%"),trade=True)
    assert w.find_card.new<w.find_card.old and not w.pending_gear.saved
    w.actions.cancel.click()
    assert s.copies["Boots1"]==saved_boots and not w.pending_gear
    report["trade_preview"]=True
    report["trade_shortcut"]="trade" in w.keys.active
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    t=w.trade_drop
    t.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.drop_btn.click()
    assert t.isVisible() and t.grab().save(str(directory/"drop-trade.png"))
    data=QMimeData()
    args=(Qt.DropAction.CopyAction,data,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    data.setUrls([QUrl("https://example.org/")])
    ev=QDragEnterEvent(QPoint(50,30),*args)
    app.sendEvent(t,ev)
    assert not ev.isAccepted() and not w.pending_gear
    data.clear()
    data.setText(lot.split("~b/o")[0].strip())
    ev=QDragEnterEvent(QPoint(50,30),*args)
    app.sendEvent(t,ev)
    assert ev.isAccepted() and t.property("ready")
    ev=QDropEvent(QPointF(50,30),*args)
    app.sendEvent(t,ev)
    assert ev.isAccepted() and w.pending_gear.listing and w.pending_gear.slot=="Boots1"
    assert w.pending_gear.source.name=="Trade · перетаскивание" and s.copies["Boots1"]==saved_boots
    assert not w.equip_hot and not t.property("ready")
    w.dismiss_result()
    t.close()
    assert not w.drop_btn.isChecked()
    def capture_extension():
        dialog=app.activeModalWidget()
        if dialog:
            try:
                browser=dialog.findChild(QComboBox)
                browser.setCurrentText("Brave")
                assert any("brave://extensions/" in b.text() for b in dialog.findChildren(QPushButton))
                report["extension_setup"]=dialog.grab().save(str(directory/"extension-setup.png"))
            finally:dialog.reject()
    QTimer.singleShot(90,capture_extension)
    w.extension_help()
    assert report.get("extension_setup")
    report["drop_trade"]=True
    assert w.grab().save(str(directory/"rating.png"))
    assert w.analysis_button.isVisible()
    # Synthetic replacement, compared with the equipped pair, never auto-equipped.
    s.current.level=12
    better=boots.replace("Other boots","Better boots").replace("9%","12%")
    w.show_result(better)
    app.processEvents()
    assert "Стоит заменить" in w.result_body.text() and (w.find_card.old,w.find_card.new)==(93,100) and w.find_card.lines
    assert w.actions.save.primary
    capture_finding(w,directory/"upgrade.png")
    old=s.copies["Boots1"]
    w.actions.save.click()
    assert s.copies["Boots1"].item=="Better boots" and w.pending_gear.saved
    capture_finding(w,directory/"saved.png")
    w.actions.save.click()
    assert s.copies["Boots1"]==old
    report["quick_equip"]=True
    check_retry(w,directory,better,lot)
    check_shortcuts(w,app,directory,better,lot)
    report["shortcut_states"]=True
    report["retry"]=True
    s.current.level=12  # Reapply the synthetic level after rebuilding the snapshot.
    w.show_result(better.replace("+6% to Lightning Resistance","+30 to maximum Life"))
    assert "Оставьте надетую" in w.result_body.text()
    assert not w.actions.save.primary and w.actions.save.isEnabled()
    check_comparison_sizes(w,directory,"loss")
    assert s.copies["Boots1"].item=="Other boots"
    w.dismiss_result()
    report["compared_equipped"]=True
    w.stage.setCurrentIndex(1)
    w.show_result("Класс предмета: Кольца\nРедкость: Редкий\nПечать грозы\nКольцо с топазом\n--------\n+20 к максимуму здоровья")
    w.actions.tabs["Ring2"].click()
    app.processEvents()
    assert w.find_card.content.row.entry.key=="Ring2"
    capture_finding(w,directory/"rings.png")
    assert w.find_card.content.decision.tone=="neutral" and w.actions.save.isEnabled()
    check_comparison_sizes(w,directory,"ring")
    w.actions.save.click()
    assert "Ring2" in s.copies and "Ring1" not in s.copies
    w.actions.save.click()
    w.actions.cancel.click()
    assert "Ring2" not in s.copies and not w.actions.isVisible()
    w.show_result(better)
    w.show_result("")
    assert not w.pending_gear and not w.actions.isVisible() and not w.equip_hot
    w.dismiss_result()
    for n in (1,2,3):
        w.set_buttons[n-1].click()
        app.processEvents()
        assert s.weapon_set==n
        assert all(not r.entry.key.startswith(("Weapon","Offhand")) or r.entry.key.endswith(str(n)) for r in w.rows)
        assert any(r.entry.key=="Boots1" for r in w.rows)
        assert len(w.board.hit)==len(w.rows)
        if n<3:assert any(r.entry.key=="Weapon"+str(n) for r in w.rows)
        assert w.grab().save(str(directory/f"set-{n}.png"))
    report["weapon_sets"]=True
    w.set_buttons[0].click()
    sword=("Класс предмета: Двуручные мечи\nРедкость: Редкий\nАлый клинок\nВолнообразный длинный меч\n"
           "--------\nФизический урон: 27-58\nАтак в секунду: 1.31\n--------\n"
           "52% увеличение физического урона\n5% повышение скорости атаки")
    for key,name in (("Weapon1","Гнев бури"),("Weapon2","Мучимый укус"),("Offhand2","Удар грома")):
        s.paste_item(key,sword.replace("Алый клинок",name))
    w.refresh()
    original=s.copies.copy()
    w.show_result(sword.replace("27-58","32-65").replace("52%","72%"))
    app.processEvents()
    pick=w.actions
    assert pick.set_picker.isVisible() and pick.set_tabs[1].isChecked()
    pick.set_tabs[2].click()
    app.processEvents()
    assert w.find_card.content.equipped.display_name=="Мучимый укус"
    capture_finding(w,directory/"weapons.png")
    assert w.find_card.content.decision.tone=="caution" and not pick.save.primary
    check_comparison_sizes(w,directory,"sword")
    report["comparison_sizes"]=True
    pick.tabs["Offhand2"].click()
    assert w.find_card.content.equipped.display_name=="Удар грома"
    pick.set_tabs[3].click()
    assert w.find_card.content.equipped is None and w.find_card.content.row.outside
    assert w.pending_gear.slot=="Offhand3"
    pick.set_tabs[2].click()
    assert s.weapon_set==1 and s.copies==original
    pick.save.click()
    assert s.copies["Offhand2"].display_name=="Алый клинок" and not pick.set_picker.isVisible()
    pick.save.click()
    assert s.copies==original and pick.set_tabs[2].isChecked()
    w.show_result("Item Class: Shields\nRarity: Magic\nHardwood Targe\n--------\n+20 to maximum Life")
    pick.set_tabs[3].click()
    assert not pick.picker.isVisible() and w.pending_gear.slot=="Offhand3"
    w.dismiss_result()
    for key in ("Weapon1","Weapon2","Offhand2"):s.clear_item(key)
    w.refresh()
    report["weapon_picker"]=True
    w.stage.setCurrentIndex(0)
    def choose_skill():
        dialog=app.activeModalWidget()
        if not dialog:return
        try:
            dialog.findChild(QComboBox).setCurrentIndex(1)
            assert dialog.grab().save(str(directory/"analysis.png"))
            dialog.findChild(QPushButton).click()
        finally:
            if dialog.isVisible():dialog.reject()
    QTimer.singleShot(60,choose_skill)
    w.analysis_button.click()
    assert s.analysis.main==s.analysis.choices[0] and s.scope in s.main_choices
    s.choose_main("")
    report["analysis"]=True
    s.snapshot(DEMO)
    w.refresh()
    for path in PRESETS:
        stages=load(path)
        assert s.by_link(stages[0].link)
        seen=0
        for stage in stages:
            for e in stage.entries:
                assert not w.art.icon(e).isNull(), e.key
                seen+=1
        report["builds"][path.stem]=[len(stages),seen]
        # Exercise multiline passives and long gear lists in the bundled executable.
        for i in range(len(s.goal.data)):
            s.stage=i
            s.rebuild()
            w.hud.refresh(s)
            for row in s.rows:
                w.hud.row=row
                w.hud.page=0
                w.hud.content()
                for page in range(w.hud.pages):
                    w.hud.page=page
                    w.hud.content()
                    if row.entry.kind==GEAR:assert len(w.hud.lines)==len(w.hud.bullets)
                    report["hud_pages"]=report.get("hud_pages",0)+1
        s.stage=0
        s.rebuild()
        w.refresh()
        for kind,name in zip(KINDS,["skills","gear","tree"]):
            w.switch(kind)
            app.processEvents()
            if kind==GEAR:
                w.board.pick=next(r for r in w.rows if r.entry.key=="Boots1")
                w.select(w.board.pick)
            if kind==TREE:
                assert len(w.map.keys)>10
                w.map.zoom(1.3)
                w.map.fit()
            app.processEvents()
            if path.stem=="flash":
                assert w.grab().save(str(directory/(name+".png")))
            # Use real inspector controls, including reverting to the original source.
            old=w.pick
            for value in (OK,NEED):
                w.modes[value].click()
                assert w.pick.state==value and w.pick.automatic.state==old.state
                assert w.modes[value].isChecked()
            w.status.setCurrentText("Вручную")
            assert len(w.rows)==1
            w.modes[None].click()
            assert not w.rows and not s.marked
            w.status.setCurrentIndex(0)
            assert next(r for r in w.rows if r.requirement==old.requirement).state==old.state
            report["manual_checks"]=report.get("manual_checks",0)+1
        w.stage.setCurrentIndex(8)
        app.processEvents()
        assert len(w.rows)>100
        for mode in [1,2,3,0]:
            w.weapon.setCurrentIndex(mode)
            assert w.rows
        w.stage.setCurrentIndex(0)
        w.switch(SKILL)
        w.search.setText("клинок")
        assert w.rows
        w.search.setText("Bloodied Blade")
        assert w.rows
        w.search.clear()
        w.status.setCurrentIndex(1)
        assert all(r.state==NEED for r in w.rows)
        w.status.setCurrentIndex(0)
    w.hud.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.toggle()
    app.processEvents()
    assert w.hud.isVisible() and w.hud.windowFlags()&Qt.WindowType.WindowTransparentForInput
    assert w.hud.windowFlags()&Qt.WindowType.WindowDoesNotAcceptFocus
    assert w.hud.grab().save(str(directory/"hud.png"))
    report["hud_keys"]=sorted(w.hud.available)
    w.overlay_key(5)
    assert w.hud.height()==102
    w.overlay_key(5)
    w.overlay_key(6)
    assert w.hud.options["section"]==1
    w.overlay_key(7)
    assert w.hud.index==1
    w.hud.category(0)
    for kind in KINDS:
        w.switch(kind)
        w.pin_card()
        assert w.hud.row.entry.kind==kind and w.hud.pin==w.pick.requirement
        assert not w.hud.grab().isNull()
    w.stage.setCurrentIndex(1)
    assert not w.hud.pin
    for zoom in (75,100,150):
        w.hud.options.update(scale=zoom,x=100,y=100)
        w.hud.position()
        assert w.hud.area().contains(w.hud.geometry())
    editor=w.editor
    editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.toggle_editor()
    assert editor.isVisible() and not w.hud.isVisible()
    assert not editor.windowFlags()&Qt.WindowType.WindowTransparentForInput
    assert editor.windowFlags()&Qt.WindowType.WindowDoesNotAcceptFocus
    for kind in KINDS:
        editor.tabs[kind].click()
        app.processEvents()
        assert editor.rows and w.hud.area().contains(editor.geometry())
        req=editor.rows[editor.items.currentRow()].requirement
        for value in (NEED,OK,None):
            editor.buttons[value].click()
            assert next(r for r in s.rows if r.requirement==req).override==value
        if kind==SKILL:assert editor.grab().save(str(directory/"editor.png"))
    w.toggle_editor()
    assert not editor.isVisible() and w.hud.isVisible()
    report["editor"]=True
    report["hud_checks"]=True
    w.hud.options.update(scale=100,x=1,y=12)
    w.stage.setCurrentIndex(0)
    w.toggle()
    assert "next" not in w.keys.active and not w.hud.isVisible()
    report["native_shortcuts"]=check_native_shortcuts(w,app,directory)
    check_window_sizes(w,app,directory)
    report["window_sizes"]=True
    report["qt_scale"]=w.devicePixelRatioF()
    report["available"]=app.primaryScreen().availableGeometry().getRect()
    w.resize(995,640)
    app.processEvents()
    assert w.width()<=1000, w.width()
    with TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/"test.xml"
        xml=DEMO.read_text("utf8")
        snapshot.write_text(xml,"utf8")
        s.snapshot(snapshot)
        w.refresh()
        def checked():
            return [r.state for r in s.rows if r.entry.key in ("Boots1","SupportGemTireless","projectiles21_")]
        assert checked()==[NEED]*3
        updated=(xml.replace('nameSpec="Intimidate"/>','nameSpec="Intimidate"/><Gem gemId="Metadata/Items/Gem/SupportGemTireless"/>')
                .replace("5% increased Movement Speed","10% increased Movement Speed\n6% increased Rarity of Items found\n+10 to maximum Life\n+5 to Strength\n+9 to Armour\n+6 to Evasion Rating")
                .replace("59915,2455,48588","59915,2455,48588,13081"))
        start=time.monotonic()
        snapshot.write_text(updated,"utf8")
        while checked()!=[OK]*3 and time.monotonic()-start<4:
            app.processEvents()
            time.sleep(.01)
        assert checked()==[OK]*3
        report["refresh_ms"]=round((time.monotonic()-start)*1000)
    native=list(w.keys.active.values())
    w.close()
    assert not w.keys.active and not any(handle.bound for handle in native)
    report["ok"]=True
    (directory/"checks.json").write_text(json.dumps(report,indent=2),"utf8")
