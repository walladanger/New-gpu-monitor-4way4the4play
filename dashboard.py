"""Responsive graphs, detachable windows and pinned driver samples."""
from __future__ import annotations

from collections import deque
from datetime import datetime
import os
from pathlib import Path
import queue
import logging
import sys
import sqlite3
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageFilter

from gpu_data import Collector, METRICS, PinStore, Snapshot, panel_columns, gpu_labels, gpu_location
from graph_scene import BG, PANEL, TEXT, MUTED, GRID, COLORS, font, render_graph, dim_color
from heatmap import HeatmapScene, render_heatmap
from chart_view import TimeView
from controls import DarkSelect, QuickMenu, ExportMenu, SlimScrollbar, FloatingPanel, backdrop, beside_point
from exporting import visible_records, export_csv, export_pdf
from ambient_theme import AmbientTheme
from window_chrome import WindowChrome
from sidebar import Sidebar
from app_paths import user_path, data_directory
from history_store import HistoryStore
from preferences import Preferences
from version import VERSION
from render_pipeline import RenderPipeline
from replay import ReplayTrack
from system_data import SystemCollector, SystemSnapshot
from system_view import SystemPanel
from system_graph import series_label
from usage_overview import UsageOverview
from resource_overview import ResourceOverview, OccupancyHeatmapPanel
from apps_tab import AppsTab
from ui_resources import PhotoImage,BooleanVar,drain_resources,preview_canvas_resize
from chart_view import normalize_color, GPU_STYLES

WINDOWS = {"30 seconds":30,"1 minute":60,"2 minutes":120,"5 minutes":300,"10 minutes":600,
           "15 minutes":900,"30 minutes":1800,"45 minutes":2700,"1 hour":3600}

CHART_HEIGHT = {1: 380, 2: 340}
SCREEN_LAYOUTS = {"vertical": "Vertical stack", "grid": "Four-panel grid"}
LIVE_CHART_MIN_WIDTH = 300
LIVE_CHART_MIN_HEIGHT = 220
LIVE_CHART_GAP = 6


def button(parent, text, command):
    return tk.Button(parent, text=text, command=command, bg=PANEL, fg=TEXT,
                     activebackground=GRID, activeforeground=TEXT, relief="flat",
                     borderwidth=0, highlightthickness=1, highlightbackground=PANEL,
                     highlightcolor=COLORS[0], padx=12, pady=5,
                     font=("Segoe UI", 9), cursor="hand2")


def popout_button(parent, command):
    icon = Image.new("RGBA", (22, 22), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)
    draw.line((9, 5, 4, 5, 4, 18, 17, 18, 17, 13), fill=MUTED, width=2)
    draw.line((10, 12, 19, 3, 12, 3), fill=TEXT, width=2)
    draw.line((19, 3, 19, 10), fill=TEXT, width=2)
    # Scale the glyph to 75%, retaining the original canvas and comfortable hit area.
    icon = icon.transform(icon.size, Image.Transform.AFFINE,
                          (4/3, 0, -icon.width/6, 0, 4/3, -icon.height/6),
                          resample=Image.Resampling.BICUBIC)
    control = button(parent, "", command)
    control.icon = PhotoImage(icon, master=parent)
    control.configure(image=control.icon, padx=5, pady=2)
    return control


def clock_button(parent, command):
    icon = Image.new('RGBA',(88,88))
    draw = ImageDraw.Draw(icon)
    draw.ellipse((9,9,79,79),fill='#c9cdd4',outline='#080c12',width=4)
    draw.line((44,24,44,44,59,51),fill='#080c12',width=4)
    for box in ((43,15,45,20),(68,43,73,45),(43,68,45,73),(15,43,20,45)):
        draw.rectangle(box,fill='#080c12')
    control=button(parent,'Switch relative / exact local time',command)
    control.icon=PhotoImage(icon.resize((22,22),Image.Resampling.LANCZOS),master=parent)
    control.configure(image=control.icon,padx=3,pady=2)
    return control


class SamplePanel(FloatingPanel):
    def __init__(self, chart):
        parent = chart.master
        while not isinstance(parent, (tk.Canvas, tk.Tk, tk.Toplevel)):
            parent = parent.master
        super().__init__(parent, bg=PANEL, highlightthickness=0)
        self.chart = chart
        self.item = self.create_image(0, 0, anchor="nw")
        self.scrollbar = SlimScrollbar(self, "vertical", self.pan_samples, inset=True)
        self.scrollbar.configure(bg="#101620")
        self.scrollbar.bind("<MouseWheel>", self.scroll)
        self.manually_placed = False
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.move_panel)
        self.bind("<ButtonRelease-1>", self.finish_move)
        self.bind("<Motion>", lambda e: self.configure(cursor="fleur" if e.y < self.header else "hand2"))
        self.bind("<Button-3>", self.remove)
        self.bind("<MouseWheel>", self.scroll)
        chart.canvas.bind("<Unmap>", lambda _: self.place_forget(), add="+")

    def display(self, scene):
        self.details = scene.panel
        self.header = 17 + 2*max(17, round(18*self.chart.text_scale))
        canvas = self.chart.canvas
        ox = canvas.winfo_rootx()-self.master.winfo_rootx()
        oy = canvas.winfo_rooty()-self.master.winfo_rooty()
        bounds = self.master.winfo_width(), self.master.winfo_height()
        width, height = self.details.image.size
        px, py, _ = next((p for p in scene.markers if p[2] == self.chart.active_pin), scene.markers[-2])
        if not canvas.winfo_viewable() or oy >= bounds[1] or oy+canvas.winfo_height() <= 0:
            self.place_forget()
            return
        if self.manually_placed:
            self.x = max(0, min(self.x, bounds[0]-width))
            self.y = max(0, min(self.y, bounds[1]-height))
        else:
            self.x, self.y = beside_point(bounds,(width,height),(px+ox,py+oy),(ox,ox+canvas.winfo_width()))
        self.place(x=self.x, y=self.y, width=width, height=height)
        self.tk.call("raise", self._w)
        total = self.details.scroll_max + self.details.scroll_view_height
        offset = self.details.scroll_offset
        self.scrollbar.set(offset/total, (offset+self.details.scroll_view_height)/total)
        if self.details.scroll_max:
            self.scrollbar.place_configure(y=self.header, relheight=0, height=self.details.scroll_view_height)
        self.paint_details()

    def paint_details(self):
        width, height = self.details.image.size
        underlay = backdrop(self.master, self.x, self.y, width, height)
        glass = underlay.filter(ImageFilter.GaussianBlur(10)).convert("RGBA")
        self.photo = PhotoImage(Image.alpha_composite(glass, self.details.image), master=self)
        self.itemconfigure(self.item, image=self.photo)

    def finish_move(self, event):
        result = super().finish_move(event)
        if result:
            self.paint_details()
        return result

    def press(self, event):
        if event.y < self.header:
            return self.start_move(event)
        label = self.details.pin_at(event.x, event.y)
        if label:
            self.chart.active_pin = label
            self.chart.refresh()
        return "break"

    def remove(self, event):
        self.chart.remove_pin(self.details.pin_at(event.x, event.y))
        return "break"

    def scroll(self, event):
        offset = min(self.chart.row_offset, self.details.scroll_max)
        self.chart.row_offset = max(0, min(self.details.scroll_max, offset + (-42 if event.delta > 0 else 42)))
        self.chart.refresh()
        return "break"

    def pan_samples(self, _action, fraction):
        total = self.details.scroll_max + self.details.scroll_view_height
        self.chart.row_offset = min(self.details.scroll_max, round(fraction*total))
        self.chart.refresh()


