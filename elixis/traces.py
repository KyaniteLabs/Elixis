"""Trace and diagnostics system for Elixis.

Saves LLM traces, pipeline runs, and request logs to disk.
All data goes to the .elixis/ directory next to app.py.

Structure:
  .elixis/
    traces/       — One JSON per LLM call
    runs/         — One JSON per pipeline run (brain dump → lens output)
    requests.log  — HTTP request log (JSONL)
"""

import json
import logging
import os
import re
import tempfile
import threading
from datetime import datetime, timezone

from .thread import is_cross_domain_thread_data

logger = logging.getLogger(__name__)

_BASE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".elixis")
_TRACES_DIR = os.path.join(_BASE_DIR, "traces")
_RUNS_DIR = os.path.join(_BASE_DIR, "runs")
_REQUESTS_LOG = os.path.join(_BASE_DIR, "requests.log")

_MAX_TRACE_FILES = 200
_MAX_RUN_FILES = 100
_MAX_REQUEST_LOG_BYTES = 5 * 1024 * 1024  # 5 MB

_request_log_lock = threading.Lock()


def _rotate_directory(directory, max_files):
    """Keep only the most recent files in a directory."""
    try:
        files = sorted(
            [f for f in os.listdir(directory) if f.endswith(".json")],
            reverse=True,
        )
        for old_file in files[max_files:]:
            try:
                os.remove(os.path.join(directory, old_file))
            except OSError as exc:
                logger.warning("Failed to remove old diagnostic file %s: %s", old_file, exc)
    except OSError as exc:
        logger.warning("Failed to rotate diagnostic directory %s: %s", directory, exc)


def _rotate_request_log():
    """Truncate request log if it exceeds the size cap. Uses atomic write."""
    with _request_log_lock:
        try:
            if not os.path.isfile(_REQUESTS_LOG):
                return
            size = os.path.getsize(_REQUESTS_LOG)
            if size <= _MAX_REQUEST_LOG_BYTES:
                return
            with open(_REQUESTS_LOG) as f:
                lines = f.readlines()
            keep = lines[-10000:]
            # Write to temp file then atomically replace
            log_dir = os.path.dirname(_REQUESTS_LOG) or "."
            fd, tmp_path = tempfile.mkstemp(dir=log_dir, suffix=".log")
            try:
                with os.fdopen(fd, "w") as f:
                    f.writelines(keep)
                os.replace(tmp_path, _REQUESTS_LOG)
            except OSError as exc:
                logger.warning("Failed to rotate request log: %s", exc)
                try:
                    os.unlink(tmp_path)
                except OSError as unlink_exc:
                    logger.warning("Failed to remove temporary request log %s: %s", tmp_path, unlink_exc)
        except OSError as exc:
            logger.warning("Failed to inspect request log for rotation: %s", exc)


def _ensure_dirs():
    os.makedirs(_TRACES_DIR, exist_ok=True)
    os.makedirs(_RUNS_DIR, exist_ok=True)
    _rotate_directory(_TRACES_DIR, _MAX_TRACE_FILES)
    _rotate_directory(_RUNS_DIR, _MAX_RUN_FILES)
    _rotate_request_log()


def save_trace(prompt, response, latency_ms, model="", extra=None):
    """Save an LLM call trace."""
    _ensure_dirs()
    ts = datetime.now(timezone.utc)
    entry = {
        "timestamp": ts.isoformat(),
        "model": model,
        "latency_ms": latency_ms,
        "prompt_preview": prompt[:500] if prompt else "",
        "response_preview": response[:500] if response else "",
        "response_length": len(response) if response else 0,
    }
    if extra:
        entry.update(extra)

    filepath = os.path.join(_TRACES_DIR, f"{ts.strftime('%Y%m%d_%H%M%S_%f')}.json")
    try:
        with open(filepath, "w") as f:
            json.dump(entry, f, indent=2)
    except OSError as exc:
        logger.warning("Failed to save LLM trace: %s", exc)


def save_run(
    brain_dump,
    entities,
    graph,
    soulmd,
    stage_timings=None,
    telemetry=None,
    lens="identity",
):
    """Save a full pipeline run."""
    _ensure_dirs()
    ts = datetime.now(timezone.utc)
    threads = graph.get("threads", [])
    entry = {
        "timestamp": ts.isoformat(),
        "lens": lens,
        "brain_dump_length": len(brain_dump),
        "brain_dump_preview": brain_dump[:300],
        "entity_count": len(entities),
        "entity_types": _count_types(entities),
        "pattern_count": len(graph.get("patterns", [])),
        "emergent_topic": graph.get("emergent_topic"),
        "emergent_theme": graph.get("emergent_theme"),
        "consensus_score": graph.get("consensus_score"),
        "bridge_count": len(graph.get("bridges", [])),
        "thread_count": graph.get("thread_count", len(threads)),
        "cross_domain_thread_count": graph.get(
            "cross_domain_thread_count",
            _count_cross_domain_threads(threads),
        ),
        "thread_preview": [_thread_preview(t) for t in threads[:5]],
        "output_length": len(soulmd),
        "output_preview": soulmd[:300],
        "soulmd_length": len(soulmd),
        "soulmd_preview": soulmd[:300],
        # The whole identity text, kept so `elixis install-soul --run` can
        # install it later. Left out of diagnostics (see get_recent_runs).
        "soulmd": soulmd,
        "top_patterns": [
            {"name": p["name"], "probability": p.get("probability", 0)}
            for p in graph.get("patterns", [])[:3]
        ],
    }
    if stage_timings:
        entry["stage_timings_ms"] = stage_timings
        entry["total_ms"] = sum(stage_timings.values())
    if telemetry:
        entry["model"] = telemetry.get("model")
        entry["provider"] = telemetry.get("provider")
        entry["token_counts"] = {
            "prompt": telemetry.get("tokens_in", 0),
            "completion": telemetry.get("tokens_out", 0),
            "total": telemetry.get("tokens_in", 0) + telemetry.get("tokens_out", 0),
        }
        entry["tokens_per_sec"] = telemetry.get("tokens_per_sec", 0)

    filepath = os.path.join(_RUNS_DIR, f"{ts.strftime('%Y%m%d_%H%M%S_%f')}.json")
    try:
        with open(filepath, "w") as f:
            json.dump(entry, f, indent=2)
    except OSError as exc:
        logger.warning("Failed to save pipeline run: %s", exc)


