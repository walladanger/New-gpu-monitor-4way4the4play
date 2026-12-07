"""Use the actual Windows child under an edge, rather than a pure hit-test helper."""
import ctypes
from ctypes import wintypes
import os
import time
import unittest
from unittest.mock import patch

from dashboard import Dashboard


@unittest.skipUnless(os.name=="nt", "Windows edge target regression")
class ResizeRegressionTests(unittest.TestCase):
    def test_detached_drag_previews_then_renders_only_its_final_size(self):
        app = Dashboard(collect=False, async_render=True)
        try:
            window = app.open_window(app.charts[0])
            window.geometry('960x620+120+120')
            chart = window.chart
            canvas = chart.canvas

            def wait_for_frame():
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    app.update()
                    size = canvas.winfo_width(), canvas.winfo_height()
                    if chart.scene and chart.scene.image.size == size and canvas._resize_preview is None:
                        return
                    time.sleep(.01)
                self.fail("Detached graph did not present a full frame at its final size")

            wait_for_frame()
            original = chart.scene
            grip = window.chrome.grips['se']
            x, y = grip.winfo_rootx()+6, grip.winfo_rooty()+6
            with patch.object(app, 'schedule_redraw', wraps=app.schedule_redraw) as dashboard_redraw:
                grip.event_generate('<ButtonPress-1>', x=6, y=6, rootx=x, rooty=y)
                grip.event_generate('<B1-Motion>', x=6, y=6, rootx=x+120, rooty=y+80)
                app.update()
                window.redraw_chart()
                self.assertIs(chart.scene, original)
                self.assertIsNotNone(canvas._resize_preview)

                grip.event_generate('<ButtonRelease-1>', x=6, y=6, rootx=x+160, rooty=y+100)
                wait_for_frame()
                self.assertEqual((window.winfo_width(), window.winfo_height()), (1120, 720))
                self.assertIsNot(chart.scene, original)
                dashboard_redraw.assert_not_called()
        finally:
            app.close()

    def test_graph_frame_matches_canvas_after_repeated_resizes(self):
        app = Dashboard(collect=False, async_render=True)
        try:
            for geometry in ('900x700+120+120', '1180x960+120+120', '750x620+120+120'):
                app.geometry(geometry)
                app.update()
                app.layout_graphs()
                app.redraw()
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    app.update()
                    if (all(getattr(chart.canvas, 'backdrop_image', None) is not None and
                            chart.canvas.backdrop_image.size ==
                            (chart.canvas.winfo_width(), chart.canvas.winfo_height())
                            for chart in app.charts)
                            and app.redraw_job is None and
                            (app.render_pipeline is None or not app.render_pipeline.busy())):
                        break
                    time.sleep(.01)
                for chart in app.charts:
                    self.assertEqual(chart.canvas.backdrop_image.size,
                                     (chart.canvas.winfo_width(), chart.canvas.winfo_height()))
                    self.assertIsNone(chart.canvas._resize_preview)
        finally:
            app.close()

    def test_all_visible_edges_have_a_real_resize_target(self):
        app = Dashboard(collect=False)
        try:
            # Keep every growing edge on screen throughout the pointer checks.
            app.geometry('900x650+120+120')
            app.lift()
            app.attributes("-topmost",True)
            deadline = time.monotonic()+.25
            while time.monotonic()<deadline:
                app.update()
                time.sleep(.01)
            app.redraw()
            app.update_idletasks()
            user = ctypes.WinDLL("user32")
            user.WindowFromPoint.argtypes = [wintypes.POINT]
            user.WindowFromPoint.restype = wintypes.HWND
            user.SendMessageW.argtypes = [wintypes.HWND,wintypes.UINT,ctypes.c_size_t,ctypes.c_ssize_t]
            user.SendMessageW.restype = ctypes.c_ssize_t
            failures = []
            def widgets(parent):
                yield parent
                for child in parent.winfo_children():
                    yield from widgets(child)
            for name,edge,expected in (("left","w",10),("right","e",11),("top","n",12),("bottom","s",15),
                                       ("top-left","nw",13),("top-right","ne",14),("bottom-left","sw",16),("bottom-right","se",17)):
                x,y,w,h=app.winfo_rootx(),app.winfo_rooty(),app.winfo_width(),app.winfo_height()
                px,py={"w":(x+2,y+h//2),"e":(x+w-3,y+h//2),"n":(x+w//2,y+2),"s":(x+w//2,y+h-3),
                       "nw":(x+2,y+2),"ne":(x+w-3,y+2),"sw":(x+2,y+h-3),"se":(x+w-3,y+h-3)}[edge]
                hwnd = user.WindowFromPoint(wintypes.POINT(px,py))
                packed = (px&0xffff)|((py&0xffff)<<16)
                actual = user.SendMessageW(hwnd,0x84,0,packed)
                target=next((widget for widget in widgets(app) if widget.winfo_id()==hwnd),None)
                if target is not None and getattr(target,'_resize_edge',None)==edge:
                    dx=-40 if 'w' in edge else 40 if 'e' in edge else 0
                    dy=-30 if 'n' in edge else 30 if 's' in edge else 0
                    target.event_generate('<ButtonPress-1>',x=2,y=2,rootx=px,rooty=py)
                    target.event_generate('<B1-Motion>',x=2+dx//2,y=2+dy//2,rootx=px+dx//2,rooty=py+dy//2)
                    app.update()
                    self.assertIs(app.grab_current(),target,'resizing must retain the pointer across layout updates')
                    target.event_generate('<B1-Motion>',x=2+dx,y=2+dy,rootx=px+dx,rooty=py+dy)
                    target.event_generate('<ButtonRelease-1>',x=2+dx,y=2+dy,rootx=px+dx,rooty=py+dy)
                    app.update()
                    if dx:
                        self.assertEqual(app.winfo_width(),w+40,name)
                    if dy:
                        self.assertEqual(app.winfo_height(),h+30,name)
                    # Native input may deliver a quick press/release without
                    # any intermediate motion. Its final position still counts.
                    before_w,before_h=app.winfo_width(),app.winfo_height()
                    target.event_generate('<ButtonPress-1>',x=2,y=2,rootx=px,rooty=py)
                    target.event_generate('<ButtonRelease-1>',x=2+dx,y=2+dy,rootx=px+dx,rooty=py+dy)
                    app.update()
                    self.assertEqual(app.winfo_width(),before_w+abs(dx),name+' quick release')
                    self.assertEqual(app.winfo_height(),before_h+abs(dy),name+' quick release')
                elif actual != expected:
                    failures.append(f"{name}: actual pointer target is not a resize grip and hit={actual}")
            self.assertFalse(failures,"; ".join(failures))
        finally:
            app.close()


if __name__ == "__main__":
    unittest.main()
