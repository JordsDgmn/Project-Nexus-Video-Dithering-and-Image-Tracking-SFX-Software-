"""Optional clip and Windows resource monitor for Nexus."""

import ctypes as ct
from dataclasses import asdict
from ctypes import wintypes as wt
import json
import os
import platform
import shutil
import subprocess
from threading import Thread
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2

from preview_health import STAGES


def clock(seconds):
    if seconds is None:
        return "—"
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, remaining = divmod(rest, 60)
    return f"{hours:d}:{minutes:02d}:{remaining:02d}" if hours else f"{minutes:02d}:{remaining:02d}"


def amount(value):
    if value is None:
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024


def clip_rows(clip):
    if clip is None:
        return [("Video", "No clip loaded")]
    return [
        ("File", clip.path.name), ("Location", str(clip.path)),
        ("Dimensions", f"{clip.width} × {clip.height}"),
        ("Frame rate", f"{clip.fps:g} fps" if clip.fps else "Unknown"),
        ("Frames", f"{clip.frames:,}" if clip.frames else "Unknown"),
        ("Duration", clock(clip.frames / clip.fps) if clip.frames and clip.fps else "Unknown"),
        ("Codec", clip.codec), ("Pixel format", clip.pixel_format),
        ("Source bitrate", f"{clip.bitrate:g} kb/s" if clip.bitrate > 0 else "Unknown"),
        ("Pixel aspect ratio", f"{clip.aspect[0]}:{clip.aspect[1]}" if all(clip.aspect) else "Unknown"),
        ("Rotation metadata", f"{clip.rotation:g}°"),
        ("Decoder", clip.backend), ("File size", amount(clip.size)),
    ]


class MemoryStatus(ct.Structure):
    _fields_ = [("length", wt.DWORD), ("load", wt.DWORD),
                *[(name, ct.c_ulonglong) for name in
                  ("total", "available", "page_total", "page_available",
                   "virtual_total", "virtual_available", "virtual_ext")]]


class ProcessMemory(ct.Structure):
    _fields_ = [("length", wt.DWORD), ("faults", wt.DWORD),
                *[(name, ct.c_size_t) for name in
                  ("peak", "working", "peak_paged", "paged", "peak_nonpaged",
                   "nonpaged", "page", "peak_page")]]


def filetime(value):
    return (value.dwHighDateTime << 32) + value.dwLowDateTime


class Resources:
    def __init__(self):
        self.kernel = ct.WinDLL("kernel32", use_last_error=True)
        self.psapi = ct.WinDLL("psapi", use_last_error=True)
        self.kernel.GetCurrentProcess.restype = wt.HANDLE
        self.psapi.GetProcessMemoryInfo.argtypes = (wt.HANDLE, ct.POINTER(ProcessMemory), wt.DWORD)
        self.previous = None
        self.logical = os.cpu_count() or 1

    def sample(self):
        idle, kernel, user = (wt.FILETIME() for _ in range(3))
        ok = self.kernel.GetSystemTimes(ct.byref(idle), ct.byref(kernel), ct.byref(user))
        total, unused = filetime(kernel) + filetime(user), filetime(idle)
        now, process = time.monotonic(), time.process_time()
        overall = app = None
        if self.previous:
            old_total, old_idle, old_time, old_process = self.previous
            if ok and total > old_total:
                overall = 100 * (1 - (unused - old_idle) / (total - old_total))
            if now > old_time:
                app = 100 * (process - old_process) / (now - old_time) / self.logical
        self.previous = total, unused, now, process
        mem = MemoryStatus()
        mem.length = ct.sizeof(mem)
        mem_ok = self.kernel.GlobalMemoryStatusEx(ct.byref(mem))
        current = ProcessMemory()
        current.length = ct.sizeof(current)
        app_ok = self.psapi.GetProcessMemoryInfo(self.kernel.GetCurrentProcess(),
                                                ct.byref(current), current.length)
        return {
            "cpu": overall, "app_cpu": app, "ram_total": mem.total if mem_ok else None,
            "ram_used": mem.total - mem.available if mem_ok else None,
            "app_ram": current.working if app_ok else None, "peak_ram": current.peak if app_ok else None,
        }


