# New-gpu-monitor-4way4the4play 0.8.0

Current source builds also include an **Apps** tab for saved EXE launch profiles and UUID-based GPU selection. See [Apps setup, observations, and limits](GPU-APPS.md). The published 0.8.0 preview does not include this tab.

Current source builds also include an **Apps** tab for saved EXE launch profiles and UUID-based GPU selection. See [Apps setup, observations, and limits](GPU-APPS.md). The published 0.8.0 preview does not include this tab.

Four live NVIDIA graphs: GPU usage, VRAM, temperature and board power. Written in Python, with Tkinter windows and Pillow graph rendering.

## Start

Use the [Windows installer or portable package](../INSTALL.md) to run without Python installed. For source use, extract the entire folder and double-click **Start.cmd**, or **Launch.pyw** if Python handles .pyw files. Close older builds before updating. Recorded history and preferences now survive restart.

Requirements: Windows 10/11, Python 3.11+ with tkinter, Pillow 12.x, and an NVIDIA driver with nvidia-smi. Python 3.14 and Pillow 12.3 are already available on the development machine. No administrator access, CUDA Toolkit, API key or network connection is needed to run it.

On another machine, install Pillow with `python -m pip install -r requirements.txt` if needed.

## Frameless appearance

The main app and detached graph windows use custom minimize, maximize/restore and close buttons. Drag the slim area beside them to move the window, or double-click it to maximize or restore. All eight window edges and corners resize. Maximizing fits the monitor work area.

A very low-contrast horizontal gradient drifts across the app and its panels on an approximately two-minute cycle. Highlights are limited to four or five RGB levels above the existing background. The gradient shares a window-wide position, so its lighting stays aligned across the panels. It uses the existing redraw loop and respects Windows' client-area animation preference. Graph readings, pin coordinates and GPU color choices are independent of this animation.

## Four panels, responsive layout

The four live GPU graphs fill the workspace. A wide workspace uses a 2 × 2 grid. Below approximately 980 pixels, the graphs stack vertically and scroll as needed. Expand the left sidebar to see its labels. Gauges and the time occupancy heatmap are under **Resources**. **System graphs**, **Replay**, and **GPU apps** each have their own sidebar entry.

## GPU names and live readings

Each graph label shows the card model, its PCIe address, the current link width and the latest reading. Two RTX 3090s can share the same width and still have distinct addresses. The driver GPU index appears when the PCIe address is unavailable. Stable NVIDIA UUIDs identify cards internally.

- Each GPU label matches the color of its trace. Click the label to highlight the trace and open its quick menu.
- **Global GPU settings** is checked by default: color, line style, transparency, and focus affect that GPU in all main and detached data windows. Uncheck it for edits confined to the clicked window. Rechecking restores the shared appearance.
- Click the same name again to restore all lines; its options still open.
- Click a name in **Monitor controls** to focus that GPU across all four main panels. The same page contains the global GPU checkbox, GPU filter, history range and status.
- Use the GPU dropdown to show just one card instead of emphasizing it.

## Lock on to actual data

Left-click close to a plotted line to select the nearest actual recorded sample. The app does not invent a value between samples. A lettered marker and vertical guide track the selected timestamp as the live graph scrolls.

The frosted inspector shows the selected card's name, local timestamp to milliseconds, and all four measurements from that same driver query. Its values retain the precision supplied by the driver. VRAM uses GiB, converted from MiB; the regular live headers remain rounded for readability.

Pin several points in one graph to compare them. Each has its own letter and recorded values. The comparison section shows changes in all four metrics and elapsed time from the first pin to the most recently added pin. Load changes use percentage points (pp). When comparing different cards, each row identifies the card.

Right-click a marker or its inspector row to remove that individual pin. Pins otherwise remain attached to their samples until they scroll outside that window's selected history range. Pausing freezes the timeline and pins. A hidden card's pins return when you select All GPUs, provided their timestamps are still in range.

The inspector opens beside the graph when space allows. Drag its heading across the dashboard to reposition it. Roll the wheel inside it to scroll through samples and comparisons. Over a GPU graph, the wheel zooms and Shift+wheel scrolls the page. On the System tab the wheel scrolls directly over the CPU, RAM and storage graphs. Hold the middle button and drag vertically to scroll either page.

