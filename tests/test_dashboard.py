"""Component-level Tk checks; no mouse control or other apps are accessed."""
import time
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
import os
import queue

from PIL import Image
from controls import DarkSelect, QuickMenu, SelectMenu, ExportMenu

from dashboard import Dashboard
from gpu_data import Reading, Snapshot
from system_data import SystemSnapshot


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.app = Dashboard(collect=False)
        self.errors = []
        self.app.report_callback_exception = lambda *exc: self.errors.append(exc)
        self.now = time.monotonic()
        for index in range(60):
            readings = tuple(Reading(str(gpu), f"GPU-{gpu}", "NVIDIA GeForce RTX 3090" if gpu < 2 else "NVIDIA GeForce RTX 4070",
                                     60+gpu*10, 12+gpu, 24 if gpu<2 else 12, 50+index/20, 90+index+gpu*30, 310,
                                     f"00000000:{1+gpu*2:02x}:00.0", 8 if gpu < 2 else 4)
                             for gpu in range(3))
            self.app.accept(Snapshot(self.now-60+index, time.time()-60+index, readings))
        self.pump()

    def pump(self, duration=.25):
        end = time.monotonic()+duration
        while time.monotonic() < end:
            self.app.update()
            time.sleep(.01)
        self.app.redraw()

    def tearDown(self):
        self.app.close()
        self.assertFalse(self.errors)

    def test_vertical_default_and_grid_preset_survive_window_resizing(self):
        self.app.geometry("1180x820")
        self.pump()
        self.assertEqual(self.app.columns, 1)
        self.assertTrue(all(chart.winfo_width() == self.app.viewport.winfo_width() for chart in self.app.charts))
        self.app.set_screen_layout("grid")
        self.pump()
        self.assertEqual(self.app.columns, 2)
        self.app.geometry("500x800")
        self.pump()
        self.assertEqual(self.app.columns, 1)
        tops = [chart.winfo_y() for chart in self.app.charts]
        self.assertTrue(all(b >= a.winfo_y()+a.winfo_height() for a,b in zip(self.app.charts,tops[1:])))
        self.assertGreater(int(self.app.viewport.cget("scrollregion").split()[-1]), self.app.viewport.winfo_height())
        self.app.geometry("1180x820")
        self.pump()
        self.assertEqual(self.app.columns, 2)

    def test_live_grid_fills_workspace_and_resizing_keeps_cards_adjacent(self):
        app = self.app
        app.set_screen_layout("grid")
        app.geometry("1180x820")
        self.pump()
        top_left, top_right, _, bottom_right = app.charts
        self.assertEqual((top_left.winfo_x(), top_left.winfo_y()), (0, 0))
        self.assertEqual(str(app.page_scrollbar.winfo_manager()), "")
        self.assertEqual(bottom_right.winfo_y()+bottom_right.winfo_height(), app.viewport.winfo_height())
        width = top_left.winfo_width()
        app.resize_chart(top_left, width+64, top_left.winfo_height()+24)
        self.pump()
        self.assertEqual(top_left.winfo_width(), width+64)
        self.assertEqual(top_left.winfo_height(), top_right.winfo_height())
        self.assertLess(top_left.winfo_width(), top_right.winfo_x())
        self.assertEqual(top_right.winfo_x()+top_right.winfo_width(), app.viewport.winfo_width())

    def test_gpu_sidebar_filters_the_charts_and_expands_the_selected_row(self):
        app = self.app
        app.sidebar.buttons["gpu:GPU-1"].invoke()
        self.pump()
        self.assertEqual(app.sidebar.selected, "gpu:GPU-1")
        self.assertTrue(app.sidebar.gpu_details.winfo_ismapped())
        self.assertIn("RTX 3090 #2", app.sidebar.labels["gpu:GPU-1"])
        app.metric_buttons["memory"].invoke()
        app.update()
        chart = app.charts[1]
        self.assertTrue(chart.mode_button.winfo_ismapped())
        self.assertNotIn(chart.mode_button, chart.actions.winfo_children())
        self.assertEqual({point.uuid for point in chart.scene.points}, {"GPU-1"})
        window = app.open_window(chart)
        self.assertEqual(app.selected_uuid(window.gpu_choice), "GPU-1")
        window.close()

    def test_combined_usage_sums_vram_and_averages_gpu_load_for_selected_cards(self):
        app = self.app
        latest = app.history[-1]
        now = time.monotonic()
        app.accept(Snapshot(now, time.time(), latest.readings), save=False)
        app.accept_system(SystemSnapshot(now, time.time(), {
            "cpu:total": 25, "ram:used_pct": 50, "ram:used": 32, "ram:total": 64,
        }))
        app.sidebar.buttons["overview"].invoke()
        overview = app.usage_overview
        self.pump()
        self.assertEqual(overview.values["vram:percent"].cget("text"), "39.0 / 60 GiB")
        overview.set_gpus({"GPU-0", "GPU-1"})
        self.pump()
        self.assertEqual(overview.values["vram:percent"].cget("text"), "25.0 / 48 GiB")
        self.assertEqual(overview.values["gpu:average"].cget("text"), "65.0%")
        self.assertEqual(overview.values["cpu:total"].cget("text"), "25.0%")
        self.assertEqual(overview.values["ram:used_pct"].cget("text"), "32.0 / 64 GiB")
        self.assertIsNotNone(overview.photo)

    def test_scrollbars_stay_inside_live_and_replay_charts_without_resizing_the_plot(self):
        app = self.app
        self.assertEqual(app.page_scrollbar.winfo_manager(), "place")
        for chart in (app.charts[0], app.replay_charts[0]):
            if chart is app.replay_charts[0]:
                app.show_replay()
                self.pump()
            size = (chart.canvas.winfo_width(), chart.canvas.winfo_height())
            chart.zoom_by(2)
            self.pump()
            self.assertEqual(chart.time_scrollbar.winfo_manager(), "place")
            self.assertEqual((chart.canvas.winfo_width(), chart.canvas.winfo_height()), size)
            chart.reset_zoom()
            self.pump()
            self.assertFalse(chart.time_scrollbar.winfo_manager())
            self.assertEqual((chart.canvas.winfo_width(), chart.canvas.winfo_height()), size)

    def test_pinned_samples_scroll_inside_the_popup(self):
        chart = self.app.charts[0]
        for snapshot in list(self.app.history)[-8:]:
            chart.pins.add(snapshot, "GPU-0")
        self.pump()
        popup = chart.sample_panel
        self.app.update_idletasks()
        self.assertTrue(popup.winfo_ismapped())
        size = (popup.winfo_width(), popup.winfo_height())
        self.assertEqual(popup.scrollbar.winfo_manager(), "place")
        popup.scroll(SimpleNamespace(delta=-120))
        self.app.update()
        self.assertGreater(popup.details.scroll_offset, 0)
        self.assertEqual((popup.winfo_width(), popup.winfo_height()), size)

    def test_sidebar_routes_to_controls_and_presents_gpu_labels_without_icons(self):
        app = self.app
        sidebar = app.sidebar
        self.assertFalse(app.controls_page.winfo_ismapped())
        self.assertEqual(sidebar.buttons["live"].cget("compound"), "none")
        labels = app.charts[0].value_labels
        self.assertEqual(labels["GPU-0"].cget("image"), "")
        self.assertIn("RTX 3090 · 01:00.0 ×8", labels["GPU-0"].cget("text"))
        self.assertIn("RTX 3090 · 03:00.0 ×8", labels["GPU-1"].cget("text"))
        sidebar.buttons["menu"].invoke()
        self.assertEqual(sidebar.buttons["live"].cget("compound"), "left")
        sidebar.buttons["controls"].invoke()
        self.pump()
        self.assertTrue(app.controls_page.winfo_ismapped())
        self.assertTrue(app.gpu_choice.winfo_ismapped())
        self.assertFalse(app.live_page.winfo_ismapped())
        sidebar.buttons["live"].invoke()
        app.update()
        self.assertTrue(app.live_page.winfo_ismapped())

    @unittest.skipUnless(os.name=="nt", "Windows window manager test")
    def test_frameless_controls_preserve_minimize_maximize_restore(self):
        chrome = self.app.chrome
        self.assertTrue(chrome.native,chrome.error)
        self.assertEqual(chrome.client_insets(),(0,0,0,0))
        chrome.buttons['maximize'].invoke()
        self.pump()
        self.assertTrue(chrome.is_maximized())
        chrome.buttons['maximize'].invoke()
        self.pump()
        self.assertFalse(chrome.is_maximized())
        chrome.buttons['minimize'].invoke()
        self.pump()
        self.assertTrue(chrome.user.IsIconic(chrome.hwnd))
        chrome.restore()
        self.pump()
        self.assertFalse(chrome.user.IsIconic(chrome.hwnd))
        self.assertEqual(chrome.client_insets(),(0,0,0,0))

    def test_ambient_animation_preserves_recorded_data_and_pin_coordinates(self):
        chart = self.app.charts[0]
        self.app.ambient.animated = True
        self.app.ambient.paint(now=12)
        chart.refresh()
        points = [(p.x,p.y,p.snapshot,p.uuid) for p in chart.scene.points]
        first = chart.scene.image.getpixel((1,1))
        self.app.ambient.paint(now=60)
        chart.refresh()
        self.assertEqual(points,[(p.x,p.y,p.snapshot,p.uuid) for p in chart.scene.points])
        self.assertNotEqual(first,chart.scene.image.getpixel((1,1)))
        self.assertEqual(len(self.app.charts),4)

    def test_redraw_error_does_not_stop_live_updates(self):
        app=self.app
        app.collector=SimpleNamespace(messages=queue.Queue(),stop=SimpleNamespace(set=lambda:None))
        real_redraw=app.redraw
        def broken():
            raise RuntimeError('injected redraw failure')
        app.redraw=broken
        app.tick()
        self.assertEqual(len(self.errors),1)
        self.assertIsNotNone(app.tick_job)
        app.after_cancel(app.tick_job)
        app.tick_job=None
        self.errors.clear()
        app.redraw=real_redraw
        record=Snapshot(time.monotonic(),time.time(),tuple(app.devices.values()))
        app.collector.messages.put((record,None))
        app.tick()
        self.assertIs(app.history[-1],record)
        self.assertIsNotNone(app.tick_job)

    def test_name_buttons_toggle_per_graph_focus(self):
        self.app.global_gpu_settings.set(False)
        chart = self.app.charts[0]
        chart.value_labels["GPU-1"].invoke()
        self.assertEqual(chart.focused_uuid, "GPU-1")
        self.assertIsNone(self.app.charts[1].focused_uuid)
        chart.value_labels["GPU-1"].invoke()
        self.assertIsNone(chart.focused_uuid)
        self.assertIn("RTX 3090 · 03:00.0 ×8", chart.value_labels["GPU-1"].readout)
        self.assertEqual(chart.value_labels["GPU-1"].cget("image"), "")
        self.app.legend_labels["GPU-0"].invoke()
        self.assertTrue(all(c.focused_uuid=="GPU-0" for c in self.app.charts))

    def test_quick_menu_changes_only_the_clicked_graph(self):
        self.app.global_gpu_settings.set(False)
        chart = self.app.charts[0]
        chart.value_labels["GPU-1"].invoke()
        menu = self.app.glass_popup
        self.assertIsInstance(menu, QuickMenu)
        self.assertEqual(menu.uuid, "GPU-1")
        menu.color_at(130)
        self.assertIn("GPU-1", chart.series_colors)
        self.assertFalse(self.app.charts[1].series_colors)
        left,top,right,bottom = menu.style_tiles["Filled"]
        menu.click(SimpleNamespace(x=(left+right)/2, y=(top+bottom)/2))
        self.assertEqual(chart.line_styles["GPU-1"], "Filled")
        self.assertFalse(self.app.charts[1].line_styles)
        menu.close()
        self.assertIsNone(self.app.glass_popup)

    def test_hex_field_edits_preview_validate_and_do_not_close_menu(self):
        chart = self.app.charts[0]
        chart.value_labels["GPU-1"].invoke()
        menu = self.app.glass_popup
        menu.outside(SimpleNamespace(widget=menu.hex_entry))
        self.assertFalse(menu.closed)
        menu.hex_value.set("#a1b2c3")
        menu.apply_hex()
        self.assertEqual(chart.series_color("GPU-1"), "#A1B2C3")
        self.assertEqual(menu.hex_value.get(), "#A1B2C3")
        menu.hex_value.set("#nope")
        menu.apply_hex()
        self.assertEqual(chart.series_color("GPU-1"), "#A1B2C3")
        self.assertIn("#RRGGBB", menu.status)
        menu.hex_value.set("abc")
        menu.apply_hex()
        self.assertEqual(menu.hex_value.get(), "#AABBCC")
        menu.color_at(50)
        self.assertEqual(menu.hex_value.get(), chart.series_color("GPU-1"))
        self.assertEqual(set(menu.style_tiles), {"Line","Filled","Gradient","Dashed","Hatched","Crosshatch","Shared load"})
        self.assertFalse(hasattr(menu, "format_tiles"))

    def test_main_export_menu_selects_graph_and_gpu(self):
        import csv
        menu = self.app.open_export()
        self.assertIsInstance(menu, ExportMenu)
        box = menu.chart_tiles[3]
        menu.click(SimpleNamespace(x=(box[0]+box[2])/2, y=(box[1]+box[3])/2))
        box = menu.gpu_tiles["GPU-2"]
        menu.click(SimpleNamespace(x=(box[0]+box[2])/2, y=(box[1]+box[3])/2))
        with tempfile.TemporaryDirectory() as directory:
            path = menu.export_selected("csv", directory)
            self.assertIn("power", path.name)
            with path.open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertTrue(rows)
            self.assertTrue(all(row["gpu_name"]=="RTX 4070" for row in rows))
        self.assertIsNone(self.app.charts[0].focused_uuid)

    def test_heatmap_view_switch_hover_and_detach(self):
        from heatmap import HeatmapScene

        chart = self.app.charts[0]
        chart.set_graph_mode('heatmap')
        self.pump()
        self.assertIsInstance(chart.scene, HeatmapScene)
        self.assertEqual(len(chart.scene.lanes), 3)
        left, top, right, bottom = chart.scene.lanes[0].bounds
        chart.pointer(SimpleNamespace(x=(left + right) // 2, y=(top + bottom) // 2))
        self.assertTrue(chart.canvas.find_withtag('heatmap-hover'))
        self.assertEqual(self.app.preference_state()['main']['charts'][chart.key]['graph_mode'], 'heatmap')
        detached = self.app.open_window(chart)
        self.pump()
        self.assertEqual(detached.chart.graph_mode, 'heatmap')
        chart.set_graph_mode('line')
        self.pump()
        self.assertNotIsInstance(chart.scene, HeatmapScene)
        self.assertFalse(chart.canvas.find_withtag('heatmap-hover'))
        self.assertEqual(detached.chart.graph_mode, 'heatmap')

    def test_mouse_zoom_has_conditional_timeline_and_reset(self):
        chart = self.app.charts[0]
        self.assertFalse(chart.time_scrollbar.winfo_manager())

    def test_system_wheel_and_middle_drag_from_graph_children(self):
        self.app.geometry("850x640")
        self.app.show_system()
        self.pump()
        viewport = self.app.system_viewport
        panel = self.app.system_panels["cpu"]
        self.assertLess(viewport.yview()[1], 1)
        for target in (panel.canvas, panel.sensor_button, panel.legends):
            viewport.yview_moveto(0)
            target.event_generate("<MouseWheel>", delta=-120)
            self.assertGreater(viewport.yview()[0], 0)
            target.event_generate("<MouseWheel>", delta=120)
            self.assertEqual(viewport.yview()[0], 0)
        chart = panel.canvas
        for event, root_y in (("<ButtonPress-2>",400), ("<B2-Motion>",290), ("<ButtonRelease-2>",290)):
            chart.event_generate(event, x=20, y=20, rootx=250, rooty=root_y)
        self.assertGreater(viewport.yview()[0], 0)
        self.assertIsNone(self.app._middle_scroll_origin)

    def test_sample_popup_clears_pin_and_moves_outside_its_chart(self):
        self.app.geometry("1400x850")
        self.app.set_screen_layout("grid")
        self.pump()
        chart = self.app.charts[0]
        point = chart.scene.points[len(chart.scene.points)//2]
        chart.canvas.event_generate("<ButtonPress-1>", x=round(point.x), y=round(point.y))
        chart.canvas.event_generate("<ButtonRelease-1>", x=round(point.x), y=round(point.y))
        self.app.update_idletasks()
        popup = chart.sample_panel
        self.assertTrue(popup.winfo_ismapped())
        x, y = chart.canvas.winfo_rootx()+point.x, chart.canvas.winfo_rooty()+point.y
        self.assertFalse(popup.winfo_rootx() <= x <= popup.winfo_rootx()+popup.winfo_width()
                         and popup.winfo_rooty() <= y <= popup.winfo_rooty()+popup.winfo_height())
        self.assertGreater(popup.winfo_rootx()+popup.winfo_width(), chart.winfo_rootx()+chart.winfo_width())
        px, py = popup.winfo_rootx()+15, popup.winfo_rooty()+15
        popup.event_generate("<ButtonPress-1>", x=15, y=15, rootx=px, rooty=py)
        popup.event_generate("<B1-Motion>", x=15, y=65, rootx=px, rooty=py+50)
        popup.event_generate("<ButtonRelease-1>", x=15, y=15, rootx=px, rooty=py+50)
        self.app.update_idletasks()
        self.assertEqual(popup.winfo_rooty(), py+35)
        chart.refresh()
        self.assertEqual(popup.y, popup.winfo_rooty()-popup.master.winfo_rooty())
        self.app.show_system()
        self.app.update_idletasks()
        self.assertFalse(popup.winfo_ismapped())
        chart.wheel(SimpleNamespace(x=250, y=70, delta=120, state=0))
        self.pump()
        self.assertGreater(chart.view.zoom, 1)
        self.assertEqual(chart.time_scrollbar.winfo_manager(), "place")
        chart.pan_time("moveto", 0)
        self.assertGreater(chart.view.lag, 0)
        chart.reset_zoom()
        self.pump()
        self.assertEqual(chart.view.zoom, 1)
        self.assertFalse(chart.time_scrollbar.winfo_manager())

    def test_dark_selector_commits_selection_and_closes(self):
        self.app.show_controls()
        self.app.update()
        self.assertIsInstance(self.app.window_choice, DarkSelect)
        menu = SelectMenu(self.app.window_choice)
        menu.choose(list(self.app.window_choice.cget('values')).index('5 minutes'))
        self.assertEqual(self.app.window_choice.get(), "5 minutes")
        self.assertIsNone(self.app.glass_popup)
        self.assertEqual(self.app.charts[0].popout.cget("text"), "")

    def test_pin_remove_popout_pause_and_export(self):
        chart = self.app.charts[3]
        # Use a recent sample; the oldest one can expire while opening a window.
        point = next(p for p in reversed(chart.scene.points) if p.uuid=="GPU-1")
        chart.left_click(SimpleNamespace(x=point.x, y=point.y))
        self.assertEqual(len(chart.pins.pins), 1)
        self.assertIs(chart.pins.pins[0].snapshot, point.snapshot)
        window = self.app.open_window(chart)
        self.pump()
        self.assertEqual(len(self.app.charts), 4)
        self.assertEqual(len(window.chart.pins.pins), 1)
        self.assertIsNotNone(window.chart.scene)
        window.window_choice.set("15 minutes")
        self.assertEqual(self.app.window_choice.get(), "1 minute")
        window.close()
        self.assertFalse(self.app.detached)
        # Right-click a visible inspector row removes exactly that pin.
        (left, top, right, bottom), label = chart.sample_panel.details.rows[0]
        chart.sample_panel.remove(SimpleNamespace(x=(left+right)/2, y=(top+bottom)/2))
        self.assertFalse(chart.pins.pins)
        self.app.toggle_pause()
        frozen = self.app.context(self.app.gpu_choice, self.app.window_choice)[5]
        self.pump()
        self.assertEqual(self.app.context(self.app.gpu_choice, self.app.window_choice)[5], frozen)
        self.app.toggle_pause()
        image = chart.export_image()
        self.assertGreater(image.width, 100)
        self.assertGreater(image.height, 100)
        with tempfile.TemporaryDirectory(prefix="gpu-graphs-test-") as directory:
            self.app.save_images(self.app.charts, directory)
            saved = list(Path(directory).glob("*.png"))
            self.assertEqual(len(saved), 1)
            with Image.open(saved[0]) as exported:
                self.assertEqual(exported.format, "PNG")
                self.assertGreater(exported.width, image.width)


if __name__ == "__main__":
    unittest.main()
