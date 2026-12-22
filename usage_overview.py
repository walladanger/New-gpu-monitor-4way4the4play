"""Combined live capacity and utilization for the selected GPUs and host."""
import tkinter as tk

from gpu_data import gpu_labels
from graph_scene import BG, COLORS, GRID, MUTED, PANEL, TEXT
from system_data import SystemSnapshot
from system_graph import render_system_graph
from ui_resources import PhotoImage, preview_canvas_resize


METRICS = {
    "cpu:total": "CPU total",
    "gpu:average": "GPU avg. load",
    "vram:percent": "VRAM used",
    "ram:used_pct": "System RAM",
}
TRACE_COLORS = dict(zip(METRICS, (COLORS[1], COLORS[0], COLORS[2], "#cc9bff")))


def gpu_totals(snapshot, selected):
    """Return mean utilization and summed VRAM for one simultaneous sample."""
    readings = [reading for reading in snapshot.readings if reading.uuid in selected]
    if not readings or len(readings) != len(selected):
        return None, None, None

    def total(attribute):
        values = [getattr(reading, attribute) for reading in readings]
        return sum(values) if None not in values else None

    utilization = total("utilization")
    return (utilization / len(readings) if utilization is not None else None,
            total("memory"), total("capacity"))


def percent(used, capacity):
    return min(100, used / capacity * 100) if used is not None and capacity else None


def usage_history(gpu_history, system_history, selected, left, right):
    samples = []
    for snapshot in gpu_history:
        if left <= snapshot.stamp <= right:
            average, used, capacity = gpu_totals(snapshot, selected)
            samples.append(SystemSnapshot(snapshot.stamp, snapshot.wall_time, {
                "gpu:average": average, "vram:percent": percent(used, capacity),
            }))
    for snapshot in system_history:
        if left <= snapshot.stamp <= right:
            samples.append(SystemSnapshot(snapshot.stamp, snapshot.wall_time, {
                "cpu:total": snapshot.values.get("cpu:total"),
                "ram:used_pct": snapshot.values.get("ram:used_pct"),
            }))
    return sorted(samples, key=lambda snapshot: snapshot.stamp)


