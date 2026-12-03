"""Bounded in-memory preview telemetry and an asynchronous local event log."""

from collections import deque
from datetime import datetime
import json
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic

from preview_proxy import runtime_folder


STAGES = {
    "open": "Opening video", "setup": "Opening decoder", "proxy": "Preparing preview copy",
    "seek": "Seeking", "decode": "Decoding", "resize": "Resizing",
    "tracking": "Tracking", "analysis": "Analyzing footage", "matting": "AI person isolation", "manual": "Decoding and tracking", "effect": "Drawing effects",
    "display": "Drawing preview", "queue": "Waiting for preview update", "idle": "Waiting for frame",
}
LOG_LIMIT = 384 * 1024


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def numbered(stages):
    return {name: int(round(ms)) for name, ms in stages.items()}


class SessionHealth:
    def __init__(self, folder=None):
        self.samples = deque(maxlen=180)
        self.events = deque(maxlen=160)
        self.lock = Lock()
        self.log_queue = Queue(maxsize=96)
        self.done = Event()
        self.log_folder = Path(folder) if folder is not None else runtime_folder() / "logs"
        self.log_path = None
        self.dropped = self.buffer_count = self.seek_count = self.errors = 0
        self.buffer_ms = 0.
        self.wait = None
        self.last_slow = float("-inf")
        self.last_problem = "—"
        self.last_issue = None
        self.writer = Thread(target=self.write_log, daemon=True, name="Nexus event log")
        self.writer.start()

    def write_log(self):
        try:
            self.log_folder.mkdir(parents=True, exist_ok=True)
            filename = datetime.now().strftime("nexus-preview-%Y%m%d-%H%M%S-%f.jsonl")
            path = self.log_folder / filename
            with path.open("x", encoding="utf-8") as file:
                self.log_path = path
                previous = sorted(self.log_folder.glob("nexus-preview-????????-??????-??????.jsonl"), reverse=True)
                for old in previous[12:]:
                    try:
                        old.unlink()
                    except OSError:
                        pass
                written = 0
                while not self.done.is_set() or not self.log_queue.empty():
                    try:
                        item = self.log_queue.get(timeout=.25)
                    except Empty:
                        continue
                    line = json.dumps(item, ensure_ascii=False, default=str) + "\n"
                    size = len(line.encode("utf-8"))
                    if written + size > LOG_LIMIT:
                        file.seek(0)
                        file.truncate()
                        written = 0
                    file.write(line)
                    file.flush()
                    written += size
        except OSError:
            self.log_path = None

    def log(self, event, message, severity="info", **context):
        record = {"time": timestamp(), "event": event, "severity": severity, "message": message,
                  "context": context}
        with self.lock:
            self.events.append(record)
            if severity == "error":
                self.errors += 1
                self.last_issue = message
            if severity in ("warning", "error"):
                self.last_problem = message
        try:
            self.log_queue.put_nowait(record)
        except Full:
            pass

    def pending(self, token, since, stage, **context):
        elapsed = monotonic() - since
        if elapsed < .24:
            return
        if self.wait is None or self.wait[0] != token:
            self.finish_wait("Superseded")
            self.wait = token, since, stage, False
            if stage != "proxy":
                self.buffer_count += 1
                self.log("Buffering", f"Waiting for {STAGES.get(stage, stage).lower()}.", **context)
        if elapsed >= 8 and not self.wait[3]:
            self.wait = token, since, self.wait[2], True
            self.log("Long wait", f"{STAGES.get(stage, stage)} has taken more than 8 seconds.",
                     severity="warning", **context)

    def finish_wait(self, outcome, **context):
        if self.wait is None:
            return
        _, start, stage, _ = self.wait
        self.wait = None
        duration = (monotonic() - start) * 1000
        if stage != "proxy":
            self.buffer_ms += duration
            self.log("Buffer ended", outcome, milliseconds=round(duration), **context)

    def frame(self, frame, dimensions, timing, latency, display, dropped, playback, fps, look):
        worker = timing["worker_ms"]
        delay = max(0., latency*1000 - worker)
        stages = timing["stages"] | {"display": display, "queue": delay}
        total = latency*1000 + display
        relevant = {name: value for name, value in stages.items() if name != "proxy"}
        slowest = max(relevant, key=relevant.get) if relevant else "idle"
        sample = {
            "frame": frame+1, "size": dimensions, "look": look, "media": timing["media"],
            "total_ms": round(total, 1), "stages_ms": numbered(stages), "bottleneck": slowest,
            "frames_read": timing["frames_read"], "seeks": timing["seeks"], "skipped": dropped,
        }
        self.samples.append(sample)
        self.dropped += dropped
        self.seek_count += sample["seeks"]
        now = monotonic()
        if (playback and "proxy" not in stages and total >= max(85, 2700/max(1., fps))
                and now-self.last_slow >= 1.8):
            self.last_slow = now
            self.log("Slow preview frame", f"{STAGES[slowest]} was the largest delay ({round(total)} ms total).",
                     severity="warning", frame=sample["frame"], look=look, media=sample["media"],
                     size=sample["size"], stages_ms=sample["stages_ms"], seeks=sample["seeks"],
                     frames_read=sample["frames_read"], skipped=dropped)
        return sample

    def reset_clip(self):
        self.finish_wait("Loaded another clip")
        self.samples.clear()
        self.dropped = self.buffer_count = self.seek_count = 0
        self.buffer_ms = 0.
        self.last_slow = float("-inf")

    def events_snapshot(self):
        with self.lock:
            return list(self.events)

    def report(self, context):
        return {"generated": timestamp(), "context": context, "recent_frames": list(self.samples),
                "events": self.events_snapshot(), "totals": {
                    "skipped_frames": self.dropped, "seeks": self.seek_count, "buffers": self.buffer_count,
                    "buffer_ms": round(self.buffer_ms), "errors": self.errors,
                }}

    def close(self):
        self.done.set()
        self.writer.join(timeout=.45)
