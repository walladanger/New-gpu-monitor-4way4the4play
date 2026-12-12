"""Launch and activity checks that do not require NVIDIA hardware."""
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import unittest

from app_controls import (ActivityStore, LaunchManager, ProfileStore, join_windows_arguments,
                          new_profile, split_windows_arguments)
from gpu_data import Reading
from gpu_data import Snapshot


class AppControlsTests(unittest.TestCase):
    def test_apps_tab_saves_selection_and_disables_missing_gpu(self):
        from dashboard import Dashboard
        with tempfile.TemporaryDirectory() as root:
            app = Dashboard(collect=False, persist=True, data_dir=root)
            try:
                reading = Reading("1", "GPU-stable", "Test card", 42, None, None, None, None, None)
                app.accept(Snapshot(time.monotonic(), time.time(), (reading,)), save=False)
                app.show_apps()
                tab = app.apps_page
                tab.add()
                tab._put(tab.name, "Worker")
                tab._put(tab.executable, sys.executable)
                tab._put(tab.directory, root)
                tab.gpu.set(next(iter(tab.gpu_values)))
                tab.save()
                self.assertEqual(ProfileStore(Path(root) / "app-profiles.json").load()[0].gpu_uuid, "GPU-stable")
                app.available.clear()
                tab.refresh()
                self.assertEqual(str(tab.launch_button.cget("state")), "disabled")
            finally:
                app.close()

    def test_profiles_follow_uuid_and_missing_paths_disable_launch(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "profiles.json"
            profile = new_profile("Worker", sys.executable, ["-V"], root, "GPU-stable")
            ProfileStore(path).save([profile])
            loaded = ProfileStore(path).load()[0]
            self.assertEqual(loaded.gpu_uuid, "GPU-stable")
            self.assertIsNone(loaded.launch_error({"GPU-stable"}))
            self.assertIn("GPU", loaded.launch_error({"GPU-other"}))
            loaded.executable = str(Path(root) / "missing.exe")
            self.assertIn("Executable", loaded.launch_error({"GPU-stable"}))

    def test_child_receives_selected_uuid_without_changing_parent(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "environment.txt"
            code = "import os,pathlib;pathlib.Path(r'%s').write_text(os.environ['CUDA_VISIBLE_DEVICES'])" % output
            profile = new_profile("Child", sys.executable, ["-c", code], root, "GPU-selected")
            manager = LaunchManager()
            state, process = manager.launch(profile, {"GPU-selected"})
            self.assertEqual(state, "Launched here")
            process.wait(timeout=10)
            self.assertEqual(output.read_text(), "GPU-selected")
            self.assertEqual(manager.state(profile)[0], "Exited")

    def test_activity_stores_device_provenance_and_leaves_gaps(self):
        with tempfile.TemporaryDirectory() as root:
            store = ActivityStore(Path(root) / "activity.sqlite3")
            profile = new_profile("Worker", sys.executable, [], root, "GPU-selected")
            reading = Reading("1", "GPU-selected", "Test", 42, None, None, None, None, None)
            now = time.time()
            store.record(profile, "Launched here", None, reading, now - 180)
            store.record(profile, "Exited", None, None, now)
            rows = store.timeline(profile.id, now)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0][4:], (42, "NVIDIA device-wide"))
            self.assertEqual(rows[1][4:], (None, "Unavailable"))
            self.assertGreater(rows[1][0] - rows[0][0], 1)

    def test_refresh_keeps_an_unsaved_gpu_choice_until_save(self):
        from dashboard import Dashboard
        with tempfile.TemporaryDirectory() as root:
            app = Dashboard(collect=False, persist=True, data_dir=root)
            try:
                first = Reading("0", "GPU-first", "Card A", 10, None, None, None, None, None)
                second = Reading("1", "GPU-second", "Card B", 20, None, None, None, None, None)
                start = time.time()
                app.accept(Snapshot(time.monotonic(), start, (first, second)), save=False)
                app.show_apps()
                tab = app.apps_page
                tab.add()
                tab._put(tab.name, "Worker")
                tab._put(tab.executable, sys.executable)
                tab._put(tab.directory, root)
                self._choose(tab, "GPU-first")
                tab.save()
                self._choose(tab, "GPU-second")
                self.assertEqual(str(tab.launch_button.cget("state")), "disabled")
                # The once-a-minute observation, a tab switch and a device-set refresh must not undo the pick.
                app.accept(Snapshot(time.monotonic(), start + 61, (first, second)), save=True)
                app.show_live()
                app.show_apps()
                tab.refresh()
                self.assertEqual(tab.gpu_values[tab.gpu.get()], "GPU-second")
                tab._put(tab.name, "Worker renamed")
                tab.save()
                saved = ProfileStore(Path(root) / "app-profiles.json").load()[0]
                self.assertEqual((saved.name, saved.gpu_uuid), ("Worker renamed", "GPU-second"))
                self.assertEqual(str(tab.launch_button.cget("state")), "normal")
            finally:
                app.close()

    def test_switching_profiles_discards_the_unsaved_gpu_choice(self):
        from dashboard import Dashboard
        with tempfile.TemporaryDirectory() as root:
            app = Dashboard(collect=False, persist=True, data_dir=root)
            try:
                first = Reading("0", "GPU-first", "Card A", 10, None, None, None, None, None)
                second = Reading("1", "GPU-second", "Card B", 20, None, None, None, None, None)
                app.accept(Snapshot(time.monotonic(), time.time(), (first, second)), save=False)
                app.show_apps()
                tab = app.apps_page
                for name in ("One", "Two"):
                    tab.add()
                    tab._put(tab.name, name)
                    tab._put(tab.executable, sys.executable)
                    tab._put(tab.directory, root)
                    self._choose(tab, "GPU-first")
                    tab.save()
                tab.listbox.selection_clear(0, "end")
                tab.listbox.selection_set(0)
                tab._select()
                self._choose(tab, "GPU-second")
                tab.listbox.selection_clear(0, "end")
                tab.listbox.selection_set(1)
                tab._select()
                tab.listbox.selection_clear(0, "end")
                tab.listbox.selection_set(0)
                tab._select()
                self.assertEqual(tab.gpu_values[tab.gpu.get()], "GPU-first")
            finally:
                app.close()

    def test_editing_other_fields_keeps_a_gpu_that_is_not_detected(self):
        from dashboard import Dashboard
        with tempfile.TemporaryDirectory() as root:
            ProfileStore(Path(root) / "app-profiles.json").save(
                [new_profile("Worker", sys.executable, ["-V"], root, "GPU-unplugged")])
            app = Dashboard(collect=False, persist=True, data_dir=root)
            try:
                present = Reading("0", "GPU-present", "Card A", 10, None, None, None, None, None)
                app.accept(Snapshot(time.monotonic(), time.time(), (present,)), save=False)
                app.show_apps()
                tab = app.apps_page
                self.assertIn("GPU-unplugged", tab.gpu.get())
                tab._put(tab.name, "Worker renamed")
                tab.save()
                saved = ProfileStore(Path(root) / "app-profiles.json").load()[0]
                self.assertEqual((saved.name, saved.gpu_uuid), ("Worker renamed", "GPU-unplugged"))
                self.assertEqual(str(tab.launch_button.cget("state")), "disabled")
            finally:
                app.close()

    def test_saving_without_touching_arguments_keeps_them_exactly(self):
        from dashboard import Dashboard
        arguments = ["--directory", "C:\\My Models\\", 'a"b', 'say "hi" there', ""]
        with tempfile.TemporaryDirectory() as root:
            ProfileStore(Path(root) / "app-profiles.json").save(
                [new_profile("Worker", sys.executable, arguments, root, "GPU-stable")])
            app = Dashboard(collect=False, persist=True, data_dir=root)
            try:
                stable = Reading("0", "GPU-stable", "Card A", 10, None, None, None, None, None)
                app.accept(Snapshot(time.monotonic(), time.time(), (stable,)), save=False)
                app.show_apps()
                tab = app.apps_page
                tab._put(tab.name, "Worker renamed")
                tab.save()
                self.assertEqual(ProfileStore(Path(root) / "app-profiles.json").load()[0].arguments, arguments)
            finally:
                app.close()

    def test_windows_arguments_follow_command_line_rules(self):
        cases = {
            '--directory "C:\\My Models\\\\"': ["--directory", "C:\\My Models\\"],
            'a\\"b': ['a"b'],
            '--model="C:\\My Models\\model.bin"': ["--model=C:\\My Models\\model.bin"],
            '"say \\"hi\\" there"': ['say "hi" there'],
            'C:\\path\\ next': ["C:\\path\\", "next"],
            '""  "" x': ["", "", "x"],
            '"a""b"': ['a"b'],
            '  -V\t-c  ': ["-V", "-c"],
            '': [],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(split_windows_arguments(text), expected)

    def test_displayed_arguments_round_trip_unchanged(self):
        generator = random.Random(5)
        alphabet = ' \t\\"ab:'
        for _ in range(5000):
            arguments = ["".join(generator.choice(alphabet) for _ in range(generator.randint(0, 7)))
                         for _ in range(generator.randint(0, 5))]
            with self.subTest(arguments=arguments):
                self.assertEqual(split_windows_arguments(join_windows_arguments(arguments)), arguments)

    @unittest.skipUnless(os.name == "nt", "checks the Windows C runtime's own argument parser")
    def test_parser_matches_what_a_windows_child_receives(self):
        with tempfile.TemporaryDirectory() as root:
            script = Path(root) / "echo_arguments.py"
            script.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
            for text in ('--directory "C:\\My Models\\\\"', 'a\\"b', '--model="C:\\My Models\\model.bin"',
                         '"a""b" c\\\\"d e"', '"" x'):
                with self.subTest(text=text):
                    line = subprocess.list2cmdline([sys.executable, str(script)]) + " " + text
                    received = json.loads(subprocess.run(line, capture_output=True, text=True,
                                                         check=True).stdout)
                    self.assertEqual(split_windows_arguments(text), received)

    @staticmethod
    def _choose(tab, uuid):
        tab.gpu.set(next(text for text, uid in tab.gpu_values.items() if uid == uuid))
        tab.gpu.event_generate("<<ComboboxSelected>>")
        tab.update()


if __name__ == "__main__":
    unittest.main()
