"""Compact navigation for the dashboard workspace."""
import tkinter as tk

from PIL import Image, ImageDraw

from graph_scene import BG, COLORS, GRID, MUTED, PANEL, TEXT
from ui_resources import PhotoImage


def sidebar_icon(parent, kind, color):
    image = Image.new("RGBA", (54, 54))
    draw = ImageDraw.Draw(image)

    def line(points):
        draw.line([(x*3, y*3) for x, y in points], fill=color, width=4, joint="curve")

    def shape(draw_shape, box, **options):
        draw_shape(tuple(value*3 for value in box), outline=color, width=4, **options)

    if kind == "menu":
        for y in (4, 9, 14):
            line([(2, y), (16, y)])
    elif kind == "live":
        line([(2, 3), (2, 15), (16, 15)])
        line([(4, 11), (7, 7), (10, 9), (15, 4)])
    elif kind == "replay":
        shape(draw.ellipse, (3, 2, 16, 15))
        line([(9, 5), (9, 9), (13, 10)])
        line([(2, 10), (2, 15), (6, 15)])
    elif kind == "resources":
        draw.arc((6, 9, 48, 51), start=180, end=360, fill=color, width=4)
        line([(2, 10), (2, 14), (16, 14), (16, 10)])
        line([(9, 11), (12, 6)])
    elif kind == "system":
        shape(draw.rounded_rectangle, (2, 3, 16, 13), radius=5)
        line([(9, 13), (9, 16)])
        line([(6, 16), (12, 16)])
    elif kind == "apps":
        for x in (2, 10):
            for y in (2, 10):
                shape(draw.rectangle, (x, y, x+5, y+5))
    elif kind == "controls":
        for y, x in ((4, 6), (9, 12), (14, 8)):
            line([(2, y), (16, y)])
            line([(x, y-2), (x, y+2)])
    elif kind == "export":
        line([(3, 10), (3, 16), (15, 16), (15, 10)])
        line([(9, 2), (9, 12)])
        line([(5, 8), (9, 12), (13, 8)])
    elif kind == "pause":
        for x in (6, 12):
            line([(x, 3), (x, 15)])
    elif kind == "resume":
        line([(6, 3), (15, 9), (6, 15), (6, 3)])
    elif kind == "settings":
        shape(draw.ellipse, (3, 3, 15, 15))
        shape(draw.ellipse, (7, 7, 11, 11))
        for start, end in (((9, 1), (9, 3)), ((9, 15), (9, 17)),
                           ((1, 9), (3, 9)), ((15, 9), (17, 9)),
                           ((3, 3), (5, 5)), ((13, 13), (15, 15)),
                           ((3, 15), (5, 13)), ((13, 5), (15, 3))):
            line([start, end])
    return PhotoImage(image.resize((18, 18), Image.Resampling.LANCZOS), master=parent)


class Sidebar(tk.Frame):
    def __init__(self, parent, window):
        super().__init__(parent, bg=BG, width=45)
        self._ambient_exempt = True
        self.pack_propagate(False)
        self.window = window
        self.expanded = False
        self.selected = None
        self.buttons = {}
        self.labels = {}
        self.icons = {}
        self.tip = tk.Label(window, bg=PANEL, fg=TEXT, font=("Segoe UI", 9), padx=8, pady=4)
        self.tip._ambient_exempt = True
        self.tip_job = None
        self.add("menu", "Expand menu", self.toggle)
        self.separator()

    def separator(self):
        tk.Frame(self, bg=GRID, height=1).pack(fill="x", padx=6, pady=6)

    def add(self, key, label, command):
        row = tk.Frame(self, bg=BG, height=34)
        row.pack(fill="x", padx=3, pady=1)
        row.pack_propagate(False)
        control = tk.Button(row, command=command, bg=BG, fg=TEXT,
                            font=("Segoe UI", 10), activebackground=GRID, activeforeground=TEXT,
                            relief="flat", borderwidth=0, highlightthickness=1,
                            highlightbackground=BG, highlightcolor=COLORS[0],
                            padx=5, pady=6, cursor="hand2", takefocus=True)
        self.buttons[key] = control
        self.labels[key] = label
        self.icons[key] = {
            state: sidebar_icon(control, key, color)
            for state, color in (("normal", MUTED), ("active", COLORS[0]))
        }
        control.pack(fill="both", expand=True)
        control.bind("<Enter>", lambda _: self.queue_tip(key), add="+")
        control.bind("<FocusIn>", lambda _: self.queue_tip(key), add="+")
        for event in ("<Leave>", "<FocusOut>", "<ButtonPress-1>"):
            control.bind(event, self.hide_tip, add="+")
        self.style(key)
        return control

    def style(self, key):
        selected = key == self.selected
        background = "#263641" if selected else BG
        self.buttons[key].configure(
            text=self.labels[key], image=self.icons[key]["active" if selected else "normal"],
            compound="left" if self.expanded else "none", anchor="w" if self.expanded else "center",
            bg=background, highlightbackground=background)

    def select(self, key):
        previous, self.selected = self.selected, key
        if previous:
            self.style(previous)
        self.style(key)

    def toggle(self):
        self.hide_tip()
        self.expanded = not self.expanded
        self.configure(width=164 if self.expanded else 45)
        self.labels["menu"] = "Collapse menu" if self.expanded else "Expand menu"
        for key in self.buttons:
            self.style(key)

    def set_paused(self, paused):
        label = "Resume" if paused else "Pause"
        if label == self.labels["pause"]:
            return
        self.labels["pause"] = label
        kind = "resume" if paused else "pause"
        self.icons["pause"]["normal"] = sidebar_icon(self.buttons["pause"], kind, MUTED)
        self.style("pause")

    def queue_tip(self, key):
        self.hide_tip()
        if not self.expanded:
            self.tip_job = self.after(320, lambda: self.show_tip(key))

    def show_tip(self, key):
        self.tip_job = None
        control = self.buttons[key]
        self.tip.configure(text=self.labels[key])
        self.tip.place(x=self.winfo_rootx()-self.window.winfo_rootx()+self.winfo_width()+4,
                       y=control.winfo_rooty()-self.window.winfo_rooty()+control.winfo_height()//2,
                       anchor="w")
        self.tip.lift()

    def hide_tip(self, _event=None):
        if self.tip_job is not None:
            self.after_cancel(self.tip_job)
            self.tip_job = None
        self.tip.place_forget()
