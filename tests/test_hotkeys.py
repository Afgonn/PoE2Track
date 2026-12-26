import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import hotkeys
from session import Session


class Profiles(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"local.json"

    def read(self,**values):
        self.path.write_text(json.dumps(dict(stage=0,animations=False,find_seconds=9,**values)),"utf8")
        return Session(self.path)

    def test_old_profile_and_optional_map(self):
        old=self.read(lot_shortcut=False)
        self.assertEqual(old.hotkeys,hotkeys.DEFAULTS)
        self.assertFalse(old.quick or old.lot_shortcut)
        old.save()
        self.assertNotIn("hotkeys",json.loads(self.path.read_text("utf8")))
        profile=self.read(hotkeys={"trade":" alt +CTRL+l "},quick=False)
        self.assertEqual(profile.hotkeys,{**hotkeys.DEFAULTS,"trade":"Ctrl+Alt+L"})
        self.assertTrue(profile.lot_shortcut)
        self.assertFalse(profile.quick)
        profile.save()
        restarted=Session(self.path)
        self.assertEqual(restarted.hotkeys,profile.hotkeys)
        self.assertFalse(restarted.quick or restarted.animations)
        self.assertEqual(restarted.find_seconds,9)

    def test_bad_values_and_duplicate_fallback(self):
        for raw in ([],None,False,3,"Ctrl+Alt+L",{"trade":{}},{"trade":"Ctrl+Alt+Alt+L"},
                    {"save":"F9"},{"editor":"Ctrl+F"},{"next":"Ctrl+Alt+F12"},
                    {"trade":"Ctrl+Alt+F9","quick":"Ctrl+Alt+F5","compact":"Ctrl+Alt+F9"}):
            with self.subTest(raw=raw):
                profile=self.read(hotkeys=raw,quick=True,lot_shortcut=False)
                self.assertEqual(profile.hotkeys,hotkeys.DEFAULTS)
                self.assertFalse(profile.initial_error or profile.lot_shortcut or profile.animations)
                self.assertTrue(profile.quick)
        self.assertEqual(hotkeys.preferences({"bad":[],"trade":"Ctrl+Alt+L","quick":True}),
                         dict(hotkeys.DEFAULTS,trade="Ctrl+Alt+L"))

    def test_normalization_and_key_codes(self):
        for chord in hotkeys.DEFAULTS.values():
            self.assertEqual(hotkeys.canonical(chord),chord)
        self.assertEqual(hotkeys.native_keys("Ctrl+Alt+Shift+F11"),(0x7a,7))
        self.assertEqual(hotkeys.native_keys("Ctrl+Alt+L"),(ord("L"),3))
        keys=dict(hotkeys.DEFAULTS,quick=hotkeys.canonical(" alt + ctrl + f8 "))
        self.assertEqual(set(hotkeys.validate(keys)),{"overlay","quick"})
        self.assertEqual(hotkeys.preferences({"editor":"Ctrl+Alt+F8","overlay":"Ctrl+Alt+F10"})["overlay"],
                         hotkeys.DEFAULTS["editor"])


class Registrations(unittest.TestCase):
    def setUp(self):
        self.live=set()
        self.busy=set()
        live,busy=self.live,self.busy
        class Native:
            def __init__(self,chord):
                self.chord=chord
                self.bound=chord not in busy|live
                self.error="Занято в Windows"
                if self.bound:live.add(chord)
            def close(self):
                if self.bound:live.remove(self.chord)
                self.bound=False
        self.manager=hotkeys.Bindings(Native)
        self.callbacks={"overlay":Mock(),"editor":Mock()}
        self.keys=hotkeys.DEFAULTS.copy()
        self.manager.sync(self.keys,self.callbacks)
        self.before=self.manager.active.copy()
        self.original=self.live.copy()

    def tearDown(self):
        self.manager.close()
        self.assertFalse(self.live)

    def test_swap_and_no_double_calls(self):
        self.assertFalse(self.manager.probe(self.keys))
        self.assertEqual(self.live,self.original)
        keys=dict(self.keys,overlay=self.keys["editor"],editor=self.keys["overlay"])
        self.assertFalse(self.manager.sync(keys,self.callbacks,persist=Mock(),required=set(keys)))
        self.assertIs(self.manager.active["editor"],self.before["overlay"])
        self.before["overlay"].call()
        self.callbacks["editor"].assert_called_once()
        self.callbacks["overlay"].assert_not_called()

    def test_busy_before_commit_preserves_old_bindings(self):
        save=Mock()
        keys=dict(self.keys,overlay="Ctrl+Alt+G",next="Ctrl+Alt+H")
        self.assertFalse(self.manager.probe(keys))
        self.busy.add(keys["next"])
        errors=self.manager.sync(keys,self.callbacks,persist=save,required={"overlay","next"})
        self.assertIn("next",errors)
        save.assert_not_called()
        self.assertEqual(self.before,self.manager.active)
        self.assertEqual(self.live,self.original)
        self.busy.clear()
        self.manager.sync(keys,self.callbacks,persist=save,required={"overlay","next"})
        save.assert_called_once()
        self.assertEqual(self.live,{keys["overlay"],keys["editor"]})

    def test_save_failure_releases_staged_handles(self):
        keys=dict(self.keys,editor="Ctrl+Shift+I")
        def fail():
            self.assertTrue(self.original.issubset(self.live))
            self.assertIn(keys["editor"],self.live)
            raise OSError("test")
        with self.assertRaises(OSError):
            self.manager.sync(keys,self.callbacks,persist=fail,required={"editor"})
        self.assertEqual(self.live,self.original)
        self.assertEqual(self.manager.active,self.before)

    def test_context_and_retry(self):
        self.busy.add(self.keys["quick"])
        actions=dict(self.callbacks,quick=Mock(),save=Mock())
        self.manager.sync(self.keys,actions)
        self.assertEqual(self.live,self.original)
        self.busy.clear()
        self.manager.sync(self.keys,actions)
        self.assertIn("save",self.manager.active)
        del actions["save"]
        self.manager.sync(self.keys,dict(actions,undo=Mock()))
        self.assertNotIn(self.keys["save"],self.live)
        self.assertIn(self.keys["undo"],self.live)
        self.manager.sync(self.keys,self.callbacks)
        self.assertEqual(self.live,self.original)
