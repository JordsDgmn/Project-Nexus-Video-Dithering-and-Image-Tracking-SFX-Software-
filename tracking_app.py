"""Project Nexus desktop workflow for region tracking and effects."""

from dataclasses import replace as with_settings
import math
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Event, Thread
import time
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import cv2
import numpy as np
from tkinterdnd2 import DND_FILES, TkinterDnD

from creative_panel import MODES as CREATIVE_MODES
from creative_settings import CRT, ETHEREAL, SOFT_ASCII
from dots_effect import DOTS
from graphics_panel import TRACKING_MODES, DitherPanel, GraphicsPanel, TrackingPanel
from graphics_settings import CLEAN, GRAPHIC_MODES
from nexus_diagnostics import DiagnosticsWindow, clock
from nexus_presets import (
    FIRST_NAME, FIRST_PRESET, NexusPreset, default_target, install_first_preset, library_path,
    load_settings, name_path, save_settings,
)
from nexus_preview import PREVIEW_QUALITY, AdaptivePreview, PreviewSpec, PreviewWorker
from preview_health import STAGES, SessionHealth
from nexus_recent import RecentFiles
from preview_proxy import PreviewMedia
from scene_effects import CCTV
from studio_effects import (
    ARTWORK, AUTO, FULL_FRAME_LOOKS, FULL_FRAME_MODES, MODES, OUTLINE,
    PRESETS, QUALITY, SCENE_LOOKS, SUBJECT, SURFACE, Look,
    valid_quad,
)
from subject_layers import MAX_SUBJECTS, SubjectLayer
from tracking_effect import Cancelled, export_track, writes_tracking_data


BG = "#111827"
TEXT = "#f3f6fd"
MUTED = "#c0cbde"
ACCENT = "#78edbe"