def _count_cross_domain_threads(threads):
    return sum(1 for thread in threads if is_cross_domain_thread_data(thread))


def _thread_preview(thread):
    return {
        "bead_a": thread.get("bead_a"),
        "bead_b": thread.get("bead_b"),
        "relationship": thread.get("relationship"),
        "strength": thread.get("strength"),
        "isomorphic": thread.get("isomorphic"),
        "domains_bridged": thread.get("domains_bridged", []),
        "evidence": thread.get("evidence", [])[:2],
    }


def log_request(method, path, status, duration_ms, extra=None):
    """Append an HTTP request log entry."""
    _ensure_dirs()
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "method": method,
        "path": path,
        "status": status,
        "duration_ms": round(duration_ms, 1),
    }
    if extra:
        entry.update(extra)
    try:
        with _request_log_lock:
            with open(_REQUESTS_LOG, "a") as f:
                f.write(json.dumps(entry) + "\n")
    except OSError as exc:
        logger.warning("Failed to append request log: %s", exc)


def get_recent_traces(limit=20):
    """Load recent LLM traces, newest first."""
    _ensure_dirs()
    traces = []
    try:
        files = sorted(os.listdir(_TRACES_DIR), reverse=True)[:limit]
        for fname in files:
            if fname.endswith(".json"):
                with open(os.path.join(_TRACES_DIR, fname)) as f:
                    traces.append(json.load(f))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load recent traces: %s", exc)
    return traces


def get_recent_runs(limit=20):
    """Load recent pipeline runs, newest first, without the stored identity text."""
    _ensure_dirs()
    runs = []
    try:
        files = sorted(os.listdir(_RUNS_DIR), reverse=True)[:limit]
        for fname in files:
            if fname.endswith(".json"):
                with open(os.path.join(_RUNS_DIR, fname)) as f:
                    entry = json.load(f)
                entry.pop("soulmd", None)
                runs.append(entry)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load recent runs: %s", exc)
    return runs


# A run id is the file name save_run writes, without the extension.
_RUN_ID = re.compile(r"^\d{8}_\d{6}_\d{6}$")


def _check_run_id(run_id):
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        raise ValueError(f"run id must look like 20261205_010449_012345, got {run_id!r}")


def load_run(run_id):
    """One stored pipeline run by its id, or None when there is none.

    The id is a file name, so only the exact shape save_run writes is read.
    Unlike save_run this never creates the runs directory.
    """
    _check_run_id(run_id)
    try:
        with open(os.path.join(_RUNS_DIR, f"{run_id}.json")) as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load pipeline run %s: %s", run_id, exc)
        return None


def list_run_ids(limit=100):
    """Stored run ids, newest first."""
    try:
        names = sorted(os.listdir(_RUNS_DIR), reverse=True)
    except OSError:
        return []
    ids = [name[:-5] for name in names if name.endswith(".json")]
    return [run_id for run_id in ids if _RUN_ID.match(run_id)][:limit]


def get_recent_requests(limit=50):
    """Load recent request log entries."""
    if not os.path.isfile(_REQUESTS_LOG):
        return []
    entries = []
    try:
        with open(_REQUESTS_LOG) as f:
            lines = f.readlines()
        for line in lines[-limit:]:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load recent request log entries: %s", exc)
    return entries


def count_requests():
    """Count request log entries for diagnostics."""
    if not os.path.isfile(_REQUESTS_LOG):
        return 0
    try:
        with open(_REQUESTS_LOG) as f:
            return sum(1 for line in f if line.strip())
    except OSError as exc:
        logger.warning("Failed to count request log entries: %s", exc)
        return 0


def get_diagnostics():
    """Get full diagnostics summary."""
    runs = get_recent_runs(100)
    traces = get_recent_traces(100)

    avg_latency = 0
    if traces:
        avg_latency = round(sum(t.get("latency_ms", 0) for t in traces) / len(traces))

    avg_total = 0
    if runs:
        avg_total = round(sum(r.get("total_ms", 0) for r in runs) / len(runs))

    recent_requests = get_recent_requests(20)
    return {
        "status": "ok",
        "total_runs": len(runs),
        "total_traces": len(traces),
        "request_count": count_requests(),
        "avg_llm_latency_ms": avg_latency,
        "avg_pipeline_ms": avg_total,
        "recent_runs": get_recent_runs(5),
        "recent_traces": get_recent_traces(5),
        "recent_requests": recent_requests,
    }


def _count_types(entities):
    """Count entity types."""
    counts = {}
    for e in entities:
        t = e.get("type", "unknown")
        counts[t] = counts.get(t, 0) + 1
    return counts
