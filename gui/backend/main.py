"""FastAPI backend for the mrz rPPG dashboard (offline analysis).

Local single-user tool: the /analyze endpoint runs the pipeline
synchronously and returns the full result in one response. Generated
plot PNGs and the run log are written under runs/<run_id>/ and served
back as static files.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
import threading
import uuid
from pathlib import Path

from fastapi import (
    FastAPI,
    File,
    HTTPException,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from rppg_core import analyze
from rppg_core.device import list_serial_ports
from rppg_core.live import LiveSession
from rppg_core.remote_live import (
    FrameDecodeError,
    RemoteLiveSession,
    SourceFrameCamera,
    decode_envelope,
    decode_frame,
)
from rppg_core.live_eval import evaluate_live_recording

# Repo-root imports for the migration engine (adapts the existing backend;
# does not duplicate routes). engine/ and research/ live at the repo root.
import sys as _sys
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

from engine.integration.inference_service import InferenceService, InferenceRequest  # noqa: E402
from engine.integration.config_manager import default_inference_config  # noqa: E402
from research.backends.base import RecordingInput  # noqa: E402
from engine.acquisition.camera import Camera, CameraError  # noqa: E402
from engine.acquisition.face_tracking import FaceTracker  # noqa: E402
from engine.acquisition.roi_extraction import ROIEtractor  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent.parent
RUNS_DIR = BASE_DIR / "runs"
RUNS_DIR.mkdir(exist_ok=True)

VIDEO_SUFFIXES = {".avi", ".mp4", ".mov", ".mkv"}
MAX_VIDEO_BYTES = 512 * 1024 * 1024
MAX_CSV_BYTES = 20 * 1024 * 1024

# --------------------------------------------------------------------------- #
# Migration session state (Phase 9). Single-user research tool: sessions live
# in memory for the lifetime of the process. A session owns one Camera, one
# FaceTracker, one ROIExtractor, and the accumulated traces; inference is run
# on demand against those traces via the unified InferenceService.
# --------------------------------------------------------------------------- #

_inference_service = InferenceService()
_sessions: dict[str, dict] = {}


def _new_session_id() -> str:
    return f"sess_{uuid.uuid4().hex[:12]}"


def _cascade_path() -> str:
    """Absolute path to the Haar cascade (never CWD-relative)."""
    import cv2  # noqa: PLC0415
    return cv2.data.haarcascades + "haarcascade_frontalface_default.xml"


def _copy_limited(upload: UploadFile, destination: Path, limit: int) -> None:
    total = 0
    with destination.open("wb") as output:
        while chunk := upload.file.read(1024 * 1024):
            total += len(chunk)
            if total > limit:
                output.close()
                destination.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="Uploaded file exceeds the size limit.")
            output.write(chunk)

app = FastAPI(title="mrz rPPG dashboard", version="0.1.0")

# In deployment the built frontend is served from this same app (same origin), so
# no CORS is needed. CORS is only added for the Vite development server, whose
# port is not fixed (5173, 5174, ... when the first port is taken).
_DEV_ORIGIN_RE = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_DEV_ORIGIN_RE,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _new_run_id() -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{stamp}_{uuid.uuid4().hex[:6]}"


def _run_dir(run_id: str) -> Path:
    # Resolve and guard against path traversal in the run id.
    path = (RUNS_DIR / run_id).resolve()
    if RUNS_DIR.resolve() not in path.parents:
        raise HTTPException(status_code=400, detail="Invalid run id.")
    return path


def _result_payload(run_id: str, summary: dict) -> dict:
    plots = summary.get("plots", [])
    return {
        "run_id": run_id,
        "summary": summary,
        "plot_urls": [f"/api/runs/{run_id}/files/{name}" for name in plots],
        "log_url": (
            f"/api/runs/{run_id}/files/{summary['log']}"
            if summary.get("log")
            else None
        ),
    }


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/config")
def get_config() -> dict:
    """Engine snapshot: available backends/algorithms and their availability."""
    return _inference_service.available_engines()


@app.get("/api/engine/methods")
def engine_methods(engine: str = "rsbvp_reference") -> dict:
    """List algorithms supported by one engine (rsbvp_reference, rsbvp_toolbox_adapter)."""
    engines = _inference_service.available_engines()
    key = engine if engine in engines else None
    if key is None:
        raise HTTPException(
            status_code=404,
            detail=f"unknown engine {engine!r}; available: {sorted(engines)}",
        )
    return {
        "engine": key,
        "algorithms": engines[key]["algorithms"],
        "available": engines[key]["available"],
        "engine_version": engines[key]["engine_version"],
    }


@app.post("/api/session/start")
def session_start(camera_index: int = 0) -> dict:
    """Start a live acquisition session (camera + face tracking + ROI extraction).

    Returns a session id; use /api/session/status to poll and /api/session/stop
    to finish. Camera is opened lazily on first frame push; here we allocate
    the tracker/extractor so configuration errors surface immediately.
    """
    session_id = _new_session_id()
    try:
        face_tracker = FaceTracker(cascade_path=_cascade_path())
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"could not initialize face tracker: {exc}",
        ) from exc
    camera = Camera(source=camera_index)
    try:
        camera.open()
    except CameraError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    camera.start()
    _sessions[session_id] = {
        "camera": camera,
        "face_tracker": face_tracker,
        "roi_extractor": ROIEtractor(),
        "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "camera_index": camera_index,
    }
    return {
        "session_id": session_id,
        "camera_opened": camera.is_opened(),
        "camera_index": camera_index,
    }


@app.post("/api/session/stop")
def session_stop(session_id: str) -> dict:
    """Stop a live acquisition session and release the camera."""
    session = _sessions.pop(session_id, None)
    if session is None:
        raise HTTPException(status_code=404, detail=f"session {session_id!r} not found")
    camera: Camera = session["camera"]
    camera.stop()
    result: ROIExtractionResult = session["roi_extractor"].result()
    traces = result.traces()
    timestamps = result.sample_timestamps()
    return {
        "session_id": session_id,
        "stopped": True,
        "total_frames": result.total_frames,
        "roi_valid_counts": result.roi_valid_counts,
        "roi_invalid_counts": result.roi_invalid_counts,
        "traces": {name: traces[name].tolist() for name in traces if len(traces[name])},
        "timestamps": {name: timestamps[name].tolist() for name in timestamps},
    }


@app.get("/api/session/status")
def session_status(session_id: str) -> dict:
    """Live session status: camera, face tracking, ROI validity, sampling rate."""
    session = _sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"session {session_id!r} not found")
    camera: Camera = session["camera"]
    face_tracker: FaceTracker = session["face_tracker"]
    roi_extractor: ROIEtractor = session["roi_extractor"]
    result = roi_extractor.result()
    cam_status = camera.status()
    return {
        "session_id": session_id,
        "camera": {
            "opened": cam_status.opened,
            "fps": cam_status.fps,
            "dropped_frames": cam_status.dropped_frames,
            "total_frames": cam_status.total_frames,
            "buffer_size": cam_status.buffer_size,
            "error": cam_status.error,
        },
        "face_tracking": {
            "lost_consecutive": face_tracker._lost_streak,
            "face_lost": face_tracker._lost_streak >= face_tracker.lost_consecutive_frames,
        },
        "roi": {
            "total_frames": result.total_frames,
            "valid_counts": result.roi_valid_counts,
            "invalid_counts": result.roi_invalid_counts,
        },
    }


@app.post("/api/inference")
def inference(
    algorithm: str = "POS",
    session_id: str | None = None,
    engine: str = "rsbvp_reference",
    window_seconds: float = 12.0,
    step_seconds: float = 6.0,
) -> dict:
    """Run unified inference (Phase 3).

    Traces come from either a live session (session_id) or, when omitted,
    from a default synthetic probe so the endpoint is always exercisable.
    Returns one BenchmarkRecord per window as JSON.
    """
    use_subprocess = engine == "rppg_toolbox"
    recording = None

    if session_id is not None:
        session = _sessions.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"session {session_id!r} not found")
        result: ROIExtractionResult = session["roi_extractor"].result()
        roi_name = "forehead"
        traces = result.traces()
        timestamps = result.sample_timestamps()
        if roi_name not in traces or len(traces[roi_name]) < 8:
            raise HTTPException(
                status_code=400,
                detail=f"no usable forehead trace in session {session_id!r} "
                       f"(need >= 8 samples, got {len(traces.get(roi_name, []))})",
            )
        from research.backends.base import RecordingInput as _RI  # noqa: PLC0415
        fs = float(1.0 / _median_gap(timestamps[roi_name])) if len(timestamps[roi_name]) >= 2 else 30.0
        recording = _RI(
            recording_id=session_id,
            timestamps_s=timestamps[roi_name],
            rois={roi_name: traces[roi_name]},
            sampling_rate_hz=fs,
        )
    else:
        # No live session: run a deterministic synthetic probe so the endpoint
        # is exercisable without a camera. Result is labelled as a probe.
        import numpy as _np
        rng = _np.random.default_rng(7)
        t = _np.arange(600) / 30.0
        pulse = _np.sin(2 * _np.pi * 1.0 * t) * 0.1 + 1.0
        rgb = _np.stack([pulse, pulse * 0.9, pulse * 0.8], axis=1)
        recording = RecordingInput(
            recording_id="probe",
            timestamps_s=t,
            rois={"forehead": rgb},
            sampling_rate_hz=30.0,
        )

    config = default_inference_config(
        algorithm=algorithm,
        engine=engine,
        engine_version=(
            _inference_service.adapter.info().pinned_commit
            if use_subprocess else "1.0.0"
        ),
        window_seconds=window_seconds,
        step_seconds=step_seconds,
    )
    req = InferenceRequest(
        recording=recording,
        algorithm=algorithm,
        config=config,
        session_id=session_id or "probe",
        use_toolbox_subprocess=use_subprocess,
        toolbox_backend=None,  # subprocess path requires an external toolbox backend
    )
    resp = _inference_service.infer(req)
    return {
        "session_id": session_id or "probe",
        "algorithm": algorithm,
        "engine": engine,
        "windows_total": resp.windows_total,
        "windows_with_measurement": resp.windows_with_measurement,
        "windows_rejected": resp.windows_rejected,
        "rejection_reasons": resp.rejection_reasons,
        "latency_s": resp.latency_s,
        "errors": resp.errors,
        "records": [r.to_dict(include_waveform=False) for r in resp.records],
    }


@app.post("/api/research/benchmark")
def research_benchmark(
    algorithm: str = "POS",
    backend: str = "rsbvp_native",
    fixture: str = "tests/fixtures/rppg_rgb_fixture.csv",
) -> dict:
    """Run a standardized research benchmark on a trace fixture (Phase 6).

    Delegates to research/backends/benchmark.py CLI logic in-process. No
    datasets are downloaded; the fixture must already be present.
    """
    import csv
    import numpy as _np
    from pathlib import Path as _Path
    from research.backends.benchmark import _read_trace  # noqa: PLC0415
    from research.backends import registry as _registry  # noqa: PLC0415

    fixture_path = _Path(fixture)
    if not fixture_path.is_absolute():
        fixture_path = _REPO_ROOT / fixture_path
    if not fixture_path.exists():
        raise HTTPException(status_code=404, detail=f"fixture not found: {fixture}")

    try:
        recording, _drop, _reference_rows = _read_trace(fixture_path, "bench-rec", None)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"cannot read fixture: {exc}") from exc

    try:
        be = _registry.get_backend(backend)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    usable, reason = be.available()
    if not usable:
        raise HTTPException(status_code=503, detail=f"backend {backend} unavailable: {reason}")

    run = be.run(recording, algorithms=[algorithm])
    records = [r.to_dict(include_waveform=False) for r in run.records]
    from research.backends.metrics import availability_summary  # noqa: PLC0415
    return {
        "fixture": str(fixture_path),
        "backend": backend,
        "algorithm": algorithm,
        "records": records,
        "availability": availability_summary(run.records),
        "latency_s": run.latency_s,
        "warnings": run.warnings,
    }


@app.post("/api/anemia/analyze")
def anemia_analyze() -> dict:
    """Anemia image QA (Phase 8).

    Independent of the rPPG-Toolbox. Returns software QA only: image usability,
    mask validation, and rejection reasons. No hemoglobin estimation, no
    diagnosis, no prediction model.
    """
    from gui.anemia_core.image_features import assess_image  # noqa: PLC0415
    from gui.anemia_core.quality import QA_Verdict  # noqa: PLC0415

    # No image is supplied in this endpoint skeleton; return the contract
    # and available QA checks so the frontend can drive file uploads.
    return {
        "module": "anemia_research",
        "independent_of_toolbox": True,
        "checks": [
            "image_unreadable", "image_too_small", "expected_color_image",
            "non_finite_pixels", "low_illumination", "overexposed",
            "underexposed", "excessive_clipping", "low_sharpness",
            "possible_motion_blur", "mask_missing", "mask_not_2d",
            "mask_shape_mismatch", "mask_too_small", "mask_covers_full_frame",
            "annotation_not_researcher_reviewed", "image_hash_mismatch",
        ],
        "no_claims": [
            "hemoglobin", "diagnosis", "screening", "risk_score",
        ],
        "note": "Upload a conjunctiva/nailbed image with a researcher-reviewed "
                "mask to run QA; this endpoint skeleton reports available checks only.",
    }


def _median_gap(timestamps) -> float:
    import numpy as _np
    t = _np.asarray(timestamps, dtype=float)
    if len(t) < 2:
        return float("nan")
    return float(_np.median(_np.diff(t)))


@app.get("/api/results")
def get_results(session_id: str) -> dict:
    """Return the latest accumulated traces + ROI accounting for a session."""
    session = _sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"session {session_id!r} not found")
    result: ROIExtractionResult = session["roi_extractor"].result()
    traces = result.traces()
    timestamps = result.sample_timestamps()
    return {
        "session_id": session_id,
        "total_frames": result.total_frames,
        "roi_valid_counts": result.roi_valid_counts,
        "roi_invalid_counts": result.roi_invalid_counts,
        "traces": {name: traces[name].tolist() for name in traces},
        "timestamps": {name: timestamps[name].tolist() for name in timestamps},
    }


@app.post("/api/analyze")
def analyze_upload(
    video: UploadFile = File(...),
    csv: UploadFile | None = File(None),
) -> dict:
    """Analyze an uploaded video (+ optional CMS50D CSV)."""
    suffix = Path(video.filename or "").suffix.lower()
    if suffix not in VIDEO_SUFFIXES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video type '{suffix}'. Use one of {sorted(VIDEO_SUFFIXES)}.",
        )

    run_id = _new_run_id()
    run_dir = _run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)

    video_path = run_dir / f"input{suffix}"
    _copy_limited(video, video_path, MAX_VIDEO_BYTES)

    csv_path = None
    if csv is not None and csv.filename:
        csv_path = run_dir / "input.csv"
        _copy_limited(csv, csv_path, MAX_CSV_BYTES)

    return _run_analysis(run_id, run_dir, video_path, csv_path)


def _run_analysis(run_id, run_dir, video_path, csv_path) -> dict:
    try:
        summary = analyze(
            str(video_path),
            csv_path=str(csv_path) if csv_path else None,
            out_dir=str(run_dir),
        )
    except Exception as exc:
        logging.exception("Analysis failed for run %s", run_id)
        # Do not expose server filesystem paths or implementation details.
        raise HTTPException(status_code=500, detail="Analysis failed; consult the local server log.") from exc
    return _result_payload(run_id, summary)


@app.get("/api/runs")
def list_runs() -> list[dict]:
    runs = []
    for path in sorted(RUNS_DIR.glob("*/"), reverse=True):
        if path.name.startswith("_"):
            continue
        plots = sorted(p.name for p in path.glob("*.png"))
        if not plots:
            continue
        runs.append({"run_id": path.name, "n_plots": len(plots)})
    return runs


@app.get("/api/runs/{run_id}/files/{name:path}")
def get_run_file(run_id: str, name: str) -> FileResponse:
    # name may include a subfolder (e.g. "offline/plot_01.png").
    run_dir = _run_dir(run_id)
    file_path = (run_dir / name).resolve()
    if run_dir not in file_path.parents or not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(file_path)


# ============================================================
# Live mode
# ============================================================

@app.get("/api/devices")
def list_devices() -> dict:
    """Serial ports (for the optional CMS50D) + default camera hint.

    Cameras are not opened here (that would trigger an OS permission prompt
    on every poll); the UI defaults to index 0 and can override.
    """
    ports = list_serial_ports()
    return {
        "serial_ports": ports,
        "cms_candidate": next((p["device"] for p in ports if p["candidate"]), None),
        "default_camera_index": 0,
    }


def _browser_source_label(cfg: dict) -> str:
    """Human-readable name for the device the frames came from (for the record)."""
    label = (cfg.get("camera_label") or "").strip()
    return label[:120] if label else "browser camera"


@app.websocket("/ws/live")
async def live_ws(ws: WebSocket) -> None:
    """Stream live rPPG (and optional CMS50D) state to the browser.

    Two camera sources are supported, chosen by the client in its first message:

    ``camera_source: "browser"`` (what the bundled interface sends)
        The camera on **the device that opened the page** is used. The browser
        acquires it with ``getUserMedia`` and streams frames over this websocket
        (binary JPEG/PNG frames, or ``{"type": "frame", "data": "<base64>"}``).
        Nothing is read from the machine running the server. This is what makes
        a phone or a second laptop measure *its* camera instead of the host's.

    ``camera_source: "host"``
        Legacy behaviour: OpenCV opens ``camera_index`` on the server machine.
        Kept for local-only research runs where that is intentional.

    Message flow (server -> client): ``started``, then repeated ``frame``
    messages with the live state and a JPEG preview, then ``done`` (with
    segments/evaluation when recording). The client may send
    ``{"action": "stop"}`` at any time.

    Frame payloads are processed in memory. With ``record`` on, the server keeps
    the same local AVI + sync CSV it keeps for a host camera, inside that run's
    directory only.
    """
    await ws.accept()
    session: LiveSession | None = None
    stop = threading.Event()  # shared with the capture thread
    source: SourceFrameCamera | None = None

    # Preview streaming rate (decoupled from the ~30 FPS processing loop).
    stream_fps = 15

    try:
        cfg = await ws.receive_json()
        camera_source = str(cfg.get("camera_source") or "browser").strip().lower()
        if camera_source not in ("browser", "host"):
            raise ValueError(
                f"Unknown camera_source '{cfg.get('camera_source')}'; use 'browser' or 'host'."
            )
        camera_index = int(cfg.get("camera_index", 0))
        serial_port = cfg.get("serial_port") or None
        duration = cfg.get("duration")  # seconds, or None for unbounded
        record = bool(cfg.get("record", False))
        # segment_mode = 2-min "motion segment" behaviour; off = original 30s.
        segment_mode = bool(cfg.get("segment_mode", False))

        record_path = None
        run_id = None
        run_dir = None
        if record:
            run_id = _new_run_id()
            run_dir = _run_dir(run_id)
            run_dir.mkdir(parents=True, exist_ok=True)
            record_path = run_dir / "live_input.avi"
            if camera_source == "browser":
                note = run_dir / "live_source.txt"
                note.write_text(
                    f"camera_source=browser\nlabel={_browser_source_label(cfg)}\n"
                    "note=frames came from the browser that opened the dashboard, not "
                    "from the machine running this server\n",
                    encoding="utf-8",
                )

        loop = asyncio.get_running_loop()

        if camera_source == "browser":
            source = SourceFrameCamera()
            # The processing loop blocks on read(); give it a moment to receive
            # the first frame before starting, so the "started" message is
            # honest about opening the capture.
            session = RemoteLiveSession(
                camera_index=0,
                serial_port=serial_port,
                record_path=record_path,
                segment_mode=segment_mode,
                source=source,
            )
            # open() runs in a worker thread: it waits (briefly) for a frame.
        else:
            session = LiveSession(
                camera_index=camera_index,
                serial_port=serial_port,
                record_path=record_path,
                segment_mode=segment_mode,
            )
        # Watch for client messages: "stop", and (browser source) incoming frames.
        async def _watch_client() -> None:
            try:
                while not stop.is_set():
                    message = await ws.receive()
                    if message.get("type") == "websocket.disconnect":
                        stop.set()
                        return
                    data = message.get("bytes")
                    if data:
                        try:
                            if source is not None:
                                source.push(decode_frame(data))
                        except FrameDecodeError:
                            # A single bad frame must not end the session; the
                            # next good one continues the measurement.
                            continue
                        continue
                    text = message.get("text")
                    if not text:
                        continue
                    try:
                        payload = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(payload, dict):
                        if payload.get("action") == "stop":
                            stop.set()
                            return
                        if source is not None:
                            try:
                                frame_bytes = decode_envelope(payload)
                            except FrameDecodeError:
                                continue
                            if frame_bytes is not None:
                                try:
                                    source.push(decode_frame(frame_bytes))
                                except FrameDecodeError:
                                    continue
            except Exception:
                stop.set()



        await ws.send_json({
            "type": "started",
            "camera_source": camera_source,
            "camera_label": _browser_source_label(cfg) if camera_source == "browser" else None,
            "cms_connected": session.cms_connected,
            "cms_streaming": session.cms_streaming,
            "cms_error": session.cms_error,
            "serial_port": serial_port,
            "recording": bool(record_path),
            "segment_mode": session.segment_mode,
        })

        # Start receiving client messages BEFORE opening the session: for a
        # browser camera the first frame has to arrive while open() waits for
        # it, otherwise opening could only ever time out.
        watcher = asyncio.create_task(_watch_client())
        try:
            session = await loop.run_in_executor(None, session.open)
        except Exception:
            stop.set()
            watcher.cancel()
            raise
        # Run the capture+processing loop in its own thread so the motion/RGB
        # buffers fill at the camera's ~30 FPS (matching the scripts), while we
        # stream the preview to the browser at a lower, throttled rate.
        capture_future = loop.run_in_executor(
            None, session.run_capture, stop, duration
        )

        last_streamed_index = -1
        try:
            while not capture_future.done():
                await asyncio.sleep(1.0 / stream_fps)
                state = session._last_state
                if state is None:
                    continue
                # Skip when the capture thread has not produced a new frame
                # since our last send (it may run below stream_fps on slower
                # machines); avoids re-encoding+resending an identical frame.
                idx = state.get("frame_index")
                if idx == last_streamed_index:
                    continue
                last_streamed_index = idx
                # Encode the JPEG preview in the thread pool, NOT on the event
                # loop. JPEG + base64 is CPU-heavy; doing it inline here would
                # block every websocket send and starve the ~30 FPS capture
                # thread of GIL time (the script's cv2.imshow is ~free, so this
                # is the main gap vs the native GUI).
                out = dict(state)
                out["frame"] = await loop.run_in_executor(
                    None, session.encode_last_preview
                )
                out["camera_source"] = camera_source
                await ws.send_json(out)
        finally:
            stop.set()
            watcher.cancel()
            await capture_future  # let the capture loop finish cleanly

        if session._capture_error:
            await ws.send_json({"type": "error", "detail": session._capture_error})

        # Flush + close the recording (CSV and video writer) BEFORE reading it
        # back. Both are buffered and only guaranteed on disk after close();
        # running the evaluation / offline analysis first would read a partial
        # or empty file (the 30s sync CSV came back empty -> pandas
        # "No columns to parse from file"). close() is idempotent, so the
        # finally-block call below is a harmless no-op.
        if session is not None and record_path is not None:
            await asyncio.get_running_loop().run_in_executor(None, session.close)

        done_msg = {"type": "done", "camera_source": camera_source}
        if session is not None and session.segment_mode:
            done_msg["segments"] = session.segment_summaries()
            # Persist the motion-segment HR summary CSV (2-min script parity).
            if run_dir is not None:
                try:
                    session.write_segment_summary_csv(
                        run_dir / "live_motion_segment_summary.csv"
                    )
                except Exception:
                    pass

        # Post-recording metric evaluation (only when we recorded a CSV).
        if record_path is not None and run_dir is not None:
            csv_path = run_dir / "live_input_sync.csv"
            if csv_path.exists():
                try:
                    loop = asyncio.get_running_loop()
                    eval_result = await loop.run_in_executor(
                        None,
                        lambda: evaluate_live_recording(str(csv_path), str(run_dir)),
                    )
                    eval_result["run_id"] = run_id
                    files = [eval_result.get("dashboard"),
                             eval_result.get("segment_summary_csv"),
                             eval_result.get("metric_summary_csv"),
                             eval_result.get("log")]
                    eval_result["urls"] = {
                        name: f"/api/runs/{run_id}/files/{name}"
                        for name in files if name
                    }
                    done_msg["evaluation"] = eval_result
                except Exception as exc:
                    done_msg["evaluation_error"] = str(exc)

        await ws.send_json(done_msg)

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        try:
            await ws.send_json({"type": "error", "detail": str(exc)})
        except Exception:
            pass
    finally:
        if session is not None:
            await asyncio.get_running_loop().run_in_executor(None, session.close)
        try:
            await ws.close()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# Production deployment: serve the built web interface from this same process.
#
# `deploy.sh` / `deploy.cmd` / `deploy.ps1` (via deploy_server.py) build
# gui/frontend and point RSBVP_FRONTEND_DIST at the output. When that variable is
# set and the directory exists, the app serves the SPA at "/" so one URL and one
# port are enough. API routes (/api/...) and the websocket (/ws/...) are declared
# above and therefore keep precedence over the catch-all mount.
# --------------------------------------------------------------------------- #
_FRONTEND_DIST = os.environ.get("RSBVP_FRONTEND_DIST", "").strip()
if _FRONTEND_DIST:
    _dist_path = Path(_FRONTEND_DIST).expanduser().resolve()
    if (_dist_path / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(_dist_path), html=True), name="frontend")
    else:
        # Fail loudly rather than silently serving an API-only app.
        @app.get("/")
        def _frontend_missing() -> JSONResponse:
            return JSONResponse(
                status_code=503,
                content={"detail": "RSBVP_FRONTEND_DIST is set but contains no index.html "
                                   f"({_dist_path}). Build the frontend first."},
            )