The inspector is semi-transparent with a Gaussian blur of the actual live graph pixels underneath. It is rendered from the application's own chart scene; no desktop capture or access to other windows is involved.

## Separate graph windows

Each main panel has a small **square-and-arrow icon** in its top-right corner. The icon is 25% smaller than the initial icon design, with its click area retained. The new window contains a live copy, leaving all four original panels in place. It shares the existing sampler and recorded history, while its GPU selection, history range, clock mode, zoom and pins are independent. GPU appearance and focus follow the dashboard's global checkbox. Existing view settings and pins are initially copied. Closing it leaves the main dashboard running. Pause/resume applies to all windows.

## Quick menu and control styling

The Show and History selectors are custom dark, rounded controls. Their choice lists and GPU quick menus use the same dark translucent styling and background blur as the pin inspector. Choice lists and menus use a 50% black tint over the blurred application content. Click elsewhere or press Escape to dismiss a menu.

A GPU label opens settings for that card. The menu shows where changes apply.

- Type or paste a color into the hex field. It accepts #RRGGBB or #RGB, with the leading # optional. Valid complete codes preview immediately; Enter confirms the normalized code. Invalid or partial input leaves the last valid graph color intact.
- Drag the color slider to change its hue; the hex field stays synchronized.
- Drag **Transparency** from opaque (0%) to invisible (100%). This fades the line and shading, leaving the grid and axis labels intact. An invisible trace has no clickable line target; its name remains available to restore visibility.
- Choose a style using its preview tile. Crosshatch adds intersecting diagonals. Shared load colors the trace from light blue through amber to red using the lower of this GPU's utilization and the busiest other GPU's utilization in the same sample. If either reading is missing, the trace uses its configured GPU color. The plotted height still shows the selected metric.

Drag a menu heading or its grip to move it. Closing the menu keeps the chosen appearance. Click the same GPU label again to toggle its highlight.

## Zoom and timeline navigation

Roll the mouse wheel over a graph to zoom its time axis in or out around the pointer. The small corner plus/minus buttons provide the same control. Click the zoom multiplier, such as 2.0x, to reset to the full selected History range. Maximum zoom retains a two-second time span; it cannot create finer measurements than the recorded samples.

A slim, arrowless horizontal timeline scrollbar appears only while that graph is zoomed in. Drag it to pan within the selected History range. Resetting zoom removes it. Historical axis labels initially show their age relative to the live timeline. Press the small **circled clock** in a graph header to show actual local times such as **10:32 AM** instead. It toggles only that window, preserves zoom/pan, and is saved across restart. Short ranges include seconds or milliseconds; ranges crossing midnight include dates. Pin inspectors retain precise sample timestamps in either mode.

History choices are **30 seconds; 1, 2, 5, 10, 15, 30, or 45 minutes; and 1 hour**. This controls the visible base range; it does not change the one-second sensor sampling interval.

The main page's matching vertical scrollbar appears only when the four panels overflow the window, such as in a narrow stacked layout. Shift+wheel scrolls that page instead of zooming a graph. Wheel events inside the pin inspector scroll its details.

Pins remain recorded while you zoom or pan, and return when their timestamps are visible again. They expire when time carries them outside the selected base History range. The live headers continue to show the latest readings while you inspect older graph data.

## CSV and PDF

Open **Export graphs** in the sidebar, choose a data window and GPU, then select CSV or PDF. Detached graphs have their own Export menu. Files are saved in the `exports` folder in `%LOCALAPPDATA%\GPU Live Graphs`. **Monitor controls** reports the saved filename. CSV includes local and UTC timestamps, GPU identity, all four measurements, original MiB values and capacity/power limits. Unavailable readings are blank, and measured zero remains zero.

PDF contains a graph and summary followed by tables of every actual sample in that selected GPU's visible time range. It is a rendered visual report; use CSV for machine-readable values. Neither export invents intermediate samples or includes a different GPU's readings.

## Save an image for annotations

Open **Export → Save all graphs as PNG** to capture all four graphs, including names, live values and visible pin details, in the `captures` folder in `%LOCALAPPDATA%\GPU Live Graphs`. It follows the current grid/vertical arrangement. In a separate graph window, use **Export → Save graph as PNG**. The status bar reports the saved filename. This provides an alternative to taking a screen grab.

