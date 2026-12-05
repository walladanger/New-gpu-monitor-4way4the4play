<div align="center">

![New-gpu-monitor-4way4the4play — see the workload, inspect the moment](docs/images/banner.svg)

**Four live graphs. Every NVIDIA card. The details behind each spike.**

![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011-70A9FF?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%2B-37DFD0?style=flat-square)
![Version](https://img.shields.io/badge/App-0.8.0-FFBD69?style=flat-square)
![Telemetry](https://img.shields.io/badge/Telemetry-NVIDIA%20nvidia--smi-9CE583?style=flat-square)
[![Windows checks](https://github.com/walladanger/New-gpu-monitor-4way4the4play/actions/workflows/windows-checks.yml/badge.svg)](https://github.com/walladanger/New-gpu-monitor-4way4the4play/actions/workflows/windows-checks.yml)

[Get started](#get-started) · [Feature tour](#feature-tour) · [Apps and GPU launch](docs/GPU-APPS.md) · [User guide](docs/USER-GUIDE.md) · [Roadmap](ROADMAP.md)

</div>

New-gpu-monitor-4way4the4play is a focused Windows desktop monitor for **GPU utilization, VRAM, core temperature, and board power**. Compare cards at a glance, zoom into a workload, and pin recorded samples to see how the measurements changed together.

Built in **Python**, with **Tkinter** desktop windows and **Pillow** graph rendering. Live monitoring is read-only; the Apps tab can launch saved programs. The app does not change clocks, fans, or power limits.

![Four-panel dashboard with three named GPUs and clearly labeled demo data](docs/images/01-dashboard.png)

> **Screenshot data:** These are captures of the real application populated with synthetic readings for a reproducible feature tour. They are not benchmarks or live measurements from a particular PC. Normal operation reads your NVIDIA driver through `nvidia-smi`.

## Replay tab · introduced in 0.7.0

The dedicated **Replay** tab was added in [PR #2](https://github.com/walladanger/New-gpu-monitor-4way4the4play/pull/2). It loads the last retained completed SQLite session (or explicitly snapshots the current session) and replays actual NVIDIA samples at their original intervals, with scrubbing, 0.25×–4× speed, and an exact stop at the last recorded sample. The Live dashboard keeps collecting independently. See [Replay data-fidelity notes](docs/REPLAY.md).

**Included in the 0.8.0 preview**. The earlier 0.6.0 installer remains Live-only.

## Apps tab · current source build

Save local EXE launch profiles with a physical NVIDIA GPU UUID, then launch with that UUID in `CUDA_VISIBLE_DEVICES`. The tab shows managed, external, exited, and failed launch states plus known/unknown minutes of 24-hour process and device observations. It labels GPU usage as device-wide and treats per-app usage and token/image counts as unavailable. A running app is not moved to another card. This work is in source; the published 0.8.0 preview predates it. See [setup and limits](docs/GPU-APPS.md).

## At a glance

| 🟩 See the system | 🟦 Inspect the moment | 🟧 Make it your own |
| --- | --- | --- |
| Four measurement panels | Pin several recorded samples | Global or per-panel GPU emphasis |
| One trace per detected GPU | Cross-reference all four metrics | Hex colors, hue and transparency sliders |
| Clear names for duplicate cards | Compare changes and elapsed time | Five line and shading styles |
| Wide grid or vertical stack | Wheel zoom with timeline panning | Independent graph windows |
| Stale and driver-error status | CSV, PDF, and graph PNG exports | Frameless window and subtle light drift |

## Get started

### Windows installer or portable app

Download the **[0.8.0 preview](https://github.com/walladanger/New-gpu-monitor-4way4the4play/releases/tag/v0.8.0)**. Run `GPU-Live-Graphs-0.8.0-Setup.exe`, or extract the entire Windows-x64 ZIP and launch `GPU-Live-Graphs.exe`. **Python does not need to be installed.** The NVIDIA driver is still required. Builds are currently unsigned.

That published preview uses the former app name. New builds from this source use `New-gpu-monitor-4way4the4play-0.8.0-Setup.exe` and `New-gpu-monitor-4way4the4play.exe`.

The installer creates a Start menu shortcut, offers a desktop shortcut, and supports Windows Installed Apps removal. It installs for the current user. [Installation and verification details](INSTALL.md).

### Run from source

**Requirements:** Windows 10/11, Python 3.11+ with Tkinter, Pillow 12.x, psutil 7.x, and an NVIDIA driver providing `nvidia-smi`. No CUDA Toolkit, API key, GPU Taskman installation, or cloud service is required.

1. [Download the source ZIP](https://github.com/walladanger/New-gpu-monitor-4way4the4play/archive/refs/heads/main.zip) and extract the entire folder, or clone this repository.
2. Install the dependency once:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Double-click **[Start.cmd](Start.cmd)** to launch without a console window.

For console diagnostics, run `python gpu_live_graphs.py`. Close older running builds before switching versions. The source and installed versions use the same per-user data folder, so saved preferences and recorded history survive an upgrade.

## Feature tour

### 01 · Four panels, one workload

| Panel | Measurement | Unit |
| --- | --- | --- |
| GPU usage | Device utilization reported by the driver | % |
| VRAM used | Used device memory, converted from MiB | GiB |
| Temperature | GPU core temperature | °C |
| Board power | GPU board power, not total PC wall power | W |

Select one GPU or show all of them. Choose **30 seconds; 1, 2, 5, 10, 15, 30, or 45 minutes; or 1 hour** of history. One shared sampler supplies the main dashboard and all detached windows.

Graph labels show the GPU model, PCIe address and current link width, for example **RTX 3090 · 01:00.0 ×8**. The address distinguishes matching GPUs. When PCIe details are unavailable, the driver index identifies the card. UUIDs identify cards internally.

### 02 · Click a name. Follow that GPU.

![Selected GPU name, editable color field, hue slider, and five visual line options](docs/images/02-line-options.png)

Click a GPU name **inside a panel** to add or remove it from the highlighted set. You can highlight **several GPUs simultaneously**. All GPU traces and value labels retain their assigned colors; only non-highlighted traces are slightly dimmed (not turned gray). **Global GPU settings is on by default**: highlighting and appearance propagate across the main, detached and Replay panels. Uncheck it to edit only the clicked window. Its frosted menu contains:

- **Color input:** type `#RRGGBB` or `#RGB`; valid complete colors preview immediately.
- **Hue slider:** change the color visually.
- **Transparency slider:** fade that GPU's line and shading from opaque to invisible, keeping grid labels readable.
- **Five visual styles:** Line, Filled, Gradient, Dashed, and Hatched.

Click a highlighted name again to remove that GPU from the highlighted set, or remove all highlights to restore equal emphasis. **Monitor controls** in the sidebar contains the GPU and history filters and a legend for focusing a GPU across all four main panels. GPU colors and multi-selection are saved with preferences.

### 03 · Pin the moment. Compare the details.

![Separate board-power window with two pinned samples and four-metric comparison](docs/images/03-pinned-samples.png)

**Left-click near a line** to pin the nearest actual recorded sample. A lettered marker identifies its timestamp. The inspector cross-references load, VRAM, temperature, and power from that same recorded query.

Add more pins to compare changes and elapsed time. **Right-click a marker or inspector row** to release that pin. Pins expire when they leave the selected base history range; pausing freezes the timeline. Zooming does not fabricate finer samples.

The inspector uses a dark translucent surface with a blur of the graph beneath it. Drag its header to move it, and scroll inside when its contents overflow.

### 04 · Zoom without losing the timeline

![Three-times zoom with shorter time spans and thin horizontal timeline scrollbars](docs/images/04-zoomed-history.png)

Use the **mouse wheel over a graph** for zoom centered around the pointer. Corner **+ / −** buttons provide incremental control; click the zoom multiplier to reset.

The slim horizontal scrollbar appears **only while zoomed**. Drag it to inspect earlier data within the selected history range. **Shift + wheel** scrolls the dashboard page. Values above a graph continue to show the latest sample while you inspect older graph data.

The small **circled clock button** switches that window between relative ages and aligned local times such as **10:32 AM**. Zoom and pan stay in place; short ranges show seconds or milliseconds, and midnight crossings include dates.

Choose **Line ▾ → Time-at-load heatmap** in any graph to see how long each GPU spent in each utilization, VRAM, temperature, or power band. All GPU lanes in the panel share the same value scale. Yellow marks brief occupancy and purple marks sustained occupancy within a time column. Hover for the value band, estimated duration, coverage, and time range. The estimate holds each reading until the next sample when the gap is at most 2.5 seconds. The gray coverage strip shows which portions of the timeline have data. Enlarge or detach a graph for finer bands, or zoom into a short workload for finer time columns. Live, Replay, and detached graphs remember their own view selections.

![Clock-time axis and expanded frosted History choices](docs/images/07-clock-history.png)

### 05 · Four panels, even when space gets narrow

<p align="center">
<img src="docs/images/05-vertical-layout.png" alt="Narrow dashboard with full-width stacked panels" width="46%" />
<img src="docs/images/06-vertical-lower-panels.png" alt="The same narrow dashboard scrolled down to temperature and board power" width="46%" />
</p>

The four graphs fill the **Live graphs** workspace. Below approximately 980 pixels of available workspace width they stack vertically. Use the left sidebar to switch to Replay, Resources, System graphs or GPU apps. Expand it to see labels, or collapse it to icons.

Drag edges or corners to resize. Use the custom maximize button or double-click the heading to maximize/restore. Drag the heading to move the window. A subtle horizontal gradient drifts slowly through the app and respects Windows' client-area animation preference.

### 06 · Give a graph its own window

Click a panel's small **square-and-arrow icon**. A live copy opens separately while the original four panels stay in place.

The new window initially copies the view and pins, then keeps independent GPU selection, history range, clock/relative labels, zoom, and pins. Colors, styles, transparency, and focus follow the global checkbox; uncheck it for local edits. All windows share the sampler and pause state. Closing a detached window leaves the dashboard running.

### 07 · Take the evidence with you

| Export | Where | Result |
| --- | --- | --- |
| CSV | Sidebar → Export graphs → panel and GPU | Recorded rows in the visible range, timestamps, identity, and all four metrics |
| PDF | Same Export menu | Graph, summary, and sample tables |
| PNG | Export → Save all graphs as PNG | Four graphs with visible values and pin details, ready for annotations |

CSV/PDF files go into `%LOCALAPPDATA%\GPU Live Graphs\exports`; graph images go into that data folder's `captures` subfolder. Unsupported values stay missing rather than becoming false zeroes. Detached windows can export their own graph.

### 08 · Pick up where you left off

**History:** a background SQLite writer retains up to 24 hours, within a 128 MB database cap. Up to 4,000 recent samples are restored for the interactive 1-hour view. Older retained rows can be exported through **Export → Saved history CSV**, for the selected GPU. Restored readings are not labeled as current live values. Paused periods remain gaps.

**Preferences:** the global checkbox, colors, line styles, transparency, clock/relative axis mode, emphasis, GPU filter, history range, zoom, always-on-top, main-window geometry, and up to 12 detached views are saved periodically and on normal exit. GPU choices follow UUIDs. Window positions are adjusted to an available monitor when the old screen is missing. Pins are not restored across sessions.

Data lives in `%LOCALAPPDATA%\GPU Live Graphs`: `history.sqlite3`, `preferences.json`, `diagnostic-settings.json`, `exports/`, and `captures/`. Session logs default to `D:\DEBUGGING LOGS` when D: exists, otherwise the data folder's `logs/`. Uninstall keeps this data. Storage failures leave monitoring available in memory and appear in the status/logs.

## CPU, RAM and storage · 0.8.0

The original four GPU graphs stay at the top. Scroll beneath them for **four configurable circular gauges**, expandable CPU/RAM/storage detail graphs and a collapsible **time occupancy heatmap**. Minimize the gauges to retain numerical readings. The **System** tab gives logical CPU traces more room, alongside RAM and storage panels.

![System overview gauges beneath the GPU rack](docs/images/09-system-overview.png)

Choose sensors, graph/gauge styles and colors using the same frosted menus. Settings survive restart. Heatmap colors encode recorded time in each value range, moving from yellow through red to purple. Clock GHz is system-reported rather than per-thread, and physical-disk I/O remains distinct from volume capacity.

These new resource screenshots are actual Tk test-build captures on Linux with clearly labeled synthetic readings; they are not hardware benchmarks. [Resource controls, screenshots and current limits](docs/SYSTEM-RESOURCES.md).

Resource data currently stays in memory; existing archived history, Replay and CSV/PDF exports cover GPU data. Background resource drawing and incremental decorative painting repair the responsiveness failure in the earlier draft. [Validation details](docs/VALIDATION-0.8.0.md).

## Where the data comes from

**NVIDIA driver → `nvidia-smi` → shared background sampler → in-memory history → main/detached graphs and exports.**

Normal operation polls roughly once per second. Sensor precision and availability depend on the driver and GPU. Timestamps describe the completed query; they do not guarantee every sensor sampled simultaneously.

This is an **independent project inspired by [Scott Hanselman's GPU Taskman](https://github.com/shanselman/gputaskman)**. It does not include GPU Taskman's code, read its output, or offer its process/model/KV-cache inspector. It is separate from the older `walladanger/GPU-Monitoring` application.

## What is still left?

1. **Stability qualification:** long workload runs, mixed-DPI displays, and investigation of remaining abrupt exits.
2. **History controls:** configurable retention/disk limits and richer browsing beyond the current 1-hour interactive range.
3. **Release polish:** signing and broader clean-machine validation.
4. **Keyboard/accessibility:** named icons, focus paths, and keyboard pin navigation.
5. **Tray, alerts, and process/runtime insights:** deferred while the next visual direction is being prepared.

The [prioritized roadmap](ROADMAP.md) has status, scope, and acceptance criteria. Unchecked items are planned features, not capabilities implied by the screenshots.

## Troubleshooting

- **No readings?** Run `nvidia-smi` and verify that the NVIDIA driver sees the cards.
- **No window?** Run `python gpu_live_graphs.py` for startup errors.
- **Unexpected exit or missed clicks?** Open **Settings** to choose the debugging-log folder, open this session's log, or open the selected folder. Each launch has its own timestamped `.log` and `-native.log`, starting before GUI imports. Changing folders copies this session now and at shutdown; next launch writes to the new folder from startup. Logs record clicks, selection outcomes, slow frames, UI delays, and exceptions. Review them before sharing; they may include local paths and GPU UUIDs.

![Session-log folder and open-log controls](docs/images/08-session-settings.png)
- **Old appearance after updating?** Close the older process and launch the new folder's `Start.cmd`.

Version 0.6.0 keeps GPU buttons mapped during refresh, draws graphs on a bounded background worker, and accepts clicks along visible segments while retaining actual sample values. It also fixes a reproduced hang caused by cleanup of closed-window images on a worker thread. These checks do not establish that every intermittent input problem or abrupt exit is resolved.

Version 0.4.1 repaired the frameless resize regression, removed the Python native-window callback, and added redraw recovery and local logs. The reported abrupt exit was not reproduced in the earlier 100-cycle stress run; it is not considered conclusively resolved.

## Development

```powershell
python -m unittest discover -s tests -v
python tools/capture_screenshots.py
python tools/check_docs.py
```

The screenshot tool opens **its own demo instance**, queries no GPU, and captures only that instance's windows. The original eight screenshots show the 0.6.0 interface with synthetic data. Three additional resource captures show the 0.8.0 Tk test build on Linux, also with synthetic data. Windows-specific checks require a Windows desktop session. The [Windows workflow](https://github.com/walladanger/New-gpu-monitor-4way4the4play/actions/workflows/windows-checks.yml) tests Python 3.11/3.14, builds the portable app/installer, verifies frozen rendering and exports, checks persistence across restart, then installs and uninstalls in an isolated directory. Versioned preview releases are created only after these checks pass.

[User guide](docs/USER-GUIDE.md) · [Screenshot walkthrough](docs/FEATURE-TOUR.md) · [Design findings](docs/DESIGN-REVIEW.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)