class Chart(tk.Frame):
    def __init__(self, parent, controller, key, title, unit, detachable=True, pins=None, sidebar=None):
        super().__init__(parent, bg=BG)
        self._ambient_exempt = True
        self.card = tk.Canvas(self, bg=BG, borderwidth=0, highlightthickness=0, takefocus=False)
        self.card.place(relwidth=1, relheight=1)
        self.card_outline = self.card.create_polygon(0, 0, 0, 0, fill=PANEL, outline=GRID,
                                                     smooth=True, splinesteps=12)
        self.card.bind("<Configure>", self.draw_card)
        self.controller, self.key, self.title, self.unit = controller, key, title, unit
        self.sidebar_options = sidebar
        self.pins = pins if pins is not None else PinStore()
        self.value_labels = {}
        self.scene, self.photo = None, None
        self.sample_panel = None
        self.row_offset, self.active_pin = 0, None
        self.last_context = None
        self.focus_set = set()
        self.series_colors, self.line_styles, self.names = {}, {}, {}
        self.view = TimeView()
        self.rendered_bounds = None
        self.scene_context = None
        self.series_opacity = {}
        self.time_mode = "relative"
        self.graph_mode = "line"
        self.hover_position = None
        self.custom_size = None
        self.text_scale = max(1, min(2, float(self.tk.call("tk", "scaling")) / (96/72)))
        heading = tk.Frame(self, bg=PANEL)
        heading.pack(fill="x", padx=14, pady=(7, 2))
        heading.columnconfigure(1, weight=1)
        self.heading = heading
        self.caption = tk.Label(heading, text=title, bg=PANEL, fg=TEXT, font=("Segoe UI", 11, "bold"))
        self.caption.grid(row=0, column=0, sticky="w")
        actions = self.actions = tk.Frame(heading, bg=PANEL)
        actions.grid(row=0, column=2, sticky="e")
        if detachable:
            self.popout = popout_button(actions, lambda: controller.open_window(self))
            self.popout.pack(side="right", padx=(6, 0))
        button(actions, "+", lambda: self.zoom_by(1.25)).pack(side="right", padx=1)
        button(actions, "−", lambda: self.zoom_by(1/1.25)).pack(side="right", padx=1)
        self.zoom_reset = button(actions, "1x", self.reset_zoom)
        self.zoom_reset.configure(padx=6)
        self.zoom_reset.pack(side="right", padx=(6, 0))
        options = actions
        if sidebar is not None:
            options = tk.Frame(sidebar, bg=PANEL)
            options.pack(fill="x")
        self.clock_button = clock_button(options, self.toggle_time_mode)
        self.clock_button.pack(side="right", padx=3)
        self.mode_button = button(options, "Line \u25be", self.open_graph_mode)
        self.mode_button.pack(side="right", padx=(4, 0))
        tk.Label(options, text=unit, bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="right")
        for control in actions.winfo_children():
            if isinstance(control, tk.Button):
                control.configure(padx=3, pady=1)
        self.values = tk.Frame(sidebar if sidebar is not None else heading, bg=PANEL)
        if sidebar is not None:
            self.values.pack(fill="x")
        else:
            self.values.grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.time_scrollbar = SlimScrollbar(self, "horizontal", self.pan_time, inset=True)
        self.canvas = tk.Canvas(self, bg=PANEL, highlightthickness=0, height=220)
        self.canvas._ambient_own_surface = True
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(1, 8))
        self.image_item = self.canvas.create_image(0, 0, anchor="nw")
        self.canvas.bind("<Configure>", self.canvas_resized)
        self.canvas.bind("<Button-1>", self.left_click)
        self.canvas.bind("<Button-3>", self.right_click)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Motion>", self.pointer)
        self.canvas.bind("<Leave>", self.clear_hover)
        if detachable:
            self.resize_grip = tk.Canvas(self, bg=PANEL, cursor="size_nw_se", width=17,
                                         height=17, highlightthickness=0, borderwidth=0)
            self.resize_grip.create_line(3, 13, 13, 3, fill=MUTED, tags="grip")
            self.resize_grip.create_line(8, 13, 13, 8, fill=MUTED, tags="grip")
            self.resize_grip.place(relx=1, rely=1, anchor="se", x=-5, y=-5)
            self.resize_grip.bind("<ButtonPress-1>", self.begin_resize)
            self.resize_grip.bind("<B1-Motion>", self.resize_motion)
            self.resize_grip.bind("<ButtonRelease-1>", self.end_resize)
            self.resize_grip.bind("<Enter>", lambda _: self.resize_grip.itemconfigure("grip", fill=COLORS[0]))
            self.resize_grip.bind("<Leave>", lambda _: self.resize_grip.itemconfigure("grip", fill=MUTED))
        self._resize_origin = None

    def draw_card(self, event):
        right, bottom = event.width-1, event.height-1
        radius = min(14, right//2, bottom//2)
        self.card.coords(self.card_outline, radius,1, right-radius,1, right,1, right,radius,
                         right,bottom-radius, right,bottom, right-radius,bottom, radius,bottom,
                         1,bottom, 1,bottom-radius, 1,radius, 1,1)

    def begin_resize(self, event):
        self._resize_origin = (event.x_root, event.y_root, self.winfo_width(), self.winfo_height())
        self.resize_grip.itemconfigure("grip", fill=COLORS[0])
        return "break"

    def resize_motion(self, event):
        if not self._resize_origin:
            return "break"
        x, y, width, height = self._resize_origin
        self.controller.resize_chart(self, width + event.x_root - x, height + event.y_root - y)
        return "break"

    def end_resize(self, event=None):
        if event is not None:
            self.resize_motion(event)
        self._resize_origin = None
        self.resize_grip.itemconfigure("grip", fill=MUTED)
        self.controller.schedule_layout()
        return "break"

    def canvas_resized(self, event):
        preview_canvas_resize(self.canvas, self.image_item, event.width, event.height)
        window = self.winfo_toplevel()
        if self._resize_origin is None and not window.chrome.is_resizing:
            window.schedule_redraw()

    def open_graph_mode(self):
        menu = tk.Menu(self, tearoff=False, bg=PANEL, fg=TEXT, activebackground=GRID)
        for mode, label in (("line", "Line chart"), ("heatmap", "Time-at-load heatmap")):
            menu.add_command(label=("✓ " if mode == self.graph_mode else "") + label,
                             command=lambda value=mode: self.set_graph_mode(value))
        try:
            menu.tk_popup(self.mode_button.winfo_rootx(),
                          self.mode_button.winfo_rooty() + self.mode_button.winfo_height())
        finally:
            menu.grab_release()

    def set_graph_mode(self, mode, *, redraw=True):
        self.graph_mode = mode
        self.mode_button.configure(text="Heatmap ▾" if mode == "heatmap" else "Line ▾")
        self.clear_hover()
        if self.sample_panel:
            self.sample_panel.place_forget()
        if redraw:
            self.scene = None
            self.refresh()

    def clear_hover(self, _event=None):
        self.hover_position = None
        self.canvas.delete("heatmap-hover")
        self.canvas.configure(cursor="")

    def show_heatmap_hover(self):
        self.canvas.delete("heatmap-hover")
        result = self.scene.cell_at(*self.hover_position) if self.hover_position else None
        self.canvas.configure(cursor="crosshair" if result else "")
        if result:
            bounds, label = result
            tag = "heatmap-hover"
            self.canvas.create_rectangle(*bounds, outline=TEXT, tags=tag)
            x, y = self.hover_position
            height = self.canvas.winfo_height()
            item = self.canvas.create_text(5, 5, text=label, fill=TEXT, anchor="nw",
                                           width=min(390, self.canvas.winfo_width() - 16),
                                           font=("Segoe UI", 10), tags=tag)
            l, t, r, b = self.canvas.bbox(item)
            ox, oy = beside_point((self.canvas.winfo_width()-6,height-6), (r-l,b-t), (x,y),
                                  (bounds[0]-14,bounds[2]+14), overlap=0, gap=10)
            ox, oy = max(3,ox), max(3,oy)
            self.canvas.move(item, ox - l, oy - t)
            l, t, r, b = self.canvas.bbox(item)
            backdrop = self.canvas.create_rectangle(l - 3, t - 3, r + 3, b + 3,
                                                    fill=BG, outline=GRID, tags=tag)
            self.canvas.tag_lower(backdrop, item)

    @property
    def focused_uuid(self):
        """Backward-compatible single-focus accessor."""
        return next(iter(self.focus_set)) if len(self.focus_set) == 1 else None

    @focused_uuid.setter
    def focused_uuid(self, value):
        self.focus_set = {value} if value else set()

    def toggle_time_mode(self):
        self.time_mode = "clock" if self.time_mode == "relative" else "relative"
        logging.getLogger("gpu_live_graphs").info("Time axis metric=%s mode=%s", self.key, self.time_mode)
        self.refresh()

    def pointer(self, event):
        if isinstance(self.scene, HeatmapScene):
            self.hover_position = (event.x, event.y)
            self.show_heatmap_hover()
            return
        if self.scene:
            cursor = "hand2" if self.scene.over_inspector(event.x, event.y) or self.scene.nearest(event.x, event.y) else ""
            if self.canvas.cget("cursor") != cursor:
                self.canvas.configure(cursor=cursor)

    def left_click(self, event):
        logging.getLogger("gpu_live_graphs").info("Graph click metric=%s x=%s y=%s",self.key,event.x,event.y)
        if not self.scene or isinstance(self.scene, HeatmapScene):
            return
        point = self.scene.nearest(event.x, event.y)
        if point:
            pin = self.pins.add(point.snapshot, point.uuid)
            self.active_pin = pin.label
            if self.sample_panel and not self.sample_panel.winfo_manager():
                self.sample_panel.manually_placed = False
            logging.getLogger("gpu_live_graphs").info("Pinned metric=%s gpu=%s timestamp=%.6f",self.key,point.uuid,point.snapshot.wall_time)
            self.canvas.create_oval(point.x-5,point.y-5,point.x+5,point.y+5,outline=TEXT,width=2,tags="pending-pin")
            self.row_offset = 10**9  # Reveal the newly pinned sample and its comparison.
            self.refresh()
        else:
            logging.getLogger('gpu_live_graphs').info('Graph click missed metric=%s',self.key)

    def right_click(self, event):
        if self.scene:
            self.remove_pin(self.scene.pin_at(event.x, event.y))

    def remove_pin(self, label):
        if label:
            self.pins.remove(label)
            if self.active_pin == label:
                self.active_pin = None
            self.refresh()

    def wheel(self, event):
        if getattr(event, "state", 0) & 1:
            return self.controller.scroll_graphs(event)
        if isinstance(self.scene, HeatmapScene) and self.scene.lanes:
            left, _, right, _ = self.scene.lanes[0].bounds
        else:
            left, right = getattr(self.scene, "plot_range", None) or (0, self.canvas.winfo_width())
        anchor = (event.x-left)/max(1, right-left)
        self.zoom_by(1.2**(event.delta/120), anchor)
        return "break"

    def zoom_by(self, factor, anchor=.5):
        if self.last_context:
            *_, seconds, now, available = self.last_context
            self.view.zoom_by(factor, seconds, now, anchor)
            self.refresh()

    def reset_zoom(self):
        self.view.reset()
        self.refresh()

    def pan_time(self, action, fraction):
        if self.last_context and action == "moveto":
            *_, seconds, now, available = self.last_context
            self.view.pan_to(float(fraction), seconds, now)
            self.refresh()

    def refresh(self):
        if self.last_context:
            self.render(*self.last_context)

    def focus_gpu(self, uuid):
        selected = set(self.focus_set)
        if uuid in selected:
            selected.remove(uuid)
        else:
            selected.add(uuid)
        targets = self.controller.all_charts() if self.controller.global_gpu_settings.get() else [self]
        for chart in targets:
            chart.focus_set = set(selected)
        self.controller.update_legend_focus()
        logging.getLogger('gpu_live_graphs').info(
            'GPU highlight metric=%s highlighted=%s global=%s',
            self.key, sorted(selected), self.controller.global_gpu_settings.get())
        self.controller.schedule_redraw()
        self.refresh()
        QuickMenu(self, uuid, self.value_labels[uuid])

    def series_color(self, uuid):
        return self.series_colors.get(uuid, self.controller.colors.get(uuid, COLORS[0]))

    def render(self, history, devices, colors, selected, seconds, now, available):
        self.last_context = (history, devices, colors, selected, seconds, now, available)
        window = self.winfo_toplevel()
        if self._resize_origin is not None or window.chrome.is_resizing:
            return
        self.pins.expire(now, seconds)
        left, right = self.view.bounds(seconds, now)
        self.time_scrollbar.set(*self.view.fractions(seconds))
        self.zoom_reset.configure(text="1×" if self.view.zoom==1 else f"{self.view.zoom:.1f}×")
        colors = {uuid: self.series_colors.get(uuid, color) for uuid, color in colors.items()}
        ids = [uid for uid in devices if selected is None or uid == selected]
        names = gpu_labels(devices)
        self.names = names
        focus = frozenset(uid for uid in self.focus_set if uid in ids)
        for uid,label in self.value_labels.items():
            if uid not in ids and label.winfo_manager():
                label.grid_forget()
        for uid in ids:
            if uid not in self.value_labels:
                self.value_labels[uid] = tk.Button(
                    self.values, bg=PANEL, activebackground=GRID, relief="flat", borderwidth=0,
                    highlightthickness=1, highlightbackground=PANEL, highlightcolor=COLORS[0],
                    padx=2, pady=0, cursor="hand2", anchor="w", takefocus=True,
                    command=lambda uuid=uid: self.focus_gpu(uuid), font=("Segoe UI", 9, "bold"))
            current = getattr(devices[uid], self.key) if uid in available else None
            value = "—" if current is None else f"{current:.1f}"
            label_color = dim_color(colors[uid]) if focus and uid not in focus else colors[uid]
            control = self.value_labels[uid]
            label = f"{gpu_location(devices[uid])}  {value}"
            control.readout = f"{label} {self.unit}"
            configuration = (label, label_color, uid in focus)
            if getattr(control, "_value_configuration", None) != configuration:
                control.configure(text=label, fg=label_color, activeforeground=colors[uid],
                                  font=("Segoe UI", 9, "bold underline" if uid in focus else "bold"))
                control._value_configuration = configuration
        # Keep text identifiers and graph actions visible on compact cards.
        cell = max((self.value_labels[uid].winfo_reqwidth()+6 for uid in ids), default=1)
        columns = 1
        if self.sidebar_options is None:
            width = self.heading.winfo_width()
            inline = cell*len(ids) <= width-self.actions.winfo_reqwidth()-self.caption.winfo_reqwidth()-14
            self.values.grid_configure(row=0 if inline else 1, column=1 if inline else 0,
                                       columnspan=1 if inline else 3, padx=(8, 0) if inline else 0)
            columns = max(1, width//cell)
        for index, uid in enumerate(ids):
            position=(index//columns,index%columns)
            if getattr(self.value_labels[uid],'_grid_position',None)!=position or not self.value_labels[uid].winfo_manager():
                self.value_labels[uid].grid(row=position[0],column=position[1],sticky='w',padx=(0,6))
                self.value_labels[uid]._grid_position=position
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width < 100 or height < 100:
            return
        background = window.ambient.surface(width, height, PANEL, self.canvas)
        args = (self.key, width, height, history, devices, colors, selected, right-left, right)
        kwargs = dict(text_scale=self.text_scale, focused=focus, clock_now=now,
                      background=background, time_mode=self.time_mode)
        if self.graph_mode == "heatmap":
            draw = render_heatmap
        else:
            draw = render_graph
            kwargs.update(pins=tuple(self.pins.pins), floating_panel=True,
                          row_offset=self.row_offset, active_pin=self.active_pin,
                          line_styles=self.line_styles.copy(), opacities=self.series_opacity.copy())
        presentation = (self.graph_mode,width,height,selected,tuple(colors.items()),tuple(self.line_styles.items()),
                        tuple(self.series_opacity.items()),self.time_mode,tuple(sorted(focus)),tuple(self.pins.pins),
                        self.row_offset,self.active_pin,self.view.zoom,self.view.lag)
        key = (presentation,len(history),history[-1].stamp if history else None,round(right,1))
        context = self.last_context
        def apply(scene):
            if scene.image.size != (self.canvas.winfo_width(), self.canvas.winfo_height()):
                if not window.chrome.is_resizing and self._resize_origin is None:
                    window.schedule_redraw()
                return False
            self.scene = scene
            self.scene_context = context
            self.rendered_bounds = (left,right)
            self.canvas.backdrop_image = scene.image
            self.photo = PhotoImage(scene.image, master=self.canvas)
            self.canvas.itemconfigure(self.image_item, image=self.photo)
            self.canvas._resize_preview = None
            self.canvas.delete('pending-pin')
            if scene.panel:
                if self.sample_panel is None:
                    self.sample_panel = SamplePanel(self)
                self.sample_panel.display(scene)
            elif self.sample_panel:
                self.sample_panel.place_forget()
            if isinstance(scene, HeatmapScene) and self.hover_position:
                self.show_heatmap_hover()
        if self.controller.async_render:
            self.controller.queue_frame(self,key,presentation,args,kwargs,apply,draw)
        else:
            apply(draw(*args,**kwargs))

    def export_series(self, uuid, kind, directory=None):
        if not self.last_context or not self.rendered_bounds:
            raise ValueError("Wait for the graph to render.")
        history, devices, colors, selected, seconds, now, available = self.scene_context or self.last_context
        left, right = self.rendered_bounds
        records = visible_records(history, uuid, left, right)
        if not records:
            raise ValueError("No recorded samples in the visible range.")
        destination = Path(directory) if directory else user_path('exports')
        destination.mkdir(exist_ok=True)
        name = self.names[uuid]
        filename = "".join(c if c.isalnum() else "-" for c in name).strip("-")
        path = destination / (datetime.now().strftime("%Y%m%d-%H%M%S-%f")+f"-{filename}-{self.key}.{kind}")
        if kind == "csv":
            export_csv(path, records, uuid, name)
        elif kind == "pdf":
            colors = {uid: self.series_colors.get(uid, color) for uid,color in colors.items()}
            export_pdf(path, records, uuid, self.key, devices, colors, self.line_styles,
                       self.pins.pins, left, right, now, opacities=self.series_opacity, time_mode=self.time_mode,
                       heatmap_history=history if isinstance(self.scene, HeatmapScene) else None)
        else:
            raise ValueError("Choose CSV or PDF.")
        self.controller.notice = (time.monotonic()+20, f"Saved {name} visible samples to {path}")
        self.controller.refresh_status()
        return path

    def export_image(self):
        if not self.scene:
            return None
        panel = self.scene.panel
        extra_height = panel.image.height+4 if panel else 0
        image = Image.new("RGB", (self.scene.image.width, self.scene.image.height+74+extra_height), PANEL)
        draw = ImageDraw.Draw(image)
        draw.text((16, 10), f"{self.title} ({self.unit})", fill=TEXT, font=font(17, True))
        readings = "    ".join(label.readout for label in self.value_labels.values() if label.winfo_manager())
        draw.text((16, 40), readings, fill=MUTED, font=font(12))
        image.paste(self.scene.image, (0, 74))
        if panel:
            image.paste(panel.image, (0, image.height-panel.image.height),panel.image)
        return image


class DetachedWindow(tk.Toplevel):
    def __init__(self, controller, source):
        super().__init__(controller)
        self.withdraw()
        self._closed = False
        self.redraw_job = None
        self.controller = controller
        self.title(f"{source.title} — New-gpu-monitor-4way4the4play")
        self.configure(bg=BG)
        self.geometry("800x540")
        self.minsize(480, 420)
        self.protocol("WM_DELETE_WINDOW", self.close)
        header = tk.Frame(self,bg=BG)
        header.pack(fill="x",padx=18,pady=(8,0))
        title = tk.Label(header,text="New-gpu-monitor-4way4the4play",bg=BG,fg=TEXT,font=("Segoe UI",12,"bold"))
        title.pack(side="left")
        self.chrome = WindowChrome(self,header,(title,))
        controls = tk.Frame(self, bg=BG)
        controls.pack(fill="x", padx=18, pady=(8, 12))
        self.gpu_choice = DarkSelect(controls, state="readonly", width=23,
                                     values=controller.gpu_choice.cget("values"))
        self.gpu_choice.set(controller.gpu_choice.get())
        self.gpu_choice.pack(side="left")
        self.gpu_choice.bind("<<ComboboxSelected>>", lambda _: controller.filter_changed(self))
        self.window_choice = DarkSelect(controls, state="readonly", values=list(WINDOWS), width=11)
        self.window_choice.set(controller.window_choice.get())
        self.window_choice.pack(side="left", padx=10)
        self.window_choice.bind("<<ComboboxSelected>>", lambda _: self.schedule_redraw())
        self.export_button = button(controls, "Export", lambda: controller.open_export([self.chart], self.export_button))
        self.export_button.pack(side="right")
        self.chart = Chart(self, controller, source.key, source.title, source.unit, False, source.pins.copy())
        self.chart.focus_set = set(source.focus_set)
        self.chart.series_colors = source.series_colors.copy()
        self.chart.line_styles = source.line_styles.copy()
        self.chart.series_opacity = source.series_opacity.copy()
        self.chart.time_mode = source.time_mode
        self.chart.set_graph_mode(source.graph_mode, redraw=False)
        self.chart.view = TimeView(source.view.zoom, source.view.lag)
        self.chart.pack(fill="both", expand=True, padx=12, pady=(0, 9))
        tk.Label(self, text="Shared live data · independent GPU, history and pins · left-click a line to pin",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(fill="x", padx=16, pady=(0, 12))
        self.ambient = AmbientTheme(self)
        self.deiconify()

    def schedule_redraw(self):
        if not self._closed and self.redraw_job is None:
            self.redraw_job = self.after(30, self.run_redraw)

    def run_redraw(self):
        self.redraw_job = None
        self.redraw_chart()

    def redraw_chart(self):
        if self.redraw_job is not None:
            self.after_cancel(self.redraw_job)
            self.redraw_job = None
        if self.winfo_viewable() and not self.chrome.is_resizing:
            self.chart.render(*self.controller.context(self.gpu_choice, self.window_choice))
            if getattr(self, "glass_popup", None):
                self.glass_popup.render(refresh_background=True)

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self.redraw_job is not None:
            self.after_cancel(self.redraw_job)
            self.redraw_job = None
        if getattr(self, "glass_popup", None):
            self.glass_popup.close()
        if self.controller.render_pipeline:
            self.controller.render_pipeline.discard(self.chart)
        self.controller.detached.remove(self)
        if hasattr(self,"chrome"):
            self.chrome.detach()
        self.ambient.close()
        self.destroy()


class Dashboard(tk.Tk):
    def __init__(self, collect=True, persist=None, data_dir=None, preferences=None, async_render=None):
        super().__init__()
        self.withdraw()
        self._closed = False
        self.async_render = collect if async_render is None else async_render
        self.render_pipeline = None
        self.render_poll_job = None
        self._last_ambient = 0
        self.ui_stalls = 0
        self.max_ui_delay = 0
        self._heartbeat_at = time.monotonic()
        self.global_gpu_settings = BooleanVar(self, True)
        self.global_colors, self.global_styles, self.global_opacity = {}, {}, {}
        self.title(f"New-gpu-monitor-4way4the4play {VERSION}")
        self.geometry("1180x960")
        self.minsize(450, 600)
        self.configure(bg=BG)
        self.active_tab = "live"
        self.replay_track = None
        self.replay_loading = False
        self.replay_job = None
        self._replay_slider_updating = False
        self.history = deque(maxlen=4000)
        self.system_history = deque(maxlen=4000)
        self.system_latest_at = None
        self.system_error = None
        persist_enabled=collect if persist is None else persist
        preferences_enabled=collect if preferences is None else preferences
        self.data_dir=Path(data_dir) if data_dir is not None else (data_directory() if persist_enabled or preferences_enabled else None)
        self.preferences=Preferences(self.data_dir/'preferences.json') if preferences_enabled else None
        self.saved_preferences=self.preferences.load() if self.preferences else {}
        self.screen_layout = self.saved_preferences.get('main', {}).get('screen_layout', 'vertical')
        self.preset_sizes = {}
        self.preference_job=None
        self.preferences_error=('Preferences: '+self.preferences.error) if self.preferences and self.preferences.error else None
        self.store=HistoryStore(self.data_dir/'history.sqlite3') if persist_enabled else None
        self.storage_error=None
        self.restored_count=0
        self.devices, self.colors, self.available = {}, {}, set()
        self.paused, self.frozen_at, self.latest_at = False, None, None
        self.latest_wall, self.error, self.notice = None, None, None
        self.detached = []
        self.redraw_job, self.layout_job, self.tick_job = None, None, None
        self.columns = None
        self.collector = Collector() if collect else None
        self.system_collector = None
        if collect:
            try:
                self.system_collector = SystemCollector()
            except (ImportError, OSError, RuntimeError) as exc:
                self.system_error = f"System sensors unavailable: {exc}"
        self.protocol("WM_DELETE_WINDOW", self.close)
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=7, pady=(6, 1))
        self.chrome = WindowChrome(self, header)
        for control in self.chrome.buttons.values():
            control.configure(pady=3)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=7, pady=(0, 7))
        self.sidebar = Sidebar(body, self)
        self.sidebar.pack(side="left", fill="y", padx=(0, 6))
        self.sidebar.add("live", "All GPUs", lambda: self.show_gpu(None))
        self.sidebar.gpu_group = tk.Frame(self.sidebar.content, bg=BG)
        self.sidebar.gpu_group.pack(fill="x")
        self.sidebar.gpu_details = tk.Frame(self.sidebar.gpu_group, bg=BG)
        self.layout_button = self.sidebar.add("layouts", "Screen presets", self.open_screen_presets)
        self.sidebar.add("overview", "Combined usage", lambda: self.select_page("overview"))
        self.sidebar.add("replay", "Replay", self.show_replay)
        self.sidebar.add("resources", "Resources", self.show_resources)
        self.sidebar.add("system", "System graphs", self.show_system)
        self.sidebar.add("apps", "GPU apps", self.show_apps)
        self.sidebar.separator()
        self.sidebar.add("controls", "Monitor controls", self.show_controls)
        self.export_button = self.sidebar.add("export", "Export graphs", self.export_live)
        self.pause_button = self.sidebar.add("pause", "Pause", self.toggle_pause)
        self.settings_button = self.sidebar.add("settings", "Settings and logs", self.open_settings)

        workspace = tk.Frame(body, bg=BG)
        workspace.pack(side="left", fill="both", expand=True)
        self.live_page = tk.Frame(workspace, bg=BG)
        self.replay_page = tk.Frame(workspace, bg=BG)
        self.system_page = tk.Frame(workspace, bg=BG)
        self.resources_page = tk.Frame(workspace, bg=BG)
        self.controls_page = tk.Frame(workspace, bg=BG)
        self.apps_page = AppsTab(workspace, self)
        self.usage_overview = UsageOverview(workspace, self)
        self.pages = {
            "overview": self.usage_overview,
            "live": self.live_page, "replay": self.replay_page, "resources": self.resources_page,
            "system": self.system_page, "apps": self.apps_page, "controls": self.controls_page,
        }
        self.live_page.pack(fill="both", expand=True)
        self.sidebar.select("live")
        self.setup_controls_page()

        self.viewport = tk.Canvas(self.live_page, bg=BG, highlightthickness=0)
        self.page_scrollbar = SlimScrollbar(self.live_page, "vertical", self.viewport.yview, inset=True)
        self.viewport.pack(side="left", fill="both", expand=True)
        self.viewport.configure(
            yscrollcommand=lambda first, last: self.sync_graph_scrollbar(self.page_scrollbar, self.charts, first, last),
            yscrollincrement=24,
        )
        self.chart_area = tk.Frame(self.viewport, bg=BG)
        self.grid_item = self.viewport.create_window(0, 0, window=self.chart_area, anchor="nw")
        self.charts = []
        self.metric_buttons, self.metric_options = {}, {}
        self.expanded_metric = None
        details = self.sidebar.gpu_details
        self.live_history_button = button(details, "History", self.open_live_history)
        self.live_history_button.pack(fill="x", pady=(2, 1))
        for key, title, unit in METRICS:
            control = button(details, title, lambda metric=key: self.toggle_metric_options(metric))
            control.configure(anchor="w", padx=5, pady=2)
            control.pack(fill="x", pady=1)
            self.metric_buttons[key] = control
            options = tk.Frame(details, bg=PANEL)
            self.metric_options[key] = options
            self.charts.append(Chart(self.chart_area, self, key, title, unit, sidebar=options))
        self.update_live_sidebar()
        self.setup_resources_page()
        self.viewport.bind("<Configure>", self.schedule_layout)
        self._middle_scroll_origin = None
        self.bind("<MouseWheel>", self.scroll_graphs, add="+")
        self.bind("<ButtonPress-2>", self.begin_middle_scroll, add="+")
        self.bind("<B2-Motion>", self.middle_scroll_motion, add="+")
        self.bind("<ButtonRelease-2>", self.end_middle_scroll, add="+")
        self.setup_replay_tab()
        self.setup_system_tab()
        self.ambient = AmbientTheme(self)
        self.deiconify()
        self.update_idletasks()
        self.layout_graphs()
        if self.saved_preferences:
            self.restore_preferences()
        if self.preferences:
            self.preference_job=self.after(1500,self.periodic_preferences)
        if collect:
            self.tick_job = self.after(100, self.tick)
        self.after(250,self.heartbeat)
        logging.getLogger('gpu_live_graphs').info('phase=dashboard_ready async_render=%s',self.async_render)

    def setup_controls_page(self):
        page = self.controls_page
        heading = tk.Label(page, text="Monitor controls", bg=BG, fg=TEXT,
                           font=("Segoe UI", 18, "bold"))
        heading.pack(anchor="w", padx=16, pady=(12, 10))
        filters = tk.Frame(page, bg=PANEL)
        filters.pack(fill="x", padx=16)
        filters.columnconfigure(1, weight=1)
        tk.Label(filters, text="GPU", bg=PANEL, fg=MUTED, font=("Segoe UI", 10)).grid(
            row=0, column=0, sticky="w", padx=(12, 10), pady=(12, 5))
        self.gpu_choice = DarkSelect(filters, state="readonly", values=["All GPUs"], width=23)
        self.gpu_choice.grid(row=0, column=1, sticky="w", pady=(12, 5))
        self.gpu_choice.bind("<<ComboboxSelected>>", lambda _: self.filter_changed(self))
        tk.Label(filters, text="History", bg=PANEL, fg=MUTED, font=("Segoe UI", 10)).grid(
            row=1, column=0, sticky="w", padx=(12, 10), pady=(0, 10))
        self.window_choice = DarkSelect(filters, state="readonly", values=list(WINDOWS), width=12)
        self.window_choice.set("1 minute")
        self.window_choice.grid(row=1, column=1, sticky="w", pady=(0, 10))
        self.window_choice.bind("<<ComboboxSelected>>", lambda _: self.schedule_redraw())

        self.topmost = BooleanVar(self, False)
        for label, variable, action in (
            ("Always on top", self.topmost, lambda: self.attributes("-topmost", self.topmost.get())),
            ("Global GPU settings", self.global_gpu_settings, self.toggle_global_gpu_settings),
        ):
            tk.Checkbutton(page, text=label, variable=variable, command=action, bg=BG, fg=TEXT,
                           selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
                           font=("Segoe UI", 10)).pack(anchor="w", padx=16, pady=(8, 0))

        self.legend = tk.Frame(page, bg=BG)
        self.legend.pack(fill="x", padx=16, pady=(7, 12))
        self.legend_labels = {}
        self.legend.bind("<Configure>", lambda _: self.layout_legend())
        self.live = tk.Label(page, text="CONNECTING", bg=BG, fg=COLORS[0], font=("Segoe UI", 10, "bold"))
        self.live.pack(anchor="w", padx=16)
        self.status = tk.Label(page, text="Reading graphics cards.", bg=BG, fg=MUTED,
                               anchor="w", font=("Segoe UI", 10), justify="left", wraplength=350)
        self.status.pack(fill="x", padx=16, pady=(4, 12))
        page.bind("<Configure>", lambda event: self.status.configure(wraplength=max(220, event.width-32)))

    def setup_resources_page(self):
        """Keep the existing gauges, detailed graphs and heatmap in their own scrollable page."""
        self.resources_viewport = tk.Canvas(self.resources_page, bg=BG, highlightthickness=0)
        self.resources_scrollbar = SlimScrollbar(self.resources_page, "vertical", self.resources_viewport.yview)
        self.resources_viewport.pack(side="left", fill="both", expand=True)
        self.resources_viewport.configure(yscrollcommand=self.resources_scrollbar.set, yscrollincrement=24)
        self.resources_grid = tk.Frame(self.resources_viewport, bg=BG)
        self.resources_grid_item = self.resources_viewport.create_window(
            0, 0, window=self.resources_grid, anchor="nw")
        self.resources_viewport.bind("<Configure>", self.schedule_layout)
        self.resources_grid.bind("<Configure>", self.schedule_layout)
        self.resources_grid.columnconfigure(0, weight=1)
        self.resource_overview = ResourceOverview(self.resources_grid, self)
        self.resource_details = tk.Frame(self.resources_grid, bg=BG)
        self.detail_expanded={"cpu":True,"ram":False,"disk":False}
        self.live_system_panels={}
        self.detail_buttons={}
        for kind in ("cpu","ram","disk"):
            card=tk.Frame(self.resource_details,bg=PANEL,highlightbackground=GRID,
                          highlightthickness=1)
            card.pack(fill="x",expand=True,padx=3,pady=4)
            header=tk.Frame(card,bg=PANEL)
            header.pack(fill="x",padx=12,pady=8)
            action=button(header,"",lambda kind=kind:self.toggle_live_detail(kind))
            action.configure(anchor="w",font=("Segoe UI",10,"bold"))
            action.pack(fill="x",expand=True)
            self.detail_buttons[kind]=action
            panel=SystemPanel(card,self,kind)
            self.live_system_panels[kind]=panel
            if self.detail_expanded[kind]:
                panel.pack(fill="both",expand=True,padx=7,pady=(0,8))
            self._set_detail_button(kind)
        self.resource_heatmap = OccupancyHeatmapPanel(self.resources_grid, self)
        for row, panel in enumerate((self.resource_overview, self.resource_details, self.resource_heatmap)):
            panel.grid(row=row, column=0, sticky="ew", pady=(0, LIVE_CHART_GAP))

    def _set_detail_button(self,kind):
        labels={"cpu":"CPU · logical processors and clock",
                "ram":"SYSTEM RAM · utilization and capacity",
                "disk":"STORAGE · read/write and logical volumes"}
        expanded=self.detail_expanded[kind]
        self.detail_buttons[kind].configure(
            text=("▾  " if expanded else "▸  ")+labels[kind]+
            ("   ·  Hide graph" if expanded else "   ·  Expand graph"))

    def toggle_live_detail(self,kind):
        if kind not in self.live_system_panels:
            return
        self.detail_expanded[kind]=not self.detail_expanded[kind]
        panel=self.live_system_panels[kind]
        if self.detail_expanded[kind]:
            panel.pack(fill="both",expand=True,padx=7,pady=(0,8))
        else:
            panel.pack_forget()
        self._set_detail_button(kind)
        self.schedule_layout()
        self.schedule_redraw()

    def setup_replay_tab(self):
        """A separate, extensible view; source data and the live view stay isolated."""
        sources = tk.Frame(self.replay_page, bg=BG)
        sources.pack(fill="x", padx=24, pady=(12, 3))
        button(sources, "Load last recording", self.load_replay).pack(side="left", padx=(0, 8))
        button(sources, "Snapshot this session", lambda: self.load_replay(current=True)).pack(side="left")
        bar = tk.Frame(self.replay_page, bg=BG)
        bar.pack(fill="x", padx=24, pady=(3, 7))
        self.replay_restart_button = button(bar, "Restart", self.replay_restart)
        self.replay_restart_button.pack(side="left", padx=4)
        self.replay_play_button = button(bar, "Play", self.replay_play)
        self.replay_play_button.pack(side="left", padx=4)
        self.replay_pause_button = button(bar, "Pause", self.replay_pause)
        self.replay_pause_button.pack(side="left", padx=4)
        button(bar, "End", self.replay_end).pack(side="left", padx=4)
        tk.Label(bar, text="Speed", bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(side="left", padx=(12, 4))
        self.replay_speed = DarkSelect(bar, values=["0.25×", "0.5×", "1×", "2×", "4×"], width=7)
        self.replay_speed.set("1×")
        self.replay_speed.pack(side="left")
        self.replay_speed.bind("<<ComboboxSelected>>", self.replay_speed_changed)
        seek = tk.Frame(self.replay_page, bg=BG)
        seek.pack(fill="x", padx=24, pady=(0, 6))
        self.replay_slider = tk.Scale(
            seek, from_=0, to=1000, orient="horizontal", showvalue=0, resolution=1,
            bg=BG, fg=TEXT, troughcolor=GRID, activebackground=COLORS[0],
            highlightthickness=0, borderwidth=0, length=400,
            command=self.replay_seek)
        self.replay_slider.configure(state="disabled")
        self.replay_slider.pack(side="left", fill="x", expand=True)
        self.replay_status = tk.Label(
            self.replay_page,
            text="No recording loaded · Replay uses saved samples, never simulated intermediate values.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9), anchor="w", justify="left",
            wraplength=1000)
        self.replay_status.pack(fill="x", padx=24, pady=(0, 7))
        filters = tk.Frame(self.replay_page, bg=BG)
        filters.pack(fill="x", padx=24, pady=(0, 7))
        tk.Label(filters, text="Recorded GPU", bg=BG, fg=MUTED).pack(side="left", padx=(0, 5))
        self.replay_gpu_choice = DarkSelect(filters, values=["All GPUs"], width=28)
        self.replay_gpu_choice.set("All GPUs")
        self.replay_gpu_choice.pack(side="left")
        self.replay_gpu_choice.bind("<<ComboboxSelected>>", lambda _: self.schedule_redraw())
        tk.Label(filters, text="Graph range", bg=BG, fg=MUTED).pack(side="left", padx=(18, 5))
        self.replay_window_choice = DarkSelect(filters, values=list(WINDOWS), width=11)
        self.replay_window_choice.set("1 minute")
        self.replay_window_choice.pack(side="left")
        self.replay_window_choice.bind("<<ComboboxSelected>>", lambda _: self.schedule_redraw())
        tk.Label(
            filters, text="Values show recorded measurements only · playback stops at the final sample",
            bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(18, 0))

        body = tk.Frame(self.replay_page, bg=BG)
        body.pack(fill="both", expand=True, padx=(18, 8))
        self.replay_viewport = tk.Canvas(body, bg=BG, highlightthickness=0)
        self.replay_scrollbar = SlimScrollbar(body, "vertical", self.replay_viewport.yview, inset=True)
        self.replay_viewport.pack(side="left", fill="both", expand=True)
        self.replay_viewport.configure(
            yscrollcommand=lambda first, last: self.sync_graph_scrollbar(
                self.replay_scrollbar, self.replay_charts, first, last),
            yscrollincrement=24,
        )
        self.replay_grid = tk.Frame(self.replay_viewport, bg=BG)
        self.replay_grid_item = self.replay_viewport.create_window(
            0, 0, window=self.replay_grid, anchor="nw")
        self.replay_charts = [Chart(self.replay_grid, self, *metric, detachable=False) for metric in METRICS]
        for chart in self.replay_charts:
            chart.time_mode = "clock"
        self.replay_columns = None
        self.replay_viewport.bind("<Configure>", lambda _: self.layout_replay_graphs())

    def setup_system_tab(self):
        """Add CPU/RAM/Storage without replacing the existing GPU dashboard."""
        tk.Label(self.system_page,
                 text="SYSTEM RESOURCES  ·  Logical CPU utilization, memory and drive metrics",
                 bg=BG,fg=MUTED,font=("Segoe UI",10),anchor="w").pack(
                     fill="x",padx=24,pady=(13,8))
        tk.Label(self.system_page,
                 text="Use Sensors to choose readings and Style / color to change a trace. Scroll with the wheel or middle-drag. CPU clocks are system-reported.",
                 bg=BG,fg=MUTED,font=("Segoe UI",9),anchor="w",wraplength=980,justify="left").pack(
                     fill="x",padx=24,pady=(0,8))
        body=tk.Frame(self.system_page,bg=BG)
        body.pack(fill="both",expand=True,padx=(18,8))
        self.system_viewport=tk.Canvas(body,bg=BG,highlightthickness=0)
        self.system_scrollbar=SlimScrollbar(body,"vertical",self.system_viewport.yview)
        self.system_viewport.pack(side="left",fill="both",expand=True)
        self.system_viewport.configure(
            yscrollcommand=self.system_scrollbar.set,yscrollincrement=24)
        self.system_grid=tk.Frame(self.system_viewport,bg=BG)
        self.system_grid_item=self.system_viewport.create_window(
            0,0,window=self.system_grid,anchor="nw")
        self.system_panels={kind:SystemPanel(self.system_grid,self,kind)
                            for kind in ("cpu","ram","disk")}
        self.system_columns=None
        self.system_viewport.bind("<Configure>",lambda _:self.layout_system_graphs())

    def layout_system_graphs(self):
        width,height=self.system_viewport.winfo_width(),self.system_viewport.winfo_height()
        if width<100 or height<100:
            return
        columns=panel_columns(width)
        if columns!=self.system_columns:
            for panel in self.system_panels.values():
                panel.grid_forget()
            for row in range(3):
                self.system_grid.rowconfigure(row,weight=0,minsize=0,uniform="")
            for col in range(2):
                self.system_grid.columnconfigure(col,weight=0,minsize=0,uniform="")
            if columns==2:
                self.system_grid.columnconfigure(0,weight=1,uniform="resources")
                self.system_grid.columnconfigure(1,weight=1,uniform="resources")
                self.system_grid.rowconfigure(0,weight=1)
                self.system_grid.rowconfigure(1,weight=1)
                self.system_panels["cpu"].grid(row=0,column=0,columnspan=2,
                    sticky="nsew",padx=6,pady=6)
                self.system_panels["ram"].grid(row=1,column=0,sticky="nsew",padx=6,pady=6)
                self.system_panels["disk"].grid(row=1,column=1,sticky="nsew",padx=6,pady=6)
            else:
                self.system_grid.columnconfigure(0,weight=1)
                for row,kind in enumerate(("cpu","ram","disk")):
                    self.system_grid.rowconfigure(row,weight=1)
                    self.system_panels[kind].grid(row=row,column=0,
                        sticky="nsew",padx=6,pady=6)
            self.system_columns=columns
        content_height=max(height,810 if columns==2 else 1140)
        self.system_viewport.itemconfigure(
            self.system_grid_item,width=width,height=content_height)
        self.system_viewport.configure(scrollregion=(0,0,width,content_height))
        if content_height>height:
            self.system_scrollbar.pack(side="right",fill="y")
        else:
            self.system_scrollbar.pack_forget()
        for panel in self.system_panels.values():
            panel.legends.configure(wraplength=max(220,width//columns-64))
        self.schedule_redraw()

    def accept_system(self,snapshot):
        self.system_history.append(snapshot)
        self.system_latest_at=snapshot.stamp
        if self.active_tab in ("system", "resources", "overview"):
            self.schedule_redraw()

    def select_page(self, name):
        if self.active_tab == name:
            return False
        if self.active_tab == "replay":
            self.replay_pause()
        if getattr(self, "glass_popup", None):
            self.glass_popup.close()
        self.pages[self.active_tab].pack_forget()
        self.active_tab = name
        self.pages[name].pack(fill="both", expand=True)
        if name == "live":
            self.select_gpu_sidebar()
        else:
            self.sidebar.select(name)
        self.refresh_status()
        self.schedule_layout()
        self.schedule_redraw()
        return True

    def show_live(self):
        self.select_page("live")

    def select_gpu_sidebar(self):
        uid = self.selected_uuid(self.gpu_choice)
        key = f"gpu:{uid}"
        key = key if key in self.sidebar.buttons else "live"
        if key != self.sidebar.selected:
            self.sidebar.select(key)
        self.update_live_sidebar()

    def show_gpu(self, uid):
        index = list(self.devices).index(uid)+1 if uid is not None else 0
        self.gpu_choice.set(self.gpu_choice.cget("values")[index])
        self.pending_gpu = None
        if not self.sidebar.expanded:
            self.sidebar.toggle()
        self.show_live()
        self.select_gpu_sidebar()
        self.viewport.yview_moveto(0)
        self.schedule_redraw()

    def toggle_metric_options(self, key):
        previous, self.expanded_metric = self.expanded_metric, None
        if previous is not None:
            self.metric_options[previous].pack_forget()
        if key != previous:
            self.expanded_metric = key
            self.metric_options[key].pack(fill="x", after=self.metric_buttons[key], pady=(0, 2))
        self.update_live_sidebar()

    def update_live_sidebar(self):
        uid = self.selected_uuid(self.gpu_choice)
        fresh = self.paused or (self.latest_at is not None and time.monotonic()-self.latest_at < 3)
        reading = self.devices.get(uid) if fresh and uid in self.available else None
        self.live_history_button.configure(text=f"History \u00b7 {self.window_choice.get()}")
        for key, title, unit in METRICS:
            value = getattr(reading, key, None)
            readout = f"  {value:.1f} {unit}" if value is not None else ""
            arrow = "\u25be" if key == self.expanded_metric else "\u25b8"
            self.metric_buttons[key].configure(text=f"{arrow} {title}{readout}")

    def open_live_history(self):
        def select(value):
            self.window_choice.set(value)
            self.schedule_redraw()
        menu = self.sidebar_menu(self.live_history_button)
        for label in WINDOWS:
            marker = "\u2713  " if label == self.window_choice.get() else "    "
            menu.add_command(label=marker + label, command=lambda name=label: select(name))
        self.post_sidebar_menu(self.live_history_button, menu)

    def open_screen_presets(self):
        menu = self.sidebar_menu(self.layout_button)
        for key, label in SCREEN_LAYOUTS.items():
            marker = "\u2713  " if key == self.screen_layout else "    "
            menu.add_command(label=marker + label, command=lambda layout=key: self.set_screen_layout(layout))
        self.post_sidebar_menu(self.layout_button, menu)

    def sidebar_menu(self, source):
        if getattr(self, "_sidebar_menu", None) is not None:
            self._sidebar_menu.destroy()
        self._sidebar_menu = tk.Menu(source, tearoff=False, bg=PANEL, fg=TEXT, activebackground=GRID)
        return self._sidebar_menu

    @staticmethod
    def post_sidebar_menu(source, menu):
        try:
            menu.tk_popup(source.winfo_rootx()+source.winfo_width(), source.winfo_rooty())
        finally:
            menu.grab_release()

    def set_screen_layout(self, layout):
        if layout != self.screen_layout:
            self.preset_sizes[self.screen_layout] = {chart.key: chart.custom_size for chart in self.charts}
            self.screen_layout = layout
            sizes = self.preset_sizes.get(layout, {})
            for chart in self.charts:
                chart.custom_size = sizes.get(chart.key)
        self.show_live()
        self.viewport.yview_moveto(0)
        self.schedule_layout()

    def show_resources(self):
        self.select_page("resources")

    def show_system(self):
        if self.select_page("system"):
            self.layout_system_graphs()

    def show_apps(self):
        if self.select_page("apps"):
            self.apps_page.refresh()

    def show_controls(self):
        self.select_page("controls")

    def show_replay(self):
        if self.select_page("replay"):
            self.layout_replay_graphs()
            if self.replay_track is None and not self.replay_loading:
                self.load_replay()

    def export_live(self):
        self.show_live()
        return self.open_export()

    def layout_replay_graphs(self):
        width, height = self.replay_viewport.winfo_width(), self.replay_viewport.winfo_height()
        if width < 100 or height < 100:
            return
        columns = panel_columns(width)
        rows = 4 // columns
        if columns != self.replay_columns:
            for i in range(4):
                self.replay_grid.rowconfigure(i, weight=0, minsize=0, uniform="")
            for i in range(2):
                self.replay_grid.columnconfigure(i, weight=0, minsize=0, uniform="")
            for i in range(columns):
                self.replay_grid.columnconfigure(i, weight=1, uniform="panels")
            for i in range(rows):
                self.replay_grid.rowconfigure(i, weight=1, uniform="panels")
            for i, chart in enumerate(self.replay_charts):
                chart.grid(row=i//columns, column=i%columns,
                           sticky="nsew", padx=6, pady=6)
            self.replay_columns = columns
        content_height = max(height, rows * CHART_HEIGHT[columns])
        self.replay_viewport.itemconfigure(
            self.replay_grid_item, width=width, height=content_height)
        self.replay_viewport.configure(scrollregion=(0, 0, width, content_height))
        if content_height <= height:
            self.replay_viewport.yview_moveto(0)
        self.replay_status.configure(wraplength=max(350, self.winfo_width() - 48))
        self.schedule_redraw()

    def load_replay(self, current=False):
        self.replay_pause()
        self.replay_loading = True
        self.replay_status.configure(text="Loading recorded samples from local history…")
        if self.store:
            requested = self.store.replay_current() if current else self.store.replay_latest()
            if not requested:
                self.replay_loading = False
                self.replay_status.configure(
                    text="History writer is busy. Select Load last recording to retry.")
        else:
            self.replay_loading = False
            self.replay_track = ReplayTrack(tuple(self.history), "in-memory")
            self.configure_replay_source()

    def configure_replay_source(self, error=None):
        track = self.replay_track
        labels = gpu_labels(track.devices) if track else {}
        self.replay_gpu_choice.configure(values=["All GPUs"] + list(labels.values()))
        self.replay_gpu_choice.set("All GPUs")
        self.replay_slider.configure(state="normal" if track and track.records else "disabled")
        self.update_replay_status(error)
        self.schedule_redraw()

    def update_replay_status(self, error=None):
        track = self.replay_track
        if error:
            message = "Could not load recording: " + str(error)
        elif self.replay_loading:
            message = "Loading newest retained recording from local history…"
        elif not track or not track.records:
            message = "No saved recording found in retained history."
        else:
            start = datetime.fromtimestamp(track.start).strftime("%b %d, %H:%M:%S")
            finish = datetime.fromtimestamp(track.end).strftime("%b %d, %H:%M:%S")
            current = datetime.fromtimestamp(track.position).strftime("%b %d, %H:%M:%S")
            source = ("In-memory preview" if track.session == "in-memory" else
                      "Current session snapshot" if self.store and track.session == self.store.session else
                      "Last completed recording")
            state = "PLAYING" if track.playing else "END" if track.fraction == 1 else "READY"
            message = (f"{source} · {start} → {finish} · "
                       f"{current} · sample {track.index+1}/{len(track.records)} · {state}")
        self.replay_status.configure(text=message)
        if track and track.records:
            self._replay_slider_updating = True
            try:
                self.replay_slider.set(round(track.fraction * 1000))
            finally:
                self._replay_slider_updating = False
        if self.active_tab == "replay":
            self.refresh_status()

    def replay_context(self):
        track = self.replay_track
        seconds = WINDOWS.get(self.replay_window_choice.get(), 60)
        if not track or not track.records:
            return (), {}, {}, None, seconds, time.monotonic(), frozenset()
        devices = dict(track.devices)
        current = track.current()
        for reading in current.readings:
            devices[reading.uuid] = reading
        ids = list(devices)
        selected_index = self.replay_gpu_choice.current()
        selected = ids[selected_index-1] if 0 < selected_index <= len(ids) else None
        colors = {uid: self.colors.get(uid, COLORS[i % len(COLORS)])
                  for i, uid in enumerate(devices)}
        return (track.history(seconds), devices, colors, selected,
                seconds, track.stamp, track.available())

    def replay_seek(self, value):
        if self._replay_slider_updating or not self.replay_track or not self.replay_track.records:
            return
        self.replay_track.seek(float(value) / 1000)
        self.update_replay_status()
        self.schedule_redraw()

    def replay_speed_changed(self, _=None):
        if self.replay_track:
            self.replay_track.speed = float(self.replay_speed.get().rstrip("×"))

    def replay_play(self):
        if not self.replay_track or not self.replay_track.records:
            self.load_replay()
            return
        self.replay_speed_changed()
        self.replay_track.play(time.monotonic())
        self.update_replay_status()
        if self.replay_job is None and self.replay_track.playing:
            self.replay_job = self.after(125, self.replay_tick)

    def replay_pause(self):
        if self.replay_track:
            self.replay_track.pause()
        if self.replay_job is not None:
            self.after_cancel(self.replay_job)
            self.replay_job = None
        if hasattr(self, "replay_status"):
            self.update_replay_status()

    def replay_restart(self):
        if self.replay_track and self.replay_track.records:
            self.replay_track.seek(0)
            self.update_replay_status()
            self.schedule_redraw()

    def replay_end(self):
        if self.replay_track and self.replay_track.records:
            self.replay_track.seek(1)
            self.update_replay_status()
            self.schedule_redraw()

    def replay_tick(self):
        self.replay_job = None
        if self._closed or self.active_tab != "replay" or not self.replay_track:
            return
        if self.replay_track.advance(time.monotonic()):
            self.update_replay_status()
            self.schedule_redraw()
        if self.replay_track.playing:
            self.replay_job = self.after(125, self.replay_tick)

    def heartbeat(self):
        drain_resources()
        from diagnostics import pulse
        pulse()
        if self.replay_loading:
            self.poll_history()
        now=time.monotonic()
        delay=max(0,now-self._heartbeat_at-.25)
        self.max_ui_delay=max(self.max_ui_delay,delay)
        if delay>.1:
            self.ui_stalls+=1
            logging.getLogger('gpu_live_graphs').warning('UI delay %.3fs',delay)
        self._heartbeat_at=now
        if not self._closed:
            self.after(250,self.heartbeat)

    def all_charts(self):
        return self.charts + getattr(self, "replay_charts", []) + [window.chart for window in self.detached]

    def sync_global_settings(self):
        for chart in self.all_charts():
            chart.series_colors=dict(self.global_colors)
            chart.line_styles=dict(self.global_styles)
            chart.series_opacity=dict(self.global_opacity)
        self.colors.update(self.global_colors)
        self.update_legend_focus()

    def update_legend_focus(self):
        """Slightly dim unselected legend labels without losing their GPU colors."""
        selected = self.charts[0].focus_set if self.charts else set()
        for uid, label in self.legend_labels.items():
            color = self.colors.get(uid, COLORS[0])
            label.configure(fg=dim_color(color) if selected and uid not in selected else color)

    def toggle_global_gpu_settings(self):
        if self.global_gpu_settings.get():
            self.sync_global_settings()
            selection = set(self.charts[0].focus_set)
            for chart in self.all_charts():
                chart.focus_set = set(selection)
        self.update_legend_focus()
        logging.getLogger('gpu_live_graphs').info('Global GPU settings=%s',self.global_gpu_settings.get())
        self.schedule_redraw()

    def apply_gpu_setting(self,chart,uuid,kind,value):
        if kind=='colors':
            value=normalize_color(value)
            attribute,canonical='series_colors',self.global_colors
        elif kind=='styles':
            if value not in GPU_STYLES:
                raise ValueError('Unknown line style')
            attribute,canonical='line_styles',self.global_styles
        elif kind=='opacity':
            import math
            value=float(value)
            if not math.isfinite(value) or not 0<=value<=1:
                raise ValueError('Opacity must be between zero and one')
            attribute,canonical='series_opacity',self.global_opacity
        else:
            raise ValueError('Unknown GPU setting')
        targets=self.all_charts() if self.global_gpu_settings.get() else [chart]
        if self.global_gpu_settings.get():
            canonical[uuid]=value
            if kind=='colors':
                self.colors[uuid]=value
                if uuid in self.legend_labels:
                    self.update_legend_focus()
        for target in targets:
            getattr(target,attribute)[uuid]=value
        chart.refresh()
        self.schedule_redraw()

    def queue_frame(self,owner,key,presentation,args,kwargs,apply,draw=None):
        if self.render_pipeline is None:
            self.render_pipeline=RenderPipeline()
        self.render_pipeline.request(owner,key,presentation,draw or render_graph,args,kwargs,apply)
        if self.render_poll_job is None:
            self.render_poll_job=self.after(16,self.poll_renders)

    def poll_renders(self):
        self.render_poll_job=None
        if self._closed or self.render_pipeline is None:
            return
        drain_resources()
        self.render_pipeline.poll()
        if self.render_pipeline.busy():
            self.render_poll_job=self.after(16,self.poll_renders)

    def wait_for_renders(self,timeout=15):
        deadline=time.monotonic()+timeout
        # Wait for frames requested at entry (or newer), even while live sampling continues.
        targets={owner:state['wanted_id'] for owner,state in self.render_pipeline.states.items()} if self.render_pipeline else {}
        while self.render_pipeline and any(owner in self.render_pipeline.states and self.render_pipeline.states[owner]['done_id']<serial for owner,serial in targets.items()):
            self.update()
            if time.monotonic()>deadline:
                raise TimeoutError('Graph rendering did not finish')
            time.sleep(.005)

    def open_settings(self):
        from settings_menu import SettingsMenu
        return SettingsMenu(self,self.settings_button)

    def selected_uuid(self,control):
        index=control.current()
        return list(self.devices)[index-1] if 0<index<=len(self.devices) else None

    def apply_gpu_selection(self,root):
        uid=getattr(root,'pending_gpu',None)
        if uid in self.devices:
            root.gpu_choice.set(root.gpu_choice.cget('values')[list(self.devices).index(uid)+1])
            root.pending_gpu=None

    def filter_changed(self,root):
        root.pending_gpu=None
        if root is self and self.active_tab == "live":
            self.select_gpu_sidebar()
        root.schedule_redraw()

    def restore_view(self,chart,state):
        chart.series_colors=dict(state.get('colors',{}))
        chart.line_styles=dict(state.get('styles',{}))
        chart.series_opacity=dict(state.get("opacity",{}))
        chart.time_mode=state.get("time_mode","relative")
        chart.set_graph_mode(state.get("graph_mode","line"), redraw=False)
        chart.focus_set=set(state.get('focus_uuids', []))
        if not chart.focus_set and state.get('focus'):
            chart.focused_uuid=state['focus']
        chart.view.zoom=state.get('zoom',1)
        chart.view.lag=state.get('lag',0)

    def restore_preferences(self):
        state=self.saved_preferences.get('main',{})
        self.global_gpu_settings.set(state.get('global_gpu_settings',True))
        canonical=self.saved_preferences.get('gpu_settings',{})
        self.global_colors=dict(canonical.get('colors',{}))
        self.global_styles=dict(canonical.get('styles',{}))
        self.global_opacity=dict(canonical.get('opacity',{}))
        self.window_choice.set(state.get('history','1 minute'))
        self.pending_gpu=state.get('gpu')
        self.topmost.set(state.get('topmost',False))
        self.attributes('-topmost',self.topmost.get())
        if state.get('bounds'):
            self.chrome.restore_bounds(state['bounds'],state.get('maximized',False))
        for chart in self.charts:
            self.restore_view(chart,state.get('charts',{}).get(chart.key,{}))
        for chart in self.replay_charts:
            chart.set_graph_mode(state.get('replay_modes',{}).get(chart.key,'line'), redraw=False)
        for item in self.saved_preferences.get('detached',[]):
            source=next((c for c in self.charts if c.key==item['metric']),None)
            if source is None:
                continue
            window=self.open_window(source)
            self.restore_view(window.chart,item)
            window.window_choice.set(item.get('history','1 minute'))
            window.pending_gpu=item.get('gpu')
            if item.get('bounds'):
                window.chrome.restore_bounds(item['bounds'],item.get('maximized',False))

        if self.global_gpu_settings.get():
            if not self.global_colors:
                self.global_colors.update(self.charts[0].series_colors)
                self.global_styles.update(self.charts[0].line_styles)
                self.global_opacity.update(self.charts[0].series_opacity)
            self.sync_global_settings()
        resources=self.saved_preferences.get('resources',{})
        if resources:
            for gauge,spec in zip(self.resource_overview.gauges,resources['gauges']):
                gauge.spec.metric=spec['metric']
                gauge.spec.style=spec['style']
                gauge.spec.color=spec['color']
            self.resource_overview.set_collapsed(resources['collapsed'])
            for key,panels in (('panels',self.system_panels),('live_panels',self.live_system_panels)):
                for group,state in resources.get(key,{}).items():
                    panels[group].restore_preferences(state)
            for group,expanded in resources.get('details',{}).items():
                if expanded!=self.detail_expanded[group]:
                    self.toggle_live_detail(group)
            heatmap=resources['heatmap']
            self.resource_heatmap.metric=heatmap['metric']
            self.resource_heatmap.sensor_button.configure(text=series_label(heatmap['metric'])+'  ▾')
            self.resource_heatmap.set_window(heatmap['window'])
            self.resource_heatmap.set_expanded(heatmap['expanded'])

    def chart_preferences(self,chart):
        colors={uid:chart.series_color(uid) for uid in self.devices}
        colors.update(chart.series_colors)
        return {'colors':colors,'styles':chart.line_styles,'opacity':chart.series_opacity,'time_mode':chart.time_mode,'focus':chart.focused_uuid,
                'focus_uuids':sorted(chart.focus_set),'graph_mode':chart.graph_mode,
                'zoom':chart.view.zoom,'lag':chart.view.lag}

    def preference_state(self):
        state={'schema':1,'main':{'bounds':list(self.chrome.preference_bounds()),'maximized':self.chrome.is_maximized(),
               'global_gpu_settings':self.global_gpu_settings.get(),'topmost':self.topmost.get(),'gpu':getattr(self,'pending_gpu',None) or self.selected_uuid(self.gpu_choice),
               'history':self.window_choice.get(),'charts':{c.key:self.chart_preferences(c) for c in self.charts}},'detached':[]}
        state['gpu_settings']={'colors':self.global_colors,'styles':self.global_styles,'opacity':self.global_opacity}
        state['resources']=dict(gauges=[dict(metric=g.spec.metric,style=g.spec.style,color=g.spec.color) for g in self.resource_overview.gauges],
            collapsed=self.resource_overview.collapsed,details=dict(self.detail_expanded),
            panels={k:p.preference_state() for k,p in self.system_panels.items()},
            live_panels={k:p.preference_state() for k,p in self.live_system_panels.items()},
            heatmap=dict(metric=self.resource_heatmap.metric,window=self.resource_heatmap.range_name,expanded=self.resource_heatmap.expanded))
        state['main']['screen_layout'] = self.screen_layout
        state['main']['replay_modes']={c.key:c.graph_mode for c in self.replay_charts}
        for window in self.detached:
            item=self.chart_preferences(window.chart)
            item.update(metric=window.chart.key,bounds=list(window.chrome.preference_bounds()),maximized=window.chrome.is_maximized(),
                        gpu=getattr(window,'pending_gpu',None) or self.selected_uuid(window.gpu_choice),history=window.window_choice.get())
            state['detached'].append(item)
        return state

    def save_preferences(self):
        if not self.preferences:
            return
        try:
            self.preferences.save(self.preference_state())
            if not self.preferences.read_only:
                self.preferences_error=None
        except (OSError,ValueError,TypeError) as error:
            message='Could not save preferences: '+str(error)
            if message!=self.preferences_error:
                logging.getLogger('gpu_live_graphs').error(message)
            self.preferences_error=message

    def periodic_preferences(self):
        self.preference_job=None
        if not self._closed:
            self.save_preferences()
            self.preference_job=self.after(5000,self.periodic_preferences)

    def layout_legend(self):
        cell = max((label.winfo_reqwidth()+12 for label in self.legend_labels.values()), default=1)
        columns = max(1, self.legend.winfo_width() // cell)
        for index, label in enumerate(self.legend_labels.values()):
            label.grid(row=index//columns, column=index%columns, sticky="w", padx=(0, 12), pady=2)

    def schedule_layout(self, _=None):
        if self.layout_job is None:
            self.layout_job = self.after(16, self.layout_active_page)

    def layout_active_page(self):
        self.layout_job = None
        if self.active_tab == "live":
            self.layout_graphs()
        elif self.active_tab == "resources":
            self.layout_resources()

    def resize_chart(self, chart, width, height):
        columns = self.columns or 1
        row = self.charts.index(chart) // columns
        for sibling in self.charts[row*columns:(row+1)*columns]:
            sibling.custom_size = None
        chart.custom_size = (max(LIVE_CHART_MIN_WIDTH, width), max(LIVE_CHART_MIN_HEIGHT, height))
        self.schedule_layout()

    def layout_graphs(self):
        width, height = self.viewport.winfo_width(), self.viewport.winfo_height()
        if width < 100 or height < 100:
            return
        fits_grid = width >= 2*LIVE_CHART_MIN_WIDTH + LIVE_CHART_GAP
        columns = self.columns = 2 if self.screen_layout == "grid" and fits_grid else 1
        rows = [self.charts[i:i+columns] for i in range(0, len(self.charts), columns)]
        manual_heights = [
            max((chart.custom_size[1] for chart in row if chart.custom_size), default=0)
            for row in rows
        ]
        gap = LIVE_CHART_GAP
        available_height = height - gap*(len(rows)-1)
        minimum_height = CHART_HEIGHT[1] if self.screen_layout == "vertical" else LIVE_CHART_MIN_HEIGHT
        auto_height = max(minimum_height,
                          (available_height-sum(manual_heights)) // max(1, manual_heights.count(0)))
        heights = [value or auto_height for value in manual_heights]
        heights[-1] += max(0, available_height-sum(heights))

        y = 0
        for row, row_height in zip(rows, heights):
            cell_widths = (width,)
            if columns == 2:
                usable = width-gap
                if row[0].custom_size:
                    first = row[0].custom_size[0]
                elif row[1].custom_size:
                    first = usable-row[1].custom_size[0]
                else:
                    first = usable//2
                first = max(LIVE_CHART_MIN_WIDTH, min(usable-LIVE_CHART_MIN_WIDTH, first))
                cell_widths = (first, usable-first)
            x = 0
            for chart, cell_width in zip(row, cell_widths):
                chart.place(x=x, y=y, width=cell_width, height=row_height)
                x += cell_width+gap
            y += row_height+gap
        content_height = y-gap
        self.viewport.itemconfigure(self.grid_item, width=width, height=content_height)
        self.viewport.configure(scrollregion=(0, 0, width, content_height))
        if content_height <= height:
            self.viewport.yview_moveto(0)
        self.schedule_redraw()

    def layout_resources(self):
        viewport = self.resources_viewport
        width, height = viewport.winfo_width(), viewport.winfo_height()
        if width < 100 or height < 100:
            return
        self.resources_viewport.itemconfigure(self.resources_grid_item, width=width)
        self.resource_overview.arrange(width-16)
        content_height = max(height, self.resources_grid.winfo_reqheight())
        viewport.configure(scrollregion=(0, 0, width, content_height))
        if content_height > height:
            self.resources_scrollbar.pack(side="right", fill="y")
        else:
            self.resources_scrollbar.pack_forget()
            viewport.yview_moveto(0)
        self.schedule_redraw()

    def scroll_viewport(self, widget):
        ancestor = widget
        while ancestor is not None:
            if ancestor is self.sidebar:
                return self.sidebar.viewport
            ancestor = ancestor.master
        pages = {"live": (self.live_page, self.viewport),
                 "replay": (self.replay_page, self.replay_viewport),
                 "resources": (self.resources_page, self.resources_viewport),
                 "system": (self.system_page, self.system_viewport)}
        page, viewport = pages.get(self.active_tab, (None, None))
        while widget is not None:
            if widget is page:
                return viewport
            widget = widget.master

    def sync_graph_scrollbar(self, scrollbar, charts, first, last):
        moved = scrollbar.first != float(first)
        scrollbar.set(first, last)
        if moved and any(chart.sample_panel is not None for chart in charts):
            self.schedule_redraw()

    def scroll_graphs(self, event):
        viewport = self.scroll_viewport(event.widget)
        if viewport is not None and event.delta:
            viewport.yview_scroll(-3 if event.delta > 0 else 3, "units")
            return "break"

    def begin_middle_scroll(self, event):
        viewport = self.scroll_viewport(event.widget)
        if viewport is None:
            return
        self._middle_scroll_origin = (event.y_root, viewport, viewport.yview()[0])
        viewport.configure(cursor="fleur")
        return "break"

    def middle_scroll_motion(self, event):
        if not self._middle_scroll_origin or event.widget.winfo_toplevel() != self:
            return
        start_y, viewport, start_top = self._middle_scroll_origin
        bounds = viewport.bbox("all")
        content_height = max(viewport.winfo_height(), bounds[3] - bounds[1] if bounds else 1)
        viewport.yview_moveto(start_top - (event.y_root - start_y) / max(1, content_height))
        return "break"

    def end_middle_scroll(self, event):
        if not self._middle_scroll_origin:
            return
        _, viewport, _ = self._middle_scroll_origin
        viewport.configure(cursor="")
        self._middle_scroll_origin = None
        return "break"

    def schedule_redraw(self):
        if self.redraw_job or self.chrome.is_resizing:
            return
        self.redraw_job = self.after(30, self.redraw)

    def context(self, gpu_choice, window_choice):
        chosen = gpu_choice.current()
        selected = list(self.devices)[chosen-1] if 0 < chosen <= len(self.devices) else None
        seconds = WINDOWS[window_choice.get()]
        now = self.frozen_at if self.paused else time.monotonic()
        available = self.available if self.paused or (self.latest_at and now-self.latest_at < 3) else set()
        return tuple(self.history), self.devices.copy(), self.colors.copy(), selected, seconds, now, frozenset(available)

    def redraw(self):
        if self.redraw_job:
            self.after_cancel(self.redraw_job)
        self.redraw_job = None
        if time.monotonic()-self._last_ambient > 1:
            for root in [self]+self.detached:
                root.ambient.schedule_paint()
            self._last_ambient=time.monotonic()
        if self.winfo_viewable() and not self.chrome.is_resizing:
            if self.active_tab == "replay":
                context = self.replay_context()
                for chart in self.replay_charts:
                    chart.render(*context)
            elif self.active_tab == "system":
                history=tuple(self.system_history)
                now=self.frozen_at if self.paused else time.monotonic()
                for panel in self.system_panels.values():
                    panel.render(history,300,now)
            elif self.active_tab == "overview":
                now = self.frozen_at if self.paused else time.monotonic()
                self.usage_overview.render(now, WINDOWS[self.window_choice.get()])
            elif self.active_tab == "live" and not any(chart._resize_origin for chart in self.charts):
                self.update_live_sidebar()
                context = self.context(self.gpu_choice, self.window_choice)
                for chart in self.charts:
                    chart.render(*context)
            elif self.active_tab == "resources":
                system_history=tuple(self.system_history)
                now=self.frozen_at if self.paused else time.monotonic()
                self.resource_overview.render(system_history,now)
                for kind,panel in self.live_system_panels.items():
                    if self.detail_expanded[kind] and panel.winfo_viewable():
                        panel.render(system_history,300,now)
                self.resource_heatmap.render(system_history,now)
        for window in self.detached:
            window.redraw_chart()
        if not self.chrome.is_resizing and getattr(self, "glass_popup", None):
            self.glass_popup.render(refresh_background=True)

    def open_window(self, chart):
        window = DetachedWindow(self, chart)
        self.detached.append(window)
        self.schedule_redraw()
        return window

    def open_export(self, charts=None, source=None):
        return ExportMenu(self, charts or self.charts, source or self.export_button)

    def focus_all(self, uuid):
        selected = set(self.charts[0].focus_set)
        if uuid in selected:
            selected.remove(uuid)
        else:
            selected.add(uuid)
        targets = self.all_charts() if self.global_gpu_settings.get() else self.charts
        for chart in targets:
            chart.focus_set = set(selected)
        self.update_legend_focus()
        self.redraw()

    def toggle_pause(self):
        self.paused = not self.paused
        self.frozen_at = time.monotonic() if self.paused else None
        self.sidebar.set_paused(self.paused)
        self.refresh_status()
        self.redraw()

    def accept(self, snapshot, error=None, save=True):
        selections={root:self.selected_uuid(root.gpu_choice) for root in [self]+self.detached}
        if error!=self.error:
            logging.getLogger('gpu_live_graphs').info('Driver status: %s',error or 'connected')
        self.error = error
        self.available = {reading.uuid for reading in snapshot.readings}
        self.history.append(snapshot)
        if save and snapshot.readings:
            try:
                self.apps_page.observe(snapshot)
            except (OSError, ValueError, sqlite3.Error) as exc:
                logging.getLogger('gpu_live_graphs').warning('App observation unavailable: %s', exc)
        if save and self.store:
            self.store.append(snapshot,error)
        if snapshot.readings:
            self.latest_at, self.latest_wall = snapshot.stamp, snapshot.wall_time
        for reading in snapshot.readings:
            if reading.uuid not in self.colors:
                logging.getLogger('gpu_live_graphs').info('GPU detected name=%s uuid=%s',reading.name,reading.uuid)
                self.colors[reading.uuid] = self.global_colors.get(reading.uuid,COLORS[len(self.colors)%len(COLORS)])
                self.legend_labels[reading.uuid] = tk.Button(self.legend, bg=BG, fg=self.colors[reading.uuid],
                                                             activebackground=BG, activeforeground=TEXT,
                                                             font=("Segoe UI", 10), cursor="hand2", relief="flat",
                                                             borderwidth=0, highlightthickness=0, padx=0, pady=0,
                                                             command=lambda uuid=reading.uuid: self.focus_all(uuid))
            self.devices[reading.uuid] = reading
        names = gpu_labels(self.devices)
        for uid, label in self.legend_labels.items():
            label.configure(text=gpu_location(self.devices[uid]))
        self.update_legend_focus()
        self.gpu_choice.configure(values=["All GPUs"] + list(names.values()))
        for root in [self]+self.detached:
            root.gpu_choice.configure(values=self.gpu_choice.cget('values'))
            uid=selections[root]
            root.gpu_choice.set(names[uid] if uid in names else 'All GPUs')
            self.apply_gpu_selection(root)
        sidebar_names = {
            uid: f"{name} · x{self.devices[uid].pcie_width}" if self.devices[uid].pcie_width else name
            for uid, name in names.items()
        }
        if self.sidebar.sync_gpus(sidebar_names, self.show_gpu):
            self.sidebar.show_gpu_details()
        if self.active_tab == "live":
            self.select_gpu_sidebar()
        self.layout_legend()
        if self.active_tab == "apps" and set(self.apps_page.gpu_values.values()) != set(self.devices):
            self.apps_page.refresh()

    def poll_history(self):
        if not self.store:
            return
        while True:
            try:
                kind,value=self.store.messages.get_nowait()
            except queue.Empty:
                break
            if kind=='loaded':
                # Restore old records without presenting their values as live.
                current=list(self.history)
                combined=sorted(value+current,key=lambda s:s.stamp)
                available=self.available.copy()
                latest_at,latest_wall,error=self.latest_at,self.latest_wall,self.error
                self.history.clear()
                latest={r.uuid:r for s in value for r in s.readings}
                if latest:
                    self.accept(Snapshot(0,0,tuple(latest.values())),save=False)
                self.history.clear()
                self.history.extend(combined)
                self.available=available
                self.latest_at,self.latest_wall,self.error=latest_at,latest_wall,error
                # Live readings win over restored metadata if the driver was faster.
                for snapshot in current:
                    for reading in snapshot.readings:
                        self.devices[reading.uuid]=reading
                self.restored_count=len(value)
            elif kind=='replay_loaded':
                self.replay_loading = False
                self.replay_track = ReplayTrack(value['records'], value.get('session'))
                self.configure_replay_source(value.get('error'))
            elif kind=='exported':
                self.notice=(time.monotonic()+20,'Saved stored history to '+value)
            elif kind=='error':
                self.storage_error=value
            elif kind=='recovered':
                self.storage_error=None

    def export_stored(self,uuid):
        if not self.store:
            raise ValueError('Stored history is not enabled in this demo/test instance.')
        if uuid not in self.devices:
            raise ValueError('Choose a GPU first.')
        destination=self.data_dir/'exports' if self.data_dir else user_path('exports')
        destination.mkdir(parents=True,exist_ok=True)
        path=destination/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'-saved-history.csv')
        self.store.export(path,uuid,gpu_labels(self.devices)[uuid])
        self.notice=(time.monotonic()+20,'Exporting retained history in the background...')
        self.refresh_status()
        return path

    def refresh_status(self):
        stale = self.latest_at is not None and time.monotonic()-self.latest_at >= 3
        system_stale = self.system_latest_at is not None and time.monotonic()-self.system_latest_at > 4
        if self.active_tab in ("resources", "system"):
            state = 'SYSTEM · PAUSED' if self.paused else ("SYSTEM · NO DATA" if self.system_latest_at is None else ("SYSTEM · STALE" if system_stale else "SYSTEM · LIVE"))
        else:
            state = ("REPLAY" if self.replay_track and self.replay_track.records else "REPLAY · NO DATA") if self.active_tab == "replay" else (
                "PAUSED" if self.paused else "NO DATA" if self.error else "RECONNECTING" if stale else "LIVE" if self.latest_at else "CONNECTING")
        self.live.configure(text=state, fg=COLORS[2] if self.active_tab in ("replay","resources","system") or self.paused or self.error or stale else COLORS[0])
        if self.active_tab in ("resources", "system"):
            status = 'System graphs are paused. Resume from the sidebar to continue.' if self.paused else ("System readings unavailable · " + (self.system_error or "Waiting for system sensors.")
                      if self.system_latest_at is None else
                      ("System readings are stale; waiting for refreshed samples." if system_stale else
                      "Live CPU, RAM and disk readings · physical disk I/O and volume capacity are distinct."))
        elif self.active_tab == "replay":
            status = self.replay_status.cget("text")
        elif self.notice and time.monotonic() < self.notice[0]:
            status = self.notice[1]
        elif self.paused:
            status = "Paused · graphs and pins are frozen. Resume to continue; the pause appears as a gap."
        elif self.error:
            status = self.error + " · Retrying automatically."
        elif stale:
            status = "Waiting for the NVIDIA driver. Old values are hidden until fresh readings arrive."
        else:
            stamp = datetime.fromtimestamp(self.latest_wall).strftime("%H:%M:%S") if self.latest_wall else "—"
            status = f"{len(self.available)} GPU(s) connected · Last update {stamp} · Up to 1 hour in graphs · 24 hours saved on disk (128 MB cap)."
        if self.storage_error or (self.store and self.store.error):
            status+=' · '+(self.storage_error or self.store.error)
        if self.preferences_error:
            status+=' · '+self.preferences_error
        self.status.configure(text=status)

    def tick(self):
        self.tick_job = None
        try:
            self.poll_history()
            if self.system_collector:
                while True:
                    try:
                        system_snapshot, system_error = self.system_collector.messages.get_nowait()
                    except queue.Empty:
                        break
                    self.system_error = system_error
                    if system_snapshot is not None and not self.paused:
                        self.accept_system(system_snapshot)
            while True:
                try:
                    snapshot, error = self.collector.messages.get_nowait()
                except queue.Empty:
                    break
                if not self.paused:
                    self.accept(snapshot, error)
            self.refresh_status()
            self.redraw()
        except Exception:
            self.report_callback_exception(*sys.exc_info())
        finally:
            if not self._closed:
                self.tick_job = self.after(500,self.tick)

    def report_callback_exception(self,exc_type,value,traceback):
        logging.getLogger('gpu_live_graphs').error('UI callback failed',exc_info=(exc_type,value,traceback))
        self.notice = (time.monotonic()+20,'A display error was logged; the dashboard will retry.')
        if hasattr(self,'status') and not self._closed:
            self.refresh_status()

    def save_images(self, charts, directory=None):
        images = [chart.export_image() for chart in charts]
        images = [image for image in images if image is not None]
        if not images:
            self.notice = (time.monotonic()+10, "Wait for the graph to render before saving.")
        else:
            columns = self.columns if len(images) == 4 else 1
            cell_width = max(image.width for image in images)
            cell_height = max(image.height for image in images)
            rows = (len(images)+columns-1)//columns
            output = Image.new("RGB", (columns*cell_width+(columns+1)*12, rows*cell_height+(rows+1)*12), BG)
            for index, image in enumerate(images):
                output.paste(image, (12+(index%columns)*(cell_width+12), 12+(index//columns)*(cell_height+12)))
            try:
                destination = Path(directory) if directory else user_path('captures')
                destination.mkdir(exist_ok=True)
                path = destination / (datetime.now().strftime("GPU-Graphs-%Y%m%d-%H%M%S-%f") + ".png")
                output.save(path)
                self.notice = (time.monotonic()+20, f"Saved graphs and pin details to {path}")
            except OSError as error:
                self.notice = (time.monotonic()+20, f"Could not save the image: {error}")
        self.refresh_status()

    def close(self):
        if self._closed:
            return
        self.save_preferences()
        if self.replay_job:
            self.after_cancel(self.replay_job)
            self.replay_job = None
        self._closed = True
        self.sidebar.hide_tip()
        self.ambient.close()
        logging.getLogger('gpu_live_graphs').info('Dashboard closing ui_stalls=%s max_ui_delay=%.3fs',self.ui_stalls,self.max_ui_delay)
        if self.render_pipeline:
            self.render_pipeline.close()
        if getattr(self, "glass_popup", None):
            self.glass_popup.close()
        if self.collector:
            self.collector.stop.set()
        if self.system_collector:
            self.system_collector.stop.set()
        for panel in getattr(self,"system_panels",{}).values():
            panel.close()
        for panel in getattr(self,"live_system_panels",{}).values():
            panel.close()
        if self.store:
            self.store.close()
        for window in self.detached[:]:
            window.close()
        if hasattr(self,"chrome"):
            self.chrome.detach()
        for job in self.tk.call("after", "info"):
            self.after_cancel(job)
        self.destroy()
        drain_resources()


def main():
    from diagnostics import configure_logging
    configure_logging()
    logging.getLogger('gpu_live_graphs').info('Application version %s',VERSION)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    if '--self-test' in sys.argv:
        from self_test import run
        index=sys.argv.index('--self-test')
        raise SystemExit(run(Path(sys.argv[index+1])))
    Dashboard().mainloop()