## Source of the readings

This is an independent desktop companion inspired by [Scott Hanselman's GPU Taskman](https://github.com/shanselman/gputaskman). It does not read GPU Taskman or include its code. Measurements come directly from NVIDIA's driver via nvidia-smi once per second, in one shared background sampler regardless of how many windows are open.

This version provides NVIDIA device-level graphs. GPU Taskman's process/model inspector, AMD support and KV-cache analysis are not integrated. Power is GPU board power, not wall-socket power. Timestamps describe the completed driver query; different sensors may have their own measurement intervals.

Unsupported readings display as unavailable, never as a measured zero. Driver errors trigger retries and visible status messages. Missing readings and paused intervals appear as gaps. Up to 4,000 recent samples support the 1-hour graph view. A background SQLite archive retains up to 24 hours within a 128 MB database cap; the cap excludes exports, captures, logs, and the temporary transaction journal. Restored readings are historical, not live values. Use Export → Saved history CSV for older retained rows.

## Validation and troubleshooting

### 0.4.1 resize and stability fix

The 0.4.0 resize regression was reproduced through Windows' actual pointer target: all four edges and four corners were treated as client content, so the native resize hook did not receive the intended input. The regression test now locates the real widget under each edge/corner and verifies that dragging it changes the window dimensions. Header maximize/minimize controls are tested through their button commands.

The native window-procedure hook was removed. Fast drags also commit their final position on mouse release, and switching to a vertical layout clears the old grid-column sizing so each panel fills the available width. A redraw exception now logs the error and schedules another refresh rather than permanently stopping live updates. The previously reported abrupt exit did not reproduce in a 100-cycle resize/maximize/reopen stress test; local logging is included to capture further failures.

Version 0.6.0 adds one timestamped session log and a native-fault sibling per launch, starting before Tk/Pillow imports. Use **Settings** to choose a full folder path such as `D:\DEBUGGING LOGS`, browse, open the current log, or open the chosen folder. The default uses that D: folder when the drive exists, otherwise `%LOCALAPPDATA%\GPU Live Graphs\logs`. Unavailable destinations fall back to local logs.

Saving a different destination copies the current session immediately and again at normal shutdown; the next launch writes there from startup. A hard kill after changing folders may leave the newest events only in the original live file. Each session text log rotates at 10 MB with two backups; old sessions are retained. Logs include startup phases, GPU detection, graph/name clicks, pin outcomes, slow renders, UI delays and exceptions. They stay on your computer.

The three reproduced click failures are repaired: refreshes keep GPU buttons mapped, Pillow drawing runs off the Tk input thread with bounded pending frames, and visible segments accept clicks between recorded vertices. Selected values always come from real samples. Further long workload and mixed-DPI qualification remains open.

Run `python -m unittest discover -s tests -v` from this folder. Tests cover naming, recorded-sample selection, missing counters, pin lifetime, comparisons, blur compositing, focus buttons, responsive layout, separate windows, pause and image generation.

For console errors, run `python gpu_live_graphs.py`. For driver availability, run `nvidia-smi`.

## Saved preferences and data

Global/local scope, colors, styles, transparency, clock/relative labels, emphasis, filters, history range, zoom, always-on-top, window positions, and up to 12 open detached views are saved every five seconds and on normal exit. GPU selection uses UUIDs. Positions are clamped to available monitors. Pins are not restored across sessions.

Data is stored in `%LOCALAPPDATA%\GPU Live Graphs`: `history.sqlite3`, `preferences.json`, `diagnostic-settings.json`, `exports`, and `captures`. Session logs use the separately selected destination. Uninstall retains user data. Invalid preferences are backed up before replacement; newer schemas are preserved rather than overwritten. Archive corruption or I/O errors leave monitoring usable in memory and are reported in the status/logs.


## CPU, RAM and storage

Version 0.8.0 adds configurable circular gauges and expandable detail/heatmap panels beneath the GPU rack, plus a separate System tab. Read the [system resource guide](SYSTEM-RESOURCES.md) for controls, saved settings, units and current history/export limits.