def powershell(script, timeout):
    system = os.environ.get("SystemRoot", r"C:\Windows")
    executable = os.path.join(system, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); " + script],
        capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW, check=True,
    )
    return json.loads(result.stdout)


def hardware():
    return powershell(
        '$ErrorActionPreference="Stop"; '
        '$cpu=@(Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors); '
        '$gpu=@(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion); '
        '$pc=Get-CimInstance Win32_ComputerSystem; '
        '@{cpu=$cpu; gpu=$gpu; model=($pc.Manufacturer+" "+$pc.Model)} | ConvertTo-Json -Compress -Depth 4',
        12,
    )


def gpu_load():
    return powershell(
        '$ErrorActionPreference="Stop"; '
        '$eng=@(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine '
        '| Group-Object { $_.Name -replace "^pid_[0-9]+_", "" } '
        '| ForEach-Object { ($_.Group | Measure-Object UtilizationPercentage -Sum).Sum }); '
        '$peak=($eng | Measure-Object -Maximum).Maximum; '
        '@{peak=$peak} | ConvertTo-Json -Compress', 9,
    )


def percent(value):
    return f"{min(100, max(0, value)):.1f}%" if value is not None else "—"


class DiagnosticsWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Nexus · Inspector")
        self.geometry("750x545")
        self.minsize(580, 405)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.resources = Resources()
        self.hardware_data = None
        self.gpu = None
        self.probe = None
        self.timer = None
        self.next_gpu = 0
        self.hardware_started = False
        self.sample_gpu = tk.BooleanVar(value=False)
        self.system = platform.platform()
        self.resource_sample = {}
        self.event_details = tk.StringVar(value="Select an event to see its frame and timing details.")
        self.notice = tk.StringVar()
        self.event_records = {}
        self.views = {}
        self.last = {}
        self.tabs = tabs = ttk.Notebook(self, padding=8)
        tabs.pack(fill="both", expand=True)
        for tab in ("Video", "Hardware", "Performance", "Events"):
            panel = ttk.Frame(tabs)
            tabs.add(panel, text=tab)
            tree = ttk.Treeview(panel, columns=("name", "value"), show="headings", selectmode="browse")
            tree.heading("name", text="Event / time" if tab == "Events" else "Property")
            tree.heading("value", text="Details" if tab == "Events" else "Value")
            tree.column("name", width=155, minwidth=105, stretch=False)
            tree.column("value", width=400, minwidth=220)
            yscroll = ttk.Scrollbar(panel, orient="vertical", command=tree.yview)
            xscroll = ttk.Scrollbar(panel, orient="horizontal", command=tree.xview)
            tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
            tree.grid(row=0, column=0, sticky="nsew")
            yscroll.grid(row=0, column=1, sticky="ns")
            xscroll.grid(row=1, column=0, sticky="ew")
            panel.columnconfigure(0, weight=1)
            panel.rowconfigure(0, weight=1)
            self.views[tab] = tree
            if tab == "Events":
                tree.bind("<<TreeviewSelect>>", self.select_event)
                ttk.Label(panel, textvariable=self.event_details, wraplength=520).grid(
                    row=2, column=0, columnspan=2, sticky="w", padx=7, pady=6)
        controls = ttk.Frame(self, padding=(8, 3))
        controls.pack(fill="x")
        ttk.Checkbutton(controls, text="Use preview copies", variable=app.use_preview_proxy,
                        command=app.restart_preview).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(controls, text="Sample GPU", variable=self.sample_gpu).pack(side="left")
        ttk.Button(controls, text="Open logs", command=self.open_logs).pack(side="right")
        ttk.Button(controls, text="Save report…", command=self.save_report).pack(side="right", padx=5)
        ttk.Button(controls, text="Restart preview", command=app.restart_preview).pack(side="right")
        ttk.Label(self, textvariable=self.notice, padding=(8, 2)).pack(fill="x")
        tabs.select(2)
        tabs.bind("<<NotebookTabChanged>>", self.change_tab)
        self.refresh()

    def change_tab(self, _=None):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        self.refresh()

    def open_logs(self):
        try:
            os.startfile(self.app.health.log_folder)
        except OSError as error:
            self.notice.set(str(error))

    def save_report(self):
        app = self.app
        path = filedialog.asksaveasfilename(
            parent=self, title="Save Nexus diagnostics report", defaultextension=".json",
            initialfile="nexus-diagnostics.json", filetypes=[("JSON report", "*.json")],
        )
        if not path:
            return
        clip = asdict(app.clip) if app.clip is not None else None
        report = app.health.report({
            "clip": clip, "activity": app.activity, "look": app.active_mode,
            "preview_quality": app.preview_quality.get(), "preview_media": app.worker.media_status,
            "hardware": self.hardware_data, "resources": self.resource_sample, "export": app.render_stats,
        })
        try:
            with open(path, "w", encoding="utf-8") as file:
                json.dump(report, file, indent=2, ensure_ascii=False, default=str)
        except OSError as error:
            messagebox.showerror("Could not save report", str(error), parent=self)
        else:
            self.notice.set("Saved diagnostics report.")

    def select_event(self, _=None):
        tree = self.views["Events"]
        selection = tree.selection()
        if not selection:
            return
        event = self.event_records.get(selection[0])
        if event is not None:
            context = {key: value for key, value in event["context"].items() if key != "trace"}
            text = " · ".join(f"{key.replace('_', ' ')} {value}" for key, value in context.items())
            self.event_details.set(event["message"] + (f"   {text}" if text else ""))

    def worker(self, callback, attribute):
        def run():
            try:
                result = callback()
            except (OSError, subprocess.SubprocessError, ValueError):
                result = {}
            setattr(self, attribute, result)

        self.probe = Thread(target=run, daemon=True, name="Nexus system information")
        self.probe.start()

    def update_rows(self, tab, rows):
        if self.last.get(tab) == rows:
            return
        previous = self.last.get(tab, ())
        self.last[tab] = rows
        tree = self.views[tab]
        existing = tree.get_children()
        for index, values in enumerate(rows):
            if index < len(existing):
                if index >= len(previous) or previous[index] != values:
                    tree.item(existing[index], values=values)
            else:
                tree.insert("", "end", values=values)
        if len(existing) > len(rows):
            tree.delete(*existing[len(rows):])

    def refresh(self):
        self.timer = None
        selected = self.tabs.select()
        if not selected:
            self.timer = self.after(850, self.refresh)
            return
        tab = self.tabs.tab(selected, "text")
        if self.state() != "iconic":
            if tab == "Video":
                self.video_rows()
            elif tab == "Hardware":
                self.hardware_rows()
            elif tab == "Events":
                self.event_rows()
            else:
                self.performance_rows()
        self.timer = self.after(850, self.refresh)

    def video_rows(self):
        app = self.app
        video_rows = clip_rows(app.clip) + [("Preview media", app.worker.media_status),
                                          ("Last export", str(app.result or "—"))]
        if app.result:
            try:
                size = app.result.stat().st_size
            except OSError:
                size = None
            video_rows += [("Export size on disk", amount(size)),
                           ("Export resolution preset", app.last_render_look.quality),
                           ("Export frames", f"{app.count:,}")]
        self.update_rows("Video", video_rows)

    def hardware_rows(self):
        app = self.app
        if not self.hardware_started and (self.probe is None or not self.probe.is_alive()):
            self.hardware_started = True
            self.worker(hardware, "hardware_data")
        data = self.resources.sample()
        self.resource_sample = data
        hardware_data = self.hardware_data or {}
        rows = [
            ("Computer", hardware_data.get("model", "Reading hardware…" if self.hardware_data is None else "Unavailable")),
            ("Windows", self.system), ("Logical CPU threads", str(os.cpu_count() or "—")),
            ("Installed memory", amount(data["ram_total"])),
        ]
        for cpu in hardware_data.get("cpu", []):
            rows += [("CPU", cpu.get("Name", "—")), ("Physical cores", str(cpu.get("NumberOfCores", "—")))]
        for gpu in hardware_data.get("gpu", []):
            rows += [("Graphics", gpu.get("Name", "—")), ("Driver", gpu.get("DriverVersion", "—"))]
        if app.clip:
            try:
                free = shutil.disk_usage(app.clip.path.parent).free
            except OSError:
                free = None
            rows.append(("Source drive free", amount(free)))
        rows.extend([("Python runtime", platform.python_version()), ("OpenCV", cv2.__version__)])
        self.update_rows("Hardware", rows)

    def event_rows(self):
        records = self.app.health.events_snapshot()
        updated = {str(id(event)): event for event in reversed(records)}
        if updated != self.event_records:
            tree = self.views["Events"]
            for key in self.event_records.keys() - updated.keys():
                tree.delete(key)
            for index, (key, event) in enumerate(updated.items()):
                if not tree.exists(key):
                    tree.insert("", index, iid=key, values=(f"{event['time'][11:23]}  {event['event']}",
                                                            event["message"]))
            self.event_records = updated
        self.select_event()

    def performance_rows(self):
        app = self.app
        health = app.health
        data = self.resources.sample()
        self.resource_sample = data
        current = time.monotonic()
        if (self.sample_gpu.get() and current >= self.next_gpu
                and (self.probe is None or not self.probe.is_alive())):
            self.worker(gpu_load, "gpu")
            self.next_gpu = current + 12
        recent = list(health.samples)
        last = recent[-1] if recent else None
        stages = last["stages_ms"] if last is not None else {}
        p95 = sorted(frame["total_ms"] for frame in recent[-90:] if "proxy" not in frame["stages_ms"])
        p95_value = f"{p95[round((len(p95)-1)*.95)]:.0f} ms" if p95 else "—"
        pending = STAGES.get(app.worker.phase, "Waiting for frame") if app.preview_token is not None else "—"
        preview = app.preview_stats
        stats = app.render_stats
        self.update_rows("Performance", [
            ("App activity", app.activity),
            ("Preview media", app.worker.media_status),
            ("In progress", pending),
            ("Preview working size", " × ".join(map(str, last["size"])) if last else "—"),
            ("Last frame's largest delay", STAGES.get(last["bottleneck"], "—") if last else "—"),
            ("Stages on last frame", " · ".join(f"{STAGES[key]} {round(value)} ms" for key, value in stages.items()) or "—"),
            ("Recent frame latency p95", p95_value),
            ("Skipped / decoder seeks", f"{health.dropped:,} / {health.seek_count:,}"),
            ("Buffering events", f"{health.buffer_count:,} · {health.buffer_ms/1000:.2f} s"),
            ("Latest warning or error", health.last_problem),
            ("Errors this session", str(health.errors)),
            ("System CPU", percent(data["cpu"])), ("Nexus CPU", percent(data["app_cpu"])),
            ("GPU engine peak", percent((self.gpu or {}).get("peak")) if self.sample_gpu.get() else "Sampling off"),
            ("System memory", f"{amount(data['ram_used'])} / {amount(data['ram_total'])}"),
            ("Nexus memory", amount(data["app_ram"])), ("Nexus peak memory", amount(data["peak_ram"])),
            ("Preview frame latency", f"{preview:.0f} ms" if preview is not None else "—"),
            ("Preview playback rate", f"{app.preview_fps:.1f} fps" if app.preview_fps is not None else "—"),
            ("Render frames", f"{stats['count']:,} / {stats['total']:,}" if stats.get("total") else f"{stats.get('count', 0):,}"),
            ("Render throughput", f"{stats['fps']:.1f} fps" if stats.get("fps") else "—"),
            ("Render elapsed", clock(stats.get("elapsed"))),
            ("Render time left", clock(stats.get("eta"))),
        ])

    def close(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
        self.app.inspector = None
        self.destroy()