class UsageOverview(tk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent, bg=BG)
        self.controller = controller
        self.selected = None
        self.photo = None
        self.columns = 0
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=8, pady=(8, 6))
        tk.Label(header, text="Combined usage", bg=BG, fg=TEXT,
                 font=("Segoe UI", 14, "bold")).pack(side="left")
        self.gpu_button = tk.Menubutton(header, text="GPUs", bg=PANEL, fg=TEXT,
                                        activebackground=GRID, activeforeground=TEXT,
                                        padx=7, pady=4, relief="flat", indicatoron=True)
        self.gpu_button.pack(side="right")
        self.gpu_menu = tk.Menu(self.gpu_button, tearoff=False, postcommand=self.build_gpu_menu)
        self.gpu_button.configure(menu=self.gpu_menu)
        self.summary = tk.Frame(self, bg=BG)
        self.summary.pack(fill="x", padx=4)
        self.tiles, self.values = {}, {}
        for key, title in METRICS.items():
            tile = self.tiles[key] = tk.Frame(self.summary, bg=PANEL, highlightthickness=1,
                                                highlightbackground=GRID)
            tk.Label(tile, text=title, bg=PANEL, fg=TRACE_COLORS[key],
                     font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=6, pady=(4, 0))
            self.values[key] = tk.Label(tile, text="—", bg=PANEL, fg=TEXT,
                                         font=("Segoe UI", 10), anchor="w", justify="left")
            self.values[key].pack(fill="x", padx=6, pady=(0, 4))
        self.summary.bind("<Configure>", self.place_tiles)
        self.canvas = tk.Canvas(self, bg=PANEL, highlightthickness=1, highlightbackground=GRID)
        self.canvas.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.image = self.canvas.create_image(0, 0, anchor="nw")
        self.canvas.bind("<Configure>", self.canvas_resized)
        self.status = tk.Label(self, bg=BG, fg=MUTED, font=("Segoe UI", 9), anchor="w")
        self.status.pack(fill="x", padx=8, pady=(4, 0))

    def place_tiles(self, event):
        columns = 4 if event.width >= 610 else 2
        if columns == self.columns:
            return
        self.columns = columns
        for index in range(4):
            self.summary.columnconfigure(index, weight=int(index < columns), uniform="tiles")
        for index, tile in enumerate(self.tiles.values()):
            tile.grid(row=index//columns, column=index%columns, sticky="nsew", padx=4, pady=2)

    def canvas_resized(self, event):
        preview_canvas_resize(self.canvas, self.image, event.width, event.height)
        self.controller.schedule_redraw()

    def selected_gpus(self):
        devices = set(self.controller.devices)
        return devices if self.selected is None else self.selected & devices

    def build_gpu_menu(self):
        self.gpu_menu.delete(0, "end")
        selected = self.selected_gpus()
        self.gpu_menu.add_command(label=("✓  " if self.selected is None else "    ") + "All GPUs",
                                  command=lambda: self.set_gpus(None))
        names = gpu_labels(self.controller.devices)
        if names:
            self.gpu_menu.add_separator()
        for uid, label in names.items():
            marker = "✓  " if uid in selected else "    "
            self.gpu_menu.add_command(label=marker + label,
                                      command=lambda key=uid: self.set_gpus(selected ^ {key}))

    def set_gpus(self, selected):
        self.selected = selected
        self.controller.schedule_redraw()

    def render(self, now, seconds):
        app = self.controller
        selected = self.selected_gpus()
        self.gpu_button.configure(text=f"GPUs ({len(selected)})")
        gpu = app.history[-1] if app.history else None
        host = app.system_history[-1] if app.system_history else None
        average, used, capacity = gpu_totals(gpu, selected) if gpu and 0 <= now-gpu.stamp < 3 else (None, None, None)
        system = host.values if host and 0 <= now-host.stamp < 4 else {}
        if capacity is None and selected:
            capacities = [app.devices[uid].capacity for uid in selected]
            capacity = sum(capacities) if None not in capacities else None
        self.values["cpu:total"].configure(text=self.format_percent(system.get("cpu:total")))
        self.values["gpu:average"].configure(text=self.format_percent(average))
        self.values["vram:percent"].configure(text=self.format_capacity(used, capacity))
        self.values["ram:used_pct"].configure(text=self.format_capacity(system.get("ram:used"), system.get("ram:total")))
        state = "Paused · " if app.paused else ""
        self.status.configure(text=f"{state}{app.window_choice.get()} · 0–100%")
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(width, height) < 100:
            return
        history = usage_history(app.history, app.system_history, selected, now-seconds, now)
        args = ("combined_percent", width, height, history, tuple(METRICS), TRACE_COLORS, {}, now, seconds)

        def apply(picture):
            if picture.size != (self.canvas.winfo_width(), self.canvas.winfo_height()):
                return False
            self.photo = PhotoImage(picture, master=self.canvas)
            self.canvas.itemconfigure(self.image, image=self.photo)
            self.canvas.backdrop_image = picture
            self.canvas._resize_preview = None

        if app.async_render:
            presentation = (width, height, frozenset(selected), seconds)
            key = (presentation, gpu.stamp if gpu else None, host.stamp if host else None, round(now, 1))
            app.queue_frame(self, key, presentation, args, {}, apply, draw=render_system_graph)
        else:
            apply(render_system_graph(*args))

    @staticmethod
    def format_percent(value):
        return "—" if value is None else f"{value:.1f}%"

    @staticmethod
    def format_capacity(used, total):
        if total is None:
            return "—" if used is None else f"{used:.1f} GiB"
        value = "—" if used is None else f"{used:.1f}"
        capacity = f"{total:.1f}".removesuffix(".0")
        return f"{value} / {capacity} GiB"