class TrackingApp(TkinterDnD.Tk):
    def __init__(self):
        super().__init__()
        self.title("Project Nexus — Live Studio v12")
        self.geometry("1100x780")
        self.minsize(920, 650)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.source = self.first = self.image = self.bounds = None
        self.anchor = self.box = self.selection = None
        self.result = self.play_job = self.scrub_job = self.preview_poll = None
        self.clip = self.displayed = self.inspector = self.preview_bounds = None
        self.graphics_panel = self.dither_panel = self.tracking_panel = None
        self.placing_tile = False
        self.health = SessionHealth()
        self.worker = PreviewWorker(self.health.log)
        self.retired_worker = None
        self.health.log("Session", "Nexus Live Studio v12 started.")
        self.canvas_picture = None
        self.loading_path = None
        self.buffer_text = None
        self.preview_token = self.pending_since = None
        self.pending_frame = 0
        self.refresh_job = None
        self.setting_look = False
        self.preview_clock = None
        self.adaptive = AdaptivePreview()
        self.preview_stats = self.preview_fps = self.last_presented = None
        self.preview_channel = "source"
        self.preview_playing = self.loading_clip = self.busy = False
        self.position = 0
        self.activity = "Ready"
        self.render_stats = {}
        self.render_started = 0.0
        self.render_last_sample = None
        self.cancel = Event()
        self.events = Queue()
        defaults = FULL_FRAME_LOOKS[CLEAN]
        self.style = defaults
        self.subject_layers = []
        self.layer_index = 0
        self.layer_number = tk.StringVar(value="Layer 1")
        self.mode = tk.StringVar(value=defaults.mode)
        self.target = tk.StringVar(value=AUTO)
        self.quality = tk.StringVar(value=defaults.quality)
        self.preview_quality = tk.StringVar(value="Auto")
        self.use_preview_proxy = tk.BooleanVar(value=True)
        self.fast_tracking = tk.BooleanVar(value=True)
        self.show_preview_fps = tk.BooleanVar(value=False)
        self.show_preview_health = tk.BooleanVar(value=True)
        self.skip_preview_frames = tk.BooleanVar(value=True)
        self.detector_summary = tk.StringVar()
        self.selection_hint = tk.StringVar()
        self.preview_info = tk.StringVar(value="")
        self.preset_label = tk.StringVar(value="")
        self.active_mode, self.active_target = defaults.mode, AUTO
        self.saved_settings = NexusPreset(defaults)
        self.preset_folder = library_path()
        self.recent_files = RecentFiles()
        self.links = tk.BooleanVar(value=defaults.links)
        self.labels = tk.BooleanVar(value=defaults.labels)
        self.trails = tk.BooleanVar(value=defaults.trails)
        self.crops = tk.BooleanVar(value=defaults.crops)
        self.timeline_value = tk.DoubleVar(value=0)
        self.timeline_label = tk.StringVar(value="00:00 / —")
        self.compare = tk.BooleanVar(value=False)
        self.preview_loop = tk.BooleanVar(value=True)
        self.advanced_visible = False
        self.corners = []
        self.filename = tk.StringVar(value="No video selected")
        self.status = tk.StringVar(value="Drop a video from File Explorer or click Open video.")
        try:
            install_first_preset(self.preset_folder)
        except OSError as error:
            self.status.set(f"Preset folder unavailable: {error}")

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Nexus.TButton", padding=(12, 7), font=("Segoe UI", 10))
        style.configure("Track.TButton", background=ACCENT, foreground="#11251f",
                        font=("Segoe UI", 10, "bold"), padding=(15, 7))
        style.map("Track.TButton", background=[("disabled", "#aebbc5"), ("active", "#a7ffd7")])
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        top = tk.Frame(self, bg=BG)
        top.grid(row=0, column=0, sticky="ew", padx=22, pady=(16, 12))
        self.label(top, text="Project Nexus", size=22, bold=True).pack(side="left")
        self.inspector_button = self.button(top, "Inspector", self.show_inspector)
        self.inspector_button.pack(side="right", padx=(8, 0))
        self.settings_toggle = self.button(top, "Advanced", self.toggle_settings)
        self.settings_toggle.pack(side="right")
        self.dither_button = self.button(top, "Dithering", self.open_dither)
        self.dither_button.pack(side="right", padx=(6, 0))
        self.graphics_button = self.button(top, "Live controls", self.open_graphics)
        self.graphics_button.pack(side="right", padx=(8, 0))
        self.open_button = self.button(top, "Open video…", self.browse)
        self.open_button.pack(side="right", padx=(0, 8))
        self.recent_button = ttk.Menubutton(top, text="Recent", style="Recent.TMenubutton")
        style.configure("Recent.TMenubutton", padding=(8, 7), font=("Segoe UI", 10))
        self.recent_menu = tk.Menu(self.recent_button, tearoff=False, postcommand=self.refresh_recent_menu)
        self.recent_button.configure(menu=self.recent_menu)
        self.recent_button.pack(side="right", padx=(0, 5))

        self.canvas = tk.Canvas(self, bg="#080d17", highlightthickness=1,
                                highlightbackground="#405270", cursor="crosshair")
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=22)
        for widget in (self, self.canvas):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self.drop)
        self.canvas.bind("<Configure>", self.resize)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Button-3>", self.undo_corner)
        self.preview_badge = tk.Frame(self.canvas, bg="#101827", padx=7, pady=3)
        self.preview_light = tk.Label(self.preview_badge, text="●", bg="#101827", fg=MUTED, font=("Segoe UI", 10))
        self.preview_rate = tk.Label(self.preview_badge, text="— fps", bg="#101827", fg=TEXT, font=("Segoe UI", 10))
        self.performance_state = ("Idle", MUTED)

        bottom = tk.Frame(self, bg=BG)
        bottom.grid(row=2, column=0, sticky="ew", padx=22, pady=(10, 14))
        self.filename_label = self.label(bottom, textvariable=self.filename, color=MUTED, wraplength=680)
        self.filename_label.pack(anchor="w")
        self.selection_guide = self.label(bottom, textvariable=self.selection_hint, color=ACCENT, wraplength=775)
        self.subject_bar = tk.Frame(bottom, bg=BG)
        self.layer_select = self.combo(self.subject_bar, "Subject layer", self.layer_number, (), 12)
        self.layer_select.bind("<<ComboboxSelected>>", self.select_subject)
        self.add_layer_button = ttk.Button(self.subject_bar, text="+ Add layer", command=self.add_subject)
        self.add_layer_button.pack(side="left", padx=(0, 7))
        self.remove_layer_button = ttk.Button(self.subject_bar, text="Remove layer", command=self.remove_subject)
        self.remove_layer_button.pack(side="left")
        timeline = tk.Frame(bottom, bg=BG)
        self.timeline_row = timeline
        timeline.pack(fill="x", pady=(5, 0))
        self.first_button = ttk.Button(timeline, text="First frame", command=self.return_first, state="disabled")
        self.first_button.pack(side="left", padx=(0, 8))
        self.scrubber = ttk.Scale(timeline, from_=0, to=1, variable=self.timeline_value,
                                  command=self.on_scrub, state="disabled", takefocus=True)
        self.scrubber.pack(side="left", fill="x", expand=True)
        self.label(timeline, textvariable=self.timeline_label, color=MUTED, width=16).pack(side="left", padx=9)
        toggles = tk.Frame(timeline, bg=BG)
        toggles.pack(side="right")
        self.compare_button = ttk.Checkbutton(toggles, text="Original", variable=self.compare,
                                               command=self.toggle_original, state="disabled")
        self.compare_button.pack(anchor="w")
        self.loop_button = ttk.Checkbutton(toggles, text="Loop", variable=self.preview_loop)
        self.loop_button.pack(anchor="w")
        bar = tk.Frame(bottom, bg=BG)
        bar.pack(fill="x", pady=(8, 7))
        self.effects = self.combo(bar, "Look", self.mode, MODES, 18)
        self.effects.bind("<<ComboboxSelected>>", self.choose_look)
        self.look_button = self.button(bar, "Play preview", self.preview_look, "disabled")
        self.look_button.pack(side="left")
        self.preview_button = self.button(bar, "Watch export", self.play_preview, "disabled")
        self.preview_button.pack(side="left", padx=(12, 6))
        self.result_button = self.button(bar, "Open MP4", self.open_result, "disabled")
        self.result_button.pack(side="left")
        self.cancel_button = self.button(bar, "Cancel", self.request_cancel, "disabled")
        self.cancel_button.pack(side="right", padx=(8, 0))
        self.track_button = ttk.Button(bar, text="Export video", command=self.start,
                                       style="Track.TButton", state="disabled")
        self.track_button.pack(side="right")
        workflow = tk.Frame(bottom, bg=BG)
        workflow.pack(fill="x", pady=(0, 8))
        self.save_button = ttk.Button(workflow, text="Save preset…", command=self.write_preset)
        self.save_button.pack(side="left", padx=(0, 6))
        self.load_button = ttk.Button(workflow, text="Load preset…", command=self.read_preset)
        self.load_button.pack(side="left", padx=(0, 8))
        self.label(workflow, textvariable=self.preset_label, color=MUTED, width=29).pack(side="left")
        preview_settings = tk.Frame(workflow, bg=BG)
        preview_settings.pack(side="right")
        self.preview_menu = self.combo(preview_settings, "Preview quality", self.preview_quality,
                                       tuple(PREVIEW_QUALITY), 12)
        self.preview_menu.bind("<<ComboboxSelected>>", self.change_preview_quality)
        self.label(preview_settings, textvariable=self.preview_info, color=MUTED, width=21).pack(side="left")
        self.settings_row(bottom)
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x")
        self.label(bottom, textvariable=self.status, color=ACCENT, wraplength=680).pack(anchor="w", pady=(5, 0))
        self.change_effect()
        for value in (self.links, self.labels, self.trails, self.crops):
            value.trace_add("write", self.schedule_refresh)

    def settings_row(self, bottom):
        self.advanced = ttk.Notebook(bottom)
        tracking, layers, preview, files = (tk.Frame(self.advanced, bg=BG, padx=8, pady=7) for _ in range(4))
        for widget, name in ((tracking, "Tracking"), (layers, "Layers"), (preview, "Preview"), (files, "Presets & export")):
            self.advanced.add(widget, text=name)

        self.targets = self.combo(tracking, "Track", self.target, (AUTO, SUBJECT, SURFACE), 17)
        self.targets.bind("<<ComboboxSelected>>", self.choose_target)
        self.reset = self.button(tracking, "Clear selection", self.change_target, "disabled")
        self.reset.pack(side="left", padx=(0, 8))
        self.detector_button = self.button(tracking, "Detector settings…", self.open_tracking)
        self.detector_button.pack(side="left")
        self.label(tracking, textvariable=self.detector_summary, color=MUTED, wraplength=340).pack(side="left", padx=(9, 0))
        preview_options = (
            ("Performance light", self.show_preview_health, self.update_preview_badge),
            ("Show preview FPS", self.show_preview_fps, self.update_preview_badge),
            ("Use preview copies", self.use_preview_proxy, self.restart_preview),
            ("Fast region preview", self.fast_tracking, self.refresh_current),
            ("Catch up when behind", self.skip_preview_frames, None),
        )
        self.preview_fields = tuple(ttk.Checkbutton(preview, text=caption, variable=value, command=change)
                                    for caption, value, change in preview_options)
        for field in self.preview_fields:
            field.pack(side="left", padx=(0, 10))

        self.layer_fields = tuple(
            ttk.Checkbutton(layers, text=label, variable=value)
            for label, value in (("Links", self.links), ("Labels", self.labels),
                                 ("Trails", self.trails), ("Live crops", self.crops))
        )
        for button in self.layer_fields:
            button.pack(side="left", padx=(0, 12))
        self.label(layers, text="Layer switches apply where supported by the selected look.",
                   color=MUTED).pack(side="left", padx=(2, 0))

        self.sizes = self.combo(files, "Output size", self.quality, tuple(QUALITY), 16)
        self.presets = ttk.Combobox(files, state="readonly", values=(FIRST_NAME, *PRESETS), width=25)
        self.presets.set("Apply a preset…")
        self.presets.pack(side="left", padx=(0, 6))
        self.presets.bind("<<ComboboxSelected>>", self.apply_preset)
        self.label(files, text="Output size applies only to the exported video.", color=MUTED).pack(side="left")
        self.setting_buttons = (
            self.reset, self.detector_button, self.load_button, self.save_button, self.loop_button, *self.layer_fields,
            *self.preview_fields,
        )
        self.setting_combos = (self.targets, self.effects, self.sizes, self.presets, self.preview_menu)

    def show_inspector(self):
        self.inspector_button.configure(text="Inspector")
        if self.inspector is None:
            self.inspector = DiagnosticsWindow(self)
        else:
            self.inspector.deiconify()
            self.inspector.lift()

    def open_graphics(self, look_settings=False):
        if self.busy:
            return
        if self.graphics_panel is None:
            self.graphics_panel = GraphicsPanel(self, self.current_look())
        else:
            self.graphics_panel.deiconify()
            self.graphics_panel.lift()
        if look_settings:
            self.graphics_panel.select_look_settings()

    def open_dither(self):
        if self.busy:
            return
        if self.dither_panel is None:
            self.dither_panel = DitherPanel(self, self.style.global_dither)
        else:
            self.dither_panel.deiconify()
            self.dither_panel.lift()

    def open_tracking(self):
        if self.busy or not self.has_detector():
            return
        if self.tracking_panel is None:
            self.tracking_panel = TrackingPanel(self, self.current_look())
        else:
            self.tracking_panel.deiconify()
            self.tracking_panel.lift()

    def apply_controls(self, **changes):
        if self.busy:
            raise ValueError("Finish the export before editing the look.")
        updated = with_settings(self.style, **changes).validate()
        if updated != self.style:
            self.style = updated
            if "crt" in changes:
                self.change_effect()
            else:
                self.update_detector_summary()
            self.schedule_refresh()

    def apply_creative(self, **changes):
        if self.active_mode not in CREATIVE_MODES:
            raise ValueError("Open the appropriate look before editing its settings.")
        self.apply_controls(**changes)

    def apply_dots(self, settings):
        if self.active_mode != DOTS:
            raise ValueError("Select Soft Dots before editing.")
        self.apply_controls(dots=settings)

    def copy_dots_to_ascii(self):
        if self.busy or self.active_mode != DOTS:
            return
        try:
            original = self.current_look()
        except ValueError as error:
            self.status.set(str(error))
            return
        defaults = FULL_FRAME_LOOKS[SOFT_ASCII]
        graphics = with_settings(original.graphics, marks="None", ascii_color="Source color")
        look = with_settings(original, mode=SOFT_ASCII, graphics=graphics, ascii_art=defaults.ascii_art,
                             soft_ascii=defaults.soft_ascii, links=False, labels=False)
        self.set_look(look, target=AUTO)
        self.preset_label.set("")
        self.open_graphics(look_settings=True)

    def toggle_settings(self):
        self.advanced_visible = not self.advanced_visible
        if self.advanced_visible:
            self.advanced.pack(fill="x", before=self.progress, pady=(0, 8))
            self.settings_toggle.configure(text="Hide advanced")
        else:
            self.advanced.pack_forget()
            self.settings_toggle.configure(text="Advanced")

    def choose_target(self, _event=None):
        target = self.target.get()
        self.target.set(self.active_target)
        if target == self.active_target or not self.confirm_replace(f"switch to {target}"):
            return
        look = self.look_for_switch()
        if target == AUTO:
            look = SCENE_LOOKS[CCTV]
        elif look.mode in FULL_FRAME_MODES:
            look = with_settings(look, mode=OUTLINE)
        self.set_look(look, keep_quality=True, target=target)
        self.remember_settings()

    def choose_look(self, _event=None):
        mode = self.mode.get()
        self.mode.set(self.active_mode)
        if mode == self.active_mode or not self.confirm_replace(f"switch to {mode}"):
            return
        if mode in FULL_FRAME_MODES:
            look = FULL_FRAME_LOOKS[mode]
            if mode in GRAPHIC_MODES and self.style.graphics.custom_text:
                look = with_settings(look, graphics=with_settings(
                    look.graphics, custom_text=self.style.graphics.custom_text
                ))
            self.set_look(look, keep_quality=True, target=AUTO)
        else:
            self.set_look(with_settings(self.look_for_switch(), mode=mode), keep_quality=True)
        self.remember_settings()

    def look_for_switch(self):
        try:
            return self.current_look()
        except ValueError:
            return self.saved_settings.look

    def combo(self, parent, label, variable, values, width):
        self.label(parent, text=label, color=MUTED).pack(side="left", padx=(0, 5))
        combo = ttk.Combobox(parent, textvariable=variable, state="readonly", values=values, width=width)
        combo.pack(side="left", padx=(0, 12))
        return combo

    def current_look(self):
        return with_settings(self.style, quality=self.quality.get(),
                             links=self.links.get(), labels=self.labels.get(),
                             trails=self.trails.get(), crops=self.crops.get()).validate()

    def stored_subjects(self):
        if self.active_target != SUBJECT or not self.subject_layers:
            return ()
        layers = list(self.subject_layers)
        layers[self.layer_index] = SubjectLayer(self.current_look(), self.box)
        return tuple(layers)

    def tracked_layers(self):
        return tuple(with_settings(layer, slot=index) for index, layer in enumerate(self.stored_subjects(), 1)
                     if layer.box is not None)

    def ready_region(self):
        if self.active_target == SUBJECT:
            return self.box is not None or any(layer.box is not None
                                               for i, layer in enumerate(self.subject_layers) if i != self.layer_index)
        return self.active_target == AUTO or self.box is not None

    def update_subject_bar(self):
        if self.active_target != SUBJECT:
            self.subject_bar.pack_forget()
            return
        if not self.subject_bar.winfo_manager():
            self.subject_bar.pack(fill="x", before=self.timeline_row, pady=(4, 0))
        self.layer_select.configure(values=tuple(f"Layer {i+1}" for i in range(len(self.subject_layers))),
                                    state="disabled" if self.busy else "readonly")
        self.layer_number.set(f"Layer {self.layer_index+1}")
        can_add = not self.busy and len(self.subject_layers) < MAX_SUBJECTS and self.box is not None
        self.add_layer_button.configure(state="normal" if can_add else "disabled")
        self.remove_layer_button.configure(state="normal" if not self.busy and len(self.subject_layers) > 1 else "disabled")

    def flush_subject(self):
        try:
            self.capture_settings()
        except ValueError as error:
            self.status.set(str(error))
            self.update_subject_bar()
            return False
        self.subject_layers = list(self.stored_subjects())
        return True

    def focus_layer(self, index):
        self.layer_index = index
        layer = self.subject_layers[index]
        self.box = layer.box
        self.set_look(layer.look, keep_quality=True, target=SUBJECT)
        if self.displayed is None:
            self.show(self.first)
        self.update_subject_bar()
        state = "normal" if self.clip is not None and self.ready_region() else "disabled"
        self.track_button.configure(state=state)
        self.look_button.configure(state=state)

    def select_subject(self, _=None):
        index = self.layer_select.current()
        if index >= 0 and index != self.layer_index and self.flush_subject():
            self.focus_layer(index)

    def add_subject(self):
        if self.busy or len(self.subject_layers) >= MAX_SUBJECTS or self.box is None or not self.flush_subject():
            return
        self.subject_layers.append(SubjectLayer(self.current_look()))
        self.focus_layer(len(self.subject_layers)-1)
        self.return_first()

    def remove_subject(self):
        if self.busy or len(self.subject_layers) <= 1 or not self.flush_subject():
            return
        if not messagebox.askyesno("Remove subject layer", f"Remove Layer {self.layer_index+1} and its settings?",
                                   default="no", parent=self):
            return
        self.subject_layers.pop(self.layer_index)
        self.focus_layer(min(self.layer_index, len(self.subject_layers)-1))
        if not self.ready_region():
            self.return_first()

    def has_detector(self):
        return (self.active_mode in TRACKING_MODES or self.active_target != AUTO
                or (self.active_mode == CRT and self.style.crt.selection == "Tracked details"))

    def update_detector_summary(self):
        if self.active_target == SUBJECT:
            summary = f"Subject tracker · {self.style.subject_tracker}"
        elif self.active_target == SURFACE:
            summary = "Surface tracking · four corners"
        elif self.active_mode in TRACKING_MODES or self.active_mode == CRT and self.has_detector():
            name = self.style.graphics.detector
            if name == "Color regions":
                name += f" · {self.style.graphics.color_band}"
            summary = f"{name} · scan every {self.style.graphics.interval} frames"
        else:
            summary = "This look renders across the frame."
        if summary != self.detector_summary.get():
            self.detector_summary.set(summary)
        if self.graphics_panel is not None:
            self.graphics_panel.update_detector_summary(summary)

    def update_selection_guide(self):
        visible = self.active_target != AUTO and self.clip is not None
        self.first_button.configure(text="Select region" if visible else "First frame")
        if not visible:
            self.selection_guide.pack_forget()
            return
        if not self.selection_guide.winfo_manager():
            self.selection_guide.pack(anchor="w", after=self.filename_label, pady=(3, 0))
        if self.active_target == SUBJECT and self.box is not None:
            text = f"Layer {self.layer_index+1} selected. Add a layer, adjust Live controls, or play preview."
        elif self.box is not None:
            text = "Region selected. Play preview or export. Use Select region to adjust it."
        elif self.displayed is not None:
            text = "Click Select region to return to frame one and draw the active region."
        elif self.active_target == SURFACE:
            names = ("top left", "top right", "bottom right", "bottom left")
            text = (f"Surface tracking · click {names[len(self.corners)]} on a textured surface. Right-click to undo."
                    if len(self.corners) < 4 else "Choose four corners clockwise. Right-click to undo a corner.")
        else:
            text = f"Layer {self.layer_index+1} · drag a box around its subject on the first frame."
        self.selection_hint.set(text)

    def change_effect(self):
        self.graphics_button.configure(state="disabled" if self.busy else "normal")
        self.dither_button.configure(state="disabled" if self.busy else "normal")
        tracking = self.active_mode in TRACKING_MODES
        self.detector_button.configure(state="normal" if self.has_detector() and not self.busy else "disabled")
        self.update_detector_summary()
        self.update_subject_bar()
        self.update_selection_guide()
        if not self.has_detector() and self.tracking_panel is not None:
            self.tracking_panel.close()
        for widget in self.layer_fields:
            widget.configure(state="normal" if tracking and not self.busy else "disabled")
        if self.active_mode == ARTWORK and not self.style.artwork:
            self.status.set("Choose a PNG or JPG overlay under Live controls → Appearance.")

    def set_look(self, look, keep_quality=False, target=None, keep_frame_controls=True):
        if keep_frame_controls:
            look = with_settings(look, global_dither=self.style.global_dither, isolation=self.style.isolation,
                                 temporal=with_settings(look.temporal, analyze=self.style.temporal.analyze))
        if target is None:
            automatic = look.mode in FULL_FRAME_MODES
            target = AUTO if automatic else SUBJECT if self.active_target == AUTO else self.active_target
        changed_target = target != self.active_target
        if changed_target:
            if self.active_target == SUBJECT:
                self.subject_layers = list(self.stored_subjects())
            self.box = None
            if target == SUBJECT:
                if not self.subject_layers:
                    self.subject_layers = [SubjectLayer(look)]
                    self.layer_index = 0
                self.box = self.subject_layers[self.layer_index].box
        self.setting_look = True
        try:
            self.active_mode, self.active_target = look.mode, target
            self.mode.set(look.mode)
            self.target.set(target)
            if not keep_quality:
                self.quality.set(look.quality)
            self.style = look
            for field in ("links", "labels", "trails", "crops"):
                getattr(self, field).set(getattr(look, field))
            if self.graphics_panel is not None:
                self.graphics_panel.synchronize(look)
            if self.dither_panel is not None:
                self.dither_panel.synchronize(look.global_dither)
            if self.tracking_panel is not None and self.has_detector():
                self.tracking_panel.synchronize(look)
            self.change_effect()
        finally:
            self.setting_look = False
        if changed_target:
            self.change_target(clear=False)
        else:
            self.refresh_current()

    def capture_settings(self):
        if self.dither_panel is not None and not self.dither_panel.flush():
            raise ValueError("Check the settings in Dithering.")
        if self.graphics_panel is not None and not self.graphics_panel.flush():
            raise ValueError("Check the settings in Live controls.")
        if self.tracking_panel is not None and not self.tracking_panel.flush():
            raise ValueError("Check the detector settings under Advanced → Tracking.")
        layers = self.stored_subjects()
        return NexusPreset(self.current_look(), self.target.get(), self.preview_quality.get(),
                           self.preview_loop.get(), tuple(layer.look for layer in layers) if len(layers)>1 else (),
                           self.layer_index if len(layers)>1 else 0).validate()

    def remember_settings(self, settings=None, name=None):
        if settings is None:
            settings = self.capture_settings()
        self.saved_settings = settings
        self.preset_label.set(name or "")

    def confirm_replace(self, action, replacement=None):
        try:
            current = self.capture_settings()
        except ValueError as error:
            return messagebox.askokcancel("Incomplete settings",
                                          f"{error}\n\nDiscard the incomplete edits and {action}?",
                                          default="cancel", parent=self)
        if current == self.saved_settings or current == replacement:
            return True
        answer = messagebox.askyesnocancel(
            "Save your settings?",
            f"Save your current changes before you {action}?\n\n"
            "Yes saves a preset. No continues. Cancel keeps editing.",
            default="cancel", parent=self,
        )
        return self.write_preset(current) if answer is True else answer is False

    def use_preset(self, settings, name):
        if not self.confirm_replace(f"load {name}", settings):
            return False
        self.preview_quality.set(settings.preview)
        self.preview_loop.set(settings.loop)
        self.adaptive = AdaptivePreview()
        if settings.subject_layers:
            existing = self.stored_subjects() if self.active_target == SUBJECT else tuple(self.subject_layers)
            self.subject_layers = [SubjectLayer(look, existing[i].box if i < len(existing) else None)
                                   for i, look in enumerate(settings.subject_layers)]
            self.layer_index = settings.active_layer
            self.box = self.subject_layers[self.layer_index].box
            look = with_settings(self.subject_layers[self.layer_index].look, global_dither=settings.look.global_dither,
                                 isolation=settings.look.isolation)
            self.set_look(look, target=SUBJECT, keep_frame_controls=False)
            self.change_target(clear=False)
        else:
            self.set_look(settings.look, target=settings.target, keep_frame_controls=False)
        self.remember_settings(name=name)
        self.status.set(f"Loaded {name}.")
        return True

    def apply_preset(self, _event):
        name = self.presets.get()
        self.presets.set("Apply a preset…")
        try:
            if name == FIRST_NAME:
                path = name_path(self.preset_folder, name)
                settings = load_settings(path) if path.is_file() else FIRST_PRESET
            else:
                look = PRESETS[name]
                settings = NexusPreset(look, default_target(look), self.preview_quality.get(), self.preview_loop.get())
            self.use_preset(settings, name)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not load preset", str(error), parent=self)

    def read_preset(self):
        path = filedialog.askopenfilename(parent=self, title="Load a Nexus preset",
                                          initialdir=self.preset_folder,
                                          filetypes=[("Nexus preset", "*.json")])
        if path:
            path = Path(path)
            try:
                settings = load_settings(path)
            except (OSError, ValueError) as error:
                messagebox.showerror("Could not load preset", str(error), parent=self)
                return
            self.use_preset(settings, path.stem)

    def write_preset(self, settings=None):
        try:
            if settings is None:
                settings = self.capture_settings()
        except ValueError as error:
            messagebox.showerror("Could not save preset", str(error), parent=self)
            return False
        name = simpledialog.askstring("Save preset", "Preset name", initialvalue=self.preset_label.get(),
                                      parent=self)
        if name is None:
            return False
        try:
            path = name_path(self.preset_folder, name)
            exists = path.exists()
            if exists and not messagebox.askyesno("Replace saved preset?",
                                                  f"Replace {path.stem} with these settings?",
                                                  default="no", parent=self):
                return False
            save_settings(path, settings, replace=exists)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save preset", str(error), parent=self)
            return False
        self.remember_settings(settings, path.stem)
        self.status.set(f"Saved {path.stem}.")
        return True


    def change_target(self, clear=True):
        if self.loading_clip:
            return
        if clear:
            self.box = None
        self.anchor = None
        self.corners.clear()
        self.stop_preview()
        automatic = self.target.get() == AUTO
        self.reset.configure(state="disabled" if automatic else "normal")
        self.update_subject_bar()
        state = "normal" if self.first is not None and self.ready_region() else "disabled"
        self.track_button.configure(state=state)
        self.look_button.configure(state=state)
        if self.first is None:
            return
        if automatic:
            self.request_frame(0, reason="Preparing preview…")
            return
        self.show(self.first)
        self.update_selection_guide()
        text = ("Click the surface corners: top left, top right, bottom right, bottom left."
                if self.target.get() == SURFACE else
                "Drag a rectangle around the subject you want to follow.")
        self.status.set(text)

    def schedule_refresh(self, *_):
        if not self.setting_look and self.refresh_job is None:
            self.refresh_job = self.after(65, self.flush_refresh)

    def flush_refresh(self):
        self.refresh_job = None
        self.refresh_current()

    def refresh_current(self):
        if self.clip is None or self.loading_clip or self.busy or self.compare.get():
            return
        if not self.ready_region():
            return
        if self.active_target == SUBJECT and self.box is None and self.displayed is None and not self.preview_playing:
            # Keep frame one interactive while the active layer is waiting for its box.
            return
        if self.preview_playing and self.preview_channel == "source":
            return
        if self.scrub_job is not None:
            self.after_cancel(self.scrub_job)
            self.scrub_job = None
        self.pause_preview()
        self.preview_channel = "source"
        self.request_frame(self.position)

    def change_preview_quality(self, _event=None):
        self.adaptive = AdaptivePreview()
        if self.clip is not None and not self.loading_clip and not self.busy and not self.preview_playing:
            if self.displayed is not None or self.target.get() == AUTO or self.compare.get():
                self.request_frame(self.position)

    def preview_edge(self):
        preset = self.preview_quality.get()
        if preset == "Auto":
            return self.adaptive.edge
        return PREVIEW_QUALITY[preset]

    def preview_look(self):
        self.toggle_play("source")

    def label(self, parent, size=10, color=TEXT, bold=False, **kwargs):
        return tk.Label(parent, bg=BG, fg=color, anchor="w", justify="left",
                        font=("Segoe UI", size, "bold" if bold else "normal"), **kwargs)

    def button(self, parent, text, command, state="normal"):
        return ttk.Button(parent, text=text, command=command, state=state,
                          style="Nexus.TButton")

    def browse(self):
        path = filedialog.askopenfilename(
            parent=self, title="Choose a video",
            filetypes=[("Video files", "*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv"),
                       ("All files", "*.*")],
        )
        if path:
            self.load(Path(path))

    def refresh_recent_menu(self):
        menu = self.recent_menu
        menu.delete(0, "end")
        entries = self.recent_files.read()
        if not entries:
            menu.add_command(label="No recent videos", state="disabled")
            return
        for path in entries:
            directory = str(path.parent)
            if len(directory) > 56:
                directory = "…" + directory[-55:]
            menu.add_command(label=f"{path.name}  ·  {directory}", command=lambda item=path: self.open_recent(item))
        menu.add_separator()
        menu.add_command(label="Clear history", command=self.clear_recent)

    def open_recent(self, path):
        if not path.is_file():
            self.status.set(f"Recent video has moved or is unavailable: {path.name}")
            return
        self.load(path)

    def clear_recent(self):
        try:
            self.recent_files.clear()
        except OSError as error:
            self.status.set(f"Could not clear recent files: {error}")

    def drop(self, event):
        if self.busy:
            return "refuse_drop"
        paths = self.tk.splitlist(event.data)
        if len(paths) != 1:
            self.status.set("Drop one video file at a time.")
            return "refuse_drop"
        self.load(Path(paths[0]))
        return event.action


    def load(self, path):
        if self.busy:
            return
        if not path.is_file():
            self.status.set("Choose a video file.")
            return
        self.stop_preview()
        self.loading_clip = True
        self.loading_path = path
        self.track_button.configure(state="disabled")
        self.look_button.configure(state="disabled")
        for widget in (self.scrubber, self.first_button, self.compare_button):
            widget.configure(state="disabled")
        self.begin_buffer("Opening video…")
        self.submit_preview("open", path)

    def accept_clip(self, clip, frame):
        self.loading_clip = False
        self.loading_path = None
        self.health.reset_clip()
        self.health.log("Clip opened", clip.path.name, size=f"{clip.width} × {clip.height}",
                        fps=round(clip.fps, 4), codec=clip.codec, frame_count=clip.frames)
        self.clip = clip
        self.adaptive = AdaptivePreview()
        self.source, self.first = clip.path, frame
        try:
            self.recent_files.remember(clip.path)
        except OSError as error:
            self.health.log("Recent files unavailable", str(error), severity="warning")
        self.subject_layers = [with_settings(layer, box=None) for layer in self.subject_layers]
        self.box = self.result = self.anchor = None
        self.compare.set(False)
        self.filename.set(f"{clip.path.name}   ·   {clip.width} × {clip.height}"
                          + (f"   ·   {clip.fps:g} fps" if clip.fps else ""))
        self.preview_button.configure(state="disabled")
        self.result_button.configure(state="disabled")
        self.set_timeline(0)
        self.scrubber.configure(state="normal" if clip.frames > 1 else "disabled")
        self.first_button.configure(state="normal")
        self.compare_button.configure(state="normal")
        self.change_target()

    def resize(self, _event):
        frame = self.displayed if self.displayed is not None else self.first
        self.show(frame, preview=self.displayed is not None)

    def show(self, frame, preview=False):
        canvas = self.canvas
        if not preview or self.canvas_picture is None or frame is None or self.selection is not None:
            canvas.delete("all")
            self.canvas_picture = None
            self.selection = None
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if frame is None:
            self.preview_bounds = None
            canvas.create_text(width / 2, height / 2 - 10, text="Drop a video here",
                               fill=TEXT, font=("Segoe UI", 23, "bold"))
            canvas.create_text(width / 2, height / 2 + 28, text="or click Open video",
                               fill=MUTED, font=("Segoe UI", 11))
            return
        source_h, source_w = frame.shape[:2]
        scale = min(width / source_w, height / source_h)
        w, h = max(1, int(source_w * scale)), max(1, int(source_h * scale))
        x, y = (width - w) // 2, (height - h) // 2
        self.preview_bounds = (x, y, w, h)
        pixels = frame if (source_w, source_h) == (w, h) else cv2.resize(frame, (w, h))
        rgb = cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB)
        ppm = f"P6\n{w} {h}\n255\n".encode() + rgb.tobytes()
        if self.canvas_picture is None:
            self.image = tk.PhotoImage(data=ppm, format="PPM")
            self.canvas_picture = canvas.create_image(x, y, image=self.image, anchor="nw")
        else:
            self.image.configure(data=ppm, format="PPM")
            canvas.coords(self.canvas_picture, x, y)
        if not preview:
            self.bounds = (x, y, w, h)
            if self.target.get() == SURFACE:
                points = [(x + cx * w / source_w, y + cy * h / source_h)
                          for cx, cy in self.corners]
                if len(points) >= 2:
                    line = points + points[:1] if len(points) == 4 else points
                    canvas.create_line(line, fill=ACCENT, width=2)
                for index, (px, py) in enumerate(points, 1):
                    canvas.create_oval(px - 4, py - 4, px + 4, py + 4, fill=ACCENT, outline="")
                    canvas.create_text(px + 11, py - 9, text=str(index), fill=ACCENT)
            elif self.active_target == SUBJECT:
                for i, layer in enumerate(self.subject_layers):
                    active = i == self.layer_index
                    box = self.box if active else layer.box
                    if box is None:
                        continue
                    bx, by, bw, bh = box
                    left, top = x+bx*w/source_w, y+by*h/source_h
                    color = ACCENT if active else "#AEBEFF"
                    item = canvas.create_rectangle(left, top, left+bw*w/source_w, top+bh*h/source_h,
                                                   outline=color, width=2 if active else 1)
                    canvas.create_text(left+4, top+3, anchor="nw", text=str(i+1), fill=color)
                    if active:
                        self.selection = item

    def point(self, event):
        x, y, w, h = self.bounds
        return max(x, min(event.x, x + w)), max(y, min(event.y, y + h))

    def press(self, event):
        if self.placing_tile and self.graphics_panel is not None and self.preview_bounds is not None:
            x, y, w, h = self.preview_bounds
            if x <= event.x <= x+w and y <= event.y <= y+h:
                self.placing_tile = False
                self.graphics_panel.look_panel.place(round(100*(event.x-x)/w), round(100*(event.y-y)/h))
            return
        if (self.first is None or self.busy or self.loading_clip or self.displayed is not None
                or self.target.get() == AUTO):
            return
        point = self.point(event)
        if point != (event.x, event.y):
            return
        if self.target.get() == SURFACE:
            self.add_corner(point)
            return
        self.anchor = point
        if self.selection:
            self.canvas.delete(self.selection)
        self.selection = self.canvas.create_rectangle(*point, *point, outline=ACCENT, width=2)

    def add_corner(self, point):
        if len(self.corners) == 4:
            self.corners.clear()
        x, y, w, h = self.bounds
        source_h, source_w = self.first.shape[:2]
        self.corners.append(((point[0] - x) * source_w / w, (point[1] - y) * source_h / h))
        self.refresh_corners()

    def undo_corner(self, _event):
        if (self.target.get() == SURFACE and self.corners and not self.busy
                and not self.loading_clip and self.displayed is None):
            self.corners.pop()
            self.refresh_corners()

    def refresh_corners(self):
        good = len(self.corners) == 4 and valid_quad(np.float32(self.corners))
        self.box = tuple(self.corners) if good else None
        for button in (self.track_button, self.look_button):
            button.configure(state="normal" if good else "disabled")
        if len(self.corners) < 4:
            names = ("top left", "top right", "bottom right", "bottom left")
            message = f"Click the {names[len(self.corners)]} corner."
        elif good:
            message = "Surface selected. Preview the effect or click Export video."
        else:
            message = "Choose four corners clockwise from top left. Right-click to undo."
        self.status.set(message)
        self.show(self.first)
        self.update_selection_guide()

    def drag(self, event):
        if self.anchor is not None and self.selection is not None:
            self.canvas.coords(self.selection, *self.anchor, *self.point(event))

    def release(self, event):
        if self.anchor is None:
            return
        x, y, w, h = self.bounds
        source_h, source_w = self.first.shape[:2]
        end_x, end_y = self.point(event)
        left, right = sorted((self.anchor[0], end_x))
        top, bottom = sorted((self.anchor[1], end_y))
        self.anchor = None
        x0, y0 = int((left - x) * source_w / w), int((top - y) * source_h / h)
        x1 = math.ceil((right - x) * source_w / w)
        y1 = math.ceil((bottom - y) * source_h / h)
        if x1 - x0 < 4 or y1 - y0 < 4 or min(right - left, bottom - top) < 4:
            self.status.set("Drag a larger rectangle around the target.")
        else:
            self.box = (x0, y0, x1 - x0, y1 - y0)
            self.track_button.configure(state="normal")
            self.look_button.configure(state="normal")
            self.status.set("Target selected. Click Play preview to see the look.")
        self.show(self.first)
        self.update_subject_bar()
        self.update_selection_guide()

    def start(self):
        if (self.busy or self.loading_clip or self.source is None
                or not self.ready_region()):
            return
        try:
            settings = self.capture_settings()
            look = settings.look
            subjects = self.tracked_layers()
            if any(item.look.mode == ARTWORK and not item.look.artwork for item in subjects):
                raise ValueError("Choose an image for each Image overlay subject layer.")
            if not subjects and look.mode == ARTWORK and not look.artwork:
                raise ValueError("Choose a PNG or JPG overlay first.")
        except ValueError as error:
            self.status.set(str(error))
            return
        self.stop_preview()
        planar = settings.target == SURFACE
        has_data = writes_tracking_data(look)
        suffix = ("dots" if look.mode == DOTS else "crt-streaks" if look.mode == CRT else
                  "ethereal-glow" if look.mode == ETHEREAL else "tracked" if has_data else
                  "soft-ascii" if look.mode == SOFT_ASCII else "ascii")
        stem = f"{self.source.stem}-{suffix}"
        candidate = self.source.with_name(f"{stem}.mp4")
        index = 2
        while candidate.exists() or (has_data and candidate.with_suffix(".csv").exists()):
            candidate = self.source.with_name(f"{stem}-{index}.mp4")
            index += 1
        path = filedialog.asksaveasfilename(
            parent=self, title="Save tracked video and its companion CSV" if has_data else "Save effect video",
            initialdir=candidate.parent, initialfile=candidate.name,
            defaultextension=".mp4", filetypes=[("MP4 video", "*.mp4")],
        )
        if not path:
            return
        if self.graphics_panel is not None:
            self.graphics_panel.close()
        if self.tracking_panel is not None:
            self.tracking_panel.close()
        if self.dither_panel is not None:
            self.dither_panel.close()
        self.graphics_button.configure(state="disabled")
        self.dither_button.configure(state="disabled")
        self.result = None
        self.busy = True
        self.update_subject_bar()
        self.cancel.clear()
        self.render_started = time.monotonic()
        self.render_last_sample = None
        self.render_stats = {"count": 0, "total": self.clip.frames, "elapsed": 0}
        self.last_render_look = look
        self.activity = "Preparing export"
        self.open_button.configure(state="disabled")
        self.recent_button.configure(state="disabled")
        self.settings_toggle.configure(state="disabled")
        for widget in (*self.setting_buttons, *self.setting_combos, self.look_button):
            widget.configure(state="disabled")
        self.track_button.configure(state="disabled")
        self.preview_button.configure(state="disabled")
        self.result_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        for widget in (self.scrubber, self.first_button, self.compare_button):
            widget.configure(state="disabled")
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.start(12)
        self.status.set("Preparing export…")
        Thread(target=self.render, args=(self.source, self.box, Path(path), look, planar, subjects)).start()
        self.after(70, self.poll)

    def render(self, source, box, destination, look, planar, subjects=()):
        def progress(count, total):
            self.events.put(("progress", (count, total, time.monotonic())))

        try:
            count, lost = export_track(
                source, box, destination, look, planar, self.cancel, progress,
                finalizing=lambda: self.events.put(("finalizing", None)), subjects=subjects,
                analysis_progress=lambda done, total: self.events.put(("analysis", (done, total))),
            )
        except Cancelled:
            self.health.log("Export cancelled", "Export was cancelled.", file=source.name, look=look.mode)
            self.events.put(("stop", "Tracking cancelled. No new export saved."))
        except Exception as error:
            detail = str(error) or type(error).__name__
            self.health.log("Export error", detail, severity="error", file=source.name,
                            look=look.mode, trace=traceback.format_exc(limit=8))
            self.events.put(("stop", f"Export failed: {detail}"))
        else:
            self.health.log("Export finished", destination.name, frames=count, tracking_gaps=len(lost), look=look.mode)
            self.events.put(("done", (destination, count, lost)))

    def poll(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except Empty:
                self.after(70, self.poll)
                return
            if kind == "progress":
                self.render_progress(*data)
                continue
            if kind == "analysis":
                if not self.cancel.is_set():
                    self.show_preparation("Analyzing footage", *data)
                continue
            if kind == "finalizing":
                if not self.cancel.is_set():
                    self.activity = "Finalizing export"
                    self.status.set("Finalizing MP4…" if not writes_tracking_data(self.last_render_look) else
                                    "Finalizing MP4 and tracking data…")
                continue
            self.busy = False
            self.progress.stop()
            self.render_stats["elapsed"] = time.monotonic() - self.render_started
            self.render_stats["eta"] = None
            self.activity = "Ready"
            self.open_button.configure(state="normal")
            self.recent_button.configure(state="normal")
            self.settings_toggle.configure(state="normal")
            for widget in self.setting_combos:
                widget.configure(state="readonly")
            for widget in self.setting_buttons:
                widget.configure(state="normal")
            self.reset.configure(state="disabled" if self.target.get() == AUTO else "normal")
            self.change_effect()
            self.scrubber.configure(state="normal" if self.clip.frames > 1 else "disabled")
            self.first_button.configure(state="normal")
            self.compare_button.configure(state="normal")
            self.look_button.configure(state="normal")
            self.track_button.configure(state="normal")
            self.cancel_button.configure(state="disabled")
            self.progress.configure(mode="determinate", value=100 if kind == "done" else 0)
            if kind == "done":
                self.result, self.count, self.lost = data
                self.render_stats["count"] = self.count
                self.preview_button.configure(state="normal")
                self.result_button.configure(state="normal")
                self.status.set(self.summary())
            else:
                self.status.set(data)
                if data.startswith("Export failed"):
                    self.inspector_button.configure(text="Inspector · Error")
            return


    def render_progress(self, count, total, now):
        elapsed = now - self.render_started
        previous = self.render_last_sample
        fps = self.render_stats.get("fps")
        if count > 1 and previous and count > previous[0]:
            sample = (count - previous[0]) / max(.001, now - previous[1])
            fps = sample if fps is None else .35 * sample + .65 * fps
        elif count > 1 and fps is None:
            fps = count / max(.001, elapsed)
        if not previous or count > previous[0]:
            self.render_last_sample = count, now
        eta = (total - count) / fps if total > count and fps else None
        self.render_stats = {"count": count, "total": total, "elapsed": elapsed,
                             "fps": fps, "eta": eta}
        if total > 0:
            if str(self.progress.cget("mode")) != "determinate":
                self.progress.stop()
            self.progress.configure(mode="determinate", value=min(99, 100 * count / total))
        if self.cancel.is_set():
            return
        if total and count >= total:
            self.activity = "Finalizing export"
            self.status.set("Finalizing MP4…" if not writes_tracking_data(self.last_render_look) else
                                    "Finalizing MP4 and tracking data…")
            return
        self.activity = "Rendering"
        message = f"Rendering {count:,}" + (f" / {total:,}" if total else " frames")
        if fps:
            message += f"  ·  {fps:.1f} fps"
        if eta is not None:
            message += f"  ·  about {clock(eta + 1)} left"
        self.status.set(message)

    def summary(self):
        duration = clock(self.render_stats.get("elapsed"))
        if not writes_tracking_data(self.last_render_look):
            return f"Saved {self.result.name} in {duration} · {self.count:,} frames."
        missing = len(self.lost)
        note = (f" No targets tracked on {missing:,} frames ({missing / self.count:.1%})." if missing else "")
        return f"Saved {self.result.name} and CSV in {duration} · {self.count:,} video frames." + note

    def request_cancel(self):
        self.cancel.set()
        self.cancel_button.configure(state="disabled")
        self.activity = "Cancelling export"
        self.status.set("Cancelling…")

    def play_preview(self):
        self.toggle_play("export")

    def timeline_length(self):
        if self.preview_channel == "export" and self.result is not None:
            return self.count
        return self.clip.frames if self.clip is not None else 0

    def set_timeline(self, frame):
        self.position = frame
        total = self.timeline_length()
        rate = (self.clip.fps or 30) if self.clip is not None else 30
        self.scrubber.configure(to=max(1, total - 1))
        self.timeline_value.set(frame)
        self.timeline_label.set(f"{clock(frame / rate)} / {clock(total / rate) if total else '—'}")

    def toggle_play(self, channel):
        if self.busy or self.loading_clip or self.clip is None:
            return
        if self.preview_playing and self.preview_channel == channel:
            self.pause_preview()
            self.status.set("Preview paused. Drag the timeline to inspect another frame.")
            return
        self.pause_preview()
        if self.preview_channel != channel:
            self.preview_channel = channel
            self.set_timeline(0)
        if self.timeline_length() and self.position >= self.timeline_length() - 1:
            self.set_timeline(0)
        self.preview_playing = True
        self.last_presented = None
        self.preview_clock = time.monotonic(), self.position
        button = self.preview_button if channel == "export" else self.look_button
        button.configure(text="Pause")
        self.request_frame(self.position, reason="Buffering preview…")

    def on_scrub(self, value):
        if self.clip is None or self.loading_clip or self.busy or self.timeline_length() < 2:
            return
        self.pause_preview()
        self.worker.invalidate()
        self.preview_token = None
        frame = min(self.timeline_length() - 1, max(0, round(float(value))))
        self.set_timeline(frame)
        if self.scrub_job is not None:
            self.after_cancel(self.scrub_job)
        self.scrub_job = self.after(110, self.finish_scrub)

    def finish_scrub(self):
        self.scrub_job = None
        self.request_frame(self.position, reason="Seeking to selected frame…")

    def return_first(self):
        if self.loading_clip or self.busy:
            return
        self.stop_preview()
        if self.target.get() == AUTO:
            self.request_frame(0, reason="Preparing preview…")
        elif self.first is not None:
            self.status.set(self.selection_hint.get())

    def toggle_original(self):
        if self.clip is None or self.loading_clip or self.busy:
            return
        self.pause_preview()
        self.preview_channel = "source"
        self.request_frame(self.position, reason="Updating preview…")

    def pause_preview(self):
        self.preview_playing = False
        self.preview_clock = None
        if self.play_job is not None:
            self.after_cancel(self.play_job)
            self.play_job = None
        self.look_button.configure(text="Play preview")
        self.preview_button.configure(text="Watch export")
        if self.activity == "Playing preview":
            self.activity = "Ready"
        self.preview_fps = None
        self.update_preview_badge("Paused", MUTED)

    def stop_preview(self):
        self.pause_preview()
        if self.scrub_job is not None:
            self.after_cancel(self.scrub_job)
            self.scrub_job = None
        if self.refresh_job is not None:
            self.after_cancel(self.refresh_job)
            self.refresh_job = None
        self.worker.request("reset")
        self.health.finish_wait("Preview reset")
        self.preview_token = None
        if self.preview_poll is not None:
            self.after_cancel(self.preview_poll)
            self.preview_poll = None
        self.end_buffer()
        self.preview_channel = "source"
        self.displayed = None
        self.preview_info.set("")
        self.set_timeline(0)
        self.show(self.first)
        self.update_selection_guide()

    def begin_buffer(self, text):
        if self.buffer_text != text:
            self.buffer_text = text
            self.activity = text.rstrip("…")
            self.status.set(text)
            self.update_preview_badge("Buffering", "#F9B65F")
        if str(self.progress.cget("mode")) != "indeterminate":
            self.progress.configure(mode="indeterminate", value=0)
            self.progress.start(12)

    def end_buffer(self):
        if not self.busy:
            if self.buffer_text is not None:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
                self.buffer_text = None
            self.activity = "Ready"

    def request_frame(self, frame, reason=None):
        self.play_job = None
        if self.clip is None or self.loading_clip or self.busy:
            return
        edge = self.preview_edge()
        if self.preview_channel == "export" and self.result is not None:
            scale = QUALITY[self.last_render_look.quality]
            width, height = (max(2, round(side*scale)) for side in (self.clip.width, self.clip.height))
            media = PreviewMedia(width+width%2, height+height%2, self.count, self.clip.fps)
            spec = PreviewSpec(self.result, edge=edge, media=media, use_proxy=self.use_preview_proxy.get())
        else:
            try:
                look = None if self.compare.get() else self.current_look()
                if look is not None:
                    look = with_settings(look, quality=Look().quality)
                planar = self.target.get() == SURFACE
                media = PreviewMedia(self.clip.width, self.clip.height, self.clip.frames, self.clip.fps)
                use_proxy = self.use_preview_proxy.get()
                subjects = self.tracked_layers() if look is not None else ()
                if use_proxy and look is not None and media.heavy:
                    if planar and self.box:
                        xs, ys = zip(*self.box)
                        extent = min(max(xs)-min(xs), max(ys)-min(ys))
                    else:
                        extent = min((min(layer.box[2:]) for layer in subjects), default=min(media.size))
                    use_proxy = extent * min(media.proxy_size)/min(media.size) >= 32
                selection = self.box if planar else None
                spec = PreviewSpec(self.source, look, selection, planar, edge, media, use_proxy,
                                   self.fast_tracking.get(), subjects)
            except ValueError as error:
                self.end_buffer()
                self.status.set(str(error))
                if self.preview_playing:
                    self.play_job = self.after(90, self.request_frame, frame)
                return
        if reason:
            self.begin_buffer(reason)
        self.submit_preview("frame", spec, frame)

    def submit_preview(self, command, *args):
        self.pending_frame = args[1] if command == "frame" else 0
        self.preview_token = self.worker.request(command, *args)
        self.pending_since = time.monotonic()
        if self.preview_poll is None:
            self.preview_poll = self.after(6 if self.preview_playing else 12, self.poll_preview)

    def poll_preview(self):
        self.preview_poll = None
        while True:
            try:
                token, kind, data = self.worker.replies.get_nowait()
            except Empty:
                break
            if token != self.preview_token:
                continue
            if kind == "progress":
                self.status.set(f"Buffering · tracking {data[0] + 1:,} / {data[1] + 1:,}")
                continue
            self.preview_token = None
            latency = time.monotonic() - self.pending_since
            details = {"media": self.worker.media_status, "frame": self.pending_frame+1}
            if kind == "frame" and self.health.wait is not None:
                details["stages_ms"] = {key: round(value) for key, value in data[2]["stages"].items()}
            self.health.finish_wait("Frame ready" if kind in ("frame", "open") else kind, **details)
            self.end_buffer()
            if kind == "open":
                self.accept_clip(*data)
            elif kind == "frame":
                self.preview_stats = latency * 1000
                self.show_preview_frame(data[0], data[1], latency, data[2])
            elif kind == "end" and self.preview_playing and self.preview_loop.get() and self.position > 0:
                self.restart_preview_loop()
            else:
                opening = self.loading_clip
                self.loading_clip = False
                self.pause_preview()
                if opening and self.clip is not None:
                    self.scrubber.configure(state="normal" if self.clip.frames > 1 else "disabled")
                    self.first_button.configure(state="normal")
                    self.compare_button.configure(state="normal")
                    state = "normal" if self.ready_region() else "disabled"
                    self.track_button.configure(state=state)
                    self.look_button.configure(state=state)
                if kind != "end":
                    self.inspector_button.configure(text="Inspector · Error")
                self.status.set("End of preview." if kind == "end" else f"Could not load frame: {data}")
                if kind != "end":
                    self.update_preview_badge("Preview error", "#FF6F72")
        if self.preview_token is not None and self.preview_poll is None:
            self.update_preview_wait()
            self.preview_poll = self.after(6 if self.preview_playing else 12, self.poll_preview)

    def update_preview_wait(self):
        elapsed = time.monotonic() - self.pending_since
        if elapsed <= .24:
            return
        stage = self.worker.phase
        self.health.pending(self.preview_token, self.pending_since, stage,
                            frame=self.pending_frame+1, look=self.active_mode, work=stage,
                            media=self.worker.media_status)
        if stage in ("proxy", "analysis"):
            counts = self.worker.proxy_progress if stage == "proxy" else self.worker.analysis_progress
            self.show_preparation(STAGES[stage], *(counts or (0, 0)))
        else:
            self.begin_buffer(f"Buffering · {STAGES.get(stage, 'Waiting for frame').lower()}…")

    def show_preparation(self, label, done, total):
        if not total:
            if self.busy:
                self.status.set(f"{label}…")
            else:
                self.begin_buffer(f"{label}…")
            return
        percentage = min(99, 100*done//total)
        text = f"{label} · {percentage}%"
        if self.buffer_text != text:
            self.buffer_text = text
            self.activity = label
            self.status.set(text)
            self.progress.stop()
            self.progress.configure(mode="determinate", value=percentage)

    def show_preview_frame(self, frame, image, latency, timing):
        previous = self.position
        self.displayed = image
        if self.box is None and self.active_target != AUTO:
            self.update_selection_guide()
        started = time.perf_counter()
        self.show(image, preview=True)
        display = (time.perf_counter() - started) * 1000
        height, width = image.shape[:2]
        fps = self.clip.fps or 30
        skipped = max(0, frame - previous - 1) if self.preview_playing else 0
        self.health.frame(frame, (width, height), timing, latency, display, skipped, self.preview_playing,
                          fps, self.active_mode)
        self.set_timeline(frame)
        total = self.timeline_length()
        track_lost = self.preview_channel == "export" and frame in self.lost
        label = "Export" if self.preview_channel == "export" else ("Original" if self.compare.get() else "Preview")
        if self.preview_channel == "source" and not self.ready_region():
            label = "Source preview · use First frame to select a target"
        position = f"frame {frame + 1:,}" + (f" / {total:,}" if total else "")
        self.status.set(f"{label}  ·  {position}" + ("  ·  No target tracked" if track_lost else ""))
        if self.preview_playing:
            now = time.monotonic()
            if self.last_presented is not None:
                speed = 1 / max(.001, now - self.last_presented)
                self.preview_fps = speed if self.preview_fps is None else .25 * speed + .75 * self.preview_fps
            else:
                self.preview_fps = None
            if self.last_presented is None or "proxy" in timing["stages"]:
                self.preview_clock = now, frame
            self.last_presented = now
            if total and frame + 1 >= total:
                if total > 1 and self.preview_loop.get():
                    self.activity = "Playing preview"
                    self.play_job = self.after(max(1, round(1000 / (self.clip.fps or 30))),
                                               self.restart_preview_loop)
                else:
                    self.pause_preview()
                    self.activity = "Ready"
            else:
                self.activity = "Playing preview"
                rate = self.clip.fps or 30
                if self.preview_quality.get() == "Auto" and "proxy" not in timing["stages"]:
                    work = sum(timing["stages"].get(name, 0.) for name in ("resize", "tracking", "manual", "effect"))
                    self.adaptive.observe((work + display) / 1000, rate)
                if self.can_skip_preview_frames():
                    start, origin = self.preview_clock
                    delay = max(1, round(1000 * (start + (frame + 1 - origin) / rate - now)))
                else:
                    delay = max(1, round((1 / rate - latency) * 1000))
                self.play_job = self.after(delay, self.advance_preview, frame + 1)
        self.preview_info.set(f"{width} × {height}")
        actual = self.preview_fps/fps if self.preview_fps is not None else None
        if not self.preview_playing:
            self.update_preview_badge("Paused", MUTED)
        elif actual is not None and actual < .60:
            self.update_preview_badge("Slow", "#FF6F72")
        elif skipped or (actual is not None and actual < .87) or latency*fps > 1.15:
            self.update_preview_badge("Strained", "#F9B65F")
        else:
            self.update_preview_badge("Smooth", "#73E6A8")

    def update_preview_badge(self, state=None, color=None):
        if state is not None:
            self.performance_state = state, color
        label, tone = self.performance_state
        light, fps = self.show_preview_health.get(), self.show_preview_fps.get()
        if light:
            text = f"● {label}"
            if self.preview_light.cget("text") != text:
                self.preview_light.configure(fg=tone, text=text)
            if not self.preview_light.winfo_manager():
                order = {"before": self.preview_rate} if self.preview_rate.winfo_manager() else {}
                self.preview_light.pack(side="left", **order)
        elif self.preview_light.winfo_manager():
            self.preview_light.pack_forget()
        if fps:
            rate = f"{self.preview_fps:.1f} fps" if self.preview_playing and self.preview_fps is not None else "— fps"
            if self.preview_rate.cget("text") != rate:
                self.preview_rate.configure(text=rate)
            if not self.preview_rate.winfo_manager():
                self.preview_rate.pack(side="left", padx=(6, 0))
        elif self.preview_rate.winfo_manager():
            self.preview_rate.pack_forget()
        if self.clip is not None and (light or fps):
            if not self.preview_badge.winfo_manager():
                self.preview_badge.place(relx=1, x=-10, y=10, anchor="ne")
        else:
            self.preview_badge.place_forget()

    def restart_preview_loop(self):
        self.play_job = None
        if self.preview_playing and self.preview_loop.get():
            self.preview_clock = time.monotonic(), 0
            self.last_presented = None
            self.request_frame(0)
        else:
            self.pause_preview()

    def can_skip_preview_frames(self):
        return self.skip_preview_frames.get() and (
            self.preview_channel == "export" or self.active_target == AUTO or self.compare.get())

    def advance_preview(self, next_frame):
        if self.can_skip_preview_frames() and self.preview_clock is not None:
            start, origin = self.preview_clock
            target = origin + int((time.monotonic() - start) * (self.clip.fps or 30))
            total = self.timeline_length()
            if total:
                # Catch up a little at a time. Large jumps can trigger expensive seek-and-track work.
                next_frame = min(total - 1, max(next_frame, min(next_frame+2, target)))
        self.request_frame(next_frame)

    def restart_preview(self):
        if self.busy:
            return
        if self.retired_worker is not None and self.retired_worker.thread.is_alive():
            self.status.set("The previous decoder is still stopping.")
            return
        self.health.finish_wait("Decoder restarted")
        self.health.log("Preview restart", "Preview decoder restarted.", frame=self.position+1)
        self.inspector_button.configure(text="Inspector")
        self.retired_worker = self.worker
        self.retired_worker.stop()
        self.worker = PreviewWorker(self.health.log)
        self.preview_token = None
        self.adaptive = AdaptivePreview()
        if self.play_job is not None:
            self.after_cancel(self.play_job)
            self.play_job = None
        if self.scrub_job is not None:
            self.after_cancel(self.scrub_job)
            self.scrub_job = None
        if self.loading_clip and self.loading_path is not None:
            self.begin_buffer("Opening video…")
            self.submit_preview("open", self.loading_path)
        elif self.clip is not None:
            if self.preview_playing:
                self.preview_clock = time.monotonic(), self.position
            self.request_frame(self.position, reason="Restarting preview…")

    def report_callback_exception(self, kind, error, trace):
        detail = str(error) or kind.__name__
        self.health.log("Interface error", detail, severity="error", frame=self.position+1,
                        trace="".join(traceback.format_exception(kind, error, trace, limit=8)))
        self.status.set("Nexus encountered an interface error. Open Inspector → Events for details.")
        self.inspector_button.configure(text="Inspector · Error")

    def open_result(self):
        try:
            os.startfile(self.result)
        except OSError as error:
            self.status.set(f"Could not open the MP4: {error}")

    def close(self):
        if self.busy:
            self.request_cancel()
        else:
            self.stop_preview()
            self.worker.stop()
            self.health.close()
            if self.inspector is not None:
                self.inspector.close()
            if self.graphics_panel is not None:
                self.graphics_panel.close()
            if self.tracking_panel is not None:
                self.tracking_panel.close()
            if self.dither_panel is not None:
                self.dither_panel.close()
            self.destroy()


if __name__ == "__main__":
    app = TrackingApp()
    if len(sys.argv) == 2:
        app.update_idletasks()
        app.load(Path(sys.argv[1]))
    app.mainloop()
