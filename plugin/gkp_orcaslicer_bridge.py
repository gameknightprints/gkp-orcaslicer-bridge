# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "GKP OrcaSlicer Bridge"
# description = "Exports bounded slicer statistics to the public GKP bridge contract."
# author = "Game kNight Prints"
# version = "0.1.0-alpha.1"
# ///

"""Independent OrcaSlicer adapter for the public GKP local bridge contract.

This module intentionally contains no pricing, licensing, CRM, inventory, or
other proprietary GKP application logic. OrcaSlicer is an external process and
this plugin uses only its documented Python plugin API.
"""

from __future__ import annotations

import json
import ntpath
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import orca


ADAPTER_VERSION = "0.1.0-alpha.1"
BRIDGE_MANIFEST_SCHEMA_VERSION = 1
JOB_SCHEMA_VERSION = 1
ENVELOPE_VERSION = 1
SUPPORTED_CHANNELS = ("gkp", "gkp-beta", "gkp-test")
MAX_GCODE_BYTES = 32 * 1024 * 1024
MAX_MATERIALS = 200

_MANIFEST_KEYS = {
    "envelopeVersion",
    "jobDirectory",
    "jobSchemaVersion",
    "maxEnvelopeBytes",
    "maxPayloadBytes",
    "protocolScheme",
    "protocolUrlTemplate",
    "schemaVersion",
    "ttlSeconds",
    "updatedAt",
}

_TIME_PATTERNS = (
    re.compile(r"^;\s*TIME\s*:\s*(?P<seconds>\d+(?:\.\d+)?)\s*$", re.I),
    re.compile(
        r"^;\s*(?:estimated\s+)?print(?:ing)?\s+time(?:\s*\([^)]*\))?\s*[:=]\s*(?P<duration>.+?)\s*$",
        re.I,
    ),
)
_WEIGHT_PATTERN = re.compile(
    r"^;\s*(?:total\s+)?filament(?:\s+used)?\s*\[g\]\s*[:=]\s*(?P<weights>.+?)\s*$",
    re.I,
)
_NUMBER_PATTERN = re.compile(r"-?\d+(?:[.,]\d+)?")
_DURATION_PART_PATTERN = re.compile(
    r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>d(?:ays?)?|h(?:ours?)?|m(?:in(?:utes?)?)?|s(?:ec(?:onds?)?)?)",
    re.I,
)


class BridgeContractError(ValueError):
    """Raised when public bridge input violates the versioned contract."""


def _positive_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise BridgeContractError(f"{field} must be a positive number")
    return float(value)


def parse_duration_seconds(value: str) -> int | None:
    """Parse common slicer duration comments into whole seconds."""

    text = str(value or "").strip()
    if not text:
        return None
    if text.replace(".", "", 1).isdigit():
        return max(0, round(float(text)))

    total = 0.0
    matched = False
    factors = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    for match in _DURATION_PART_PATTERN.finditer(text):
        matched = True
        number = float(match.group("value").replace(",", "."))
        unit = match.group("unit").lower()[0]
        total += number * factors[unit]
    return max(0, round(total)) if matched else None


def _parse_weights(value: str) -> list[float]:
    weights: list[float] = []
    for raw in _NUMBER_PATTERN.findall(value):
        number = float(raw.replace(",", "."))
        if number > 0:
            weights.append(round(number, 4))
    return weights[:MAX_MATERIALS]


def parse_gcode_stats(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Read bounded G-code comments and return public, normalized statistics."""

    source = Path(path)
    size = source.stat().st_size
    if size > MAX_GCODE_BYTES:
        raise BridgeContractError("G-code exceeds the 32 MiB parser limit")

    print_time_seconds: int | None = None
    material_weights: list[float] = []

    with source.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.startswith(";"):
                continue
            stripped = line.strip()
            for pattern in _TIME_PATTERNS:
                match = pattern.match(stripped)
                if not match:
                    continue
                if match.groupdict().get("seconds"):
                    print_time_seconds = round(float(match.group("seconds")))
                else:
                    print_time_seconds = parse_duration_seconds(match.group("duration"))
                break
            weight_match = _WEIGHT_PATTERN.match(stripped)
            if weight_match:
                material_weights = _parse_weights(weight_match.group("weights"))

    result: dict[str, Any] = {}
    if print_time_seconds and print_time_seconds > 0:
        result["printTimeSeconds"] = print_time_seconds
    if material_weights:
        result["materialWeightsGrams"] = material_weights
        result["filamentWeightGrams"] = round(sum(material_weights), 4)
    return result


def normalize_source_file_name(value: Any) -> str:
    """Return a safe source basename; local source paths are never exported."""

    raw = str(value or "").strip()
    if not raw or raw != ntpath.basename(raw) or raw != os.path.basename(raw):
        raise BridgeContractError("source_file_name must be a basename")
    suffix = Path(raw).suffix.lower()
    if suffix not in {".3mf", ".stl"}:
        raise BridgeContractError("source_file_name must end in .3mf or .stl")
    return raw


def bridge_manifest_path(channel: str, local_app_data: str | None = None) -> Path:
    if channel not in SUPPORTED_CHANNELS:
        raise BridgeContractError("Unsupported GKP bridge channel")
    root = local_app_data or os.environ.get("LOCALAPPDATA", "")
    if not root:
        raise BridgeContractError("LOCALAPPDATA is unavailable")
    return Path(root) / "Game kNight Prints" / "GKP Slicer Bridge" / f"{channel}.json"


def load_bridge_manifest(path: str | os.PathLike[str], channel: str) -> dict[str, Any]:
    """Load the public manifest with exact-key and channel-isolation checks."""

    raw = Path(path).read_text(encoding="utf-8")
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or set(manifest) != _MANIFEST_KEYS:
        raise BridgeContractError("Bridge manifest fields do not match schema version 1")
    if manifest["schemaVersion"] != BRIDGE_MANIFEST_SCHEMA_VERSION:
        raise BridgeContractError("Unsupported bridge manifest schema version")
    if manifest["jobSchemaVersion"] != JOB_SCHEMA_VERSION:
        raise BridgeContractError("Unsupported external slicer job schema version")
    if manifest["envelopeVersion"] != ENVELOPE_VERSION:
        raise BridgeContractError("Unsupported job envelope version")
    if manifest["protocolScheme"] != "gkp":
        raise BridgeContractError("Unsupported bridge protocol scheme")

    job_directory = str(manifest["jobDirectory"])
    if not (os.path.isabs(job_directory) or ntpath.isabs(job_directory)):
        raise BridgeContractError("jobDirectory must be absolute")
    if ntpath.basename(ntpath.normpath(job_directory)).lower() != channel.lower():
        raise BridgeContractError("jobDirectory does not match the configured channel")

    _positive_number(manifest["maxPayloadBytes"], "maxPayloadBytes")
    _positive_number(manifest["maxEnvelopeBytes"], "maxEnvelopeBytes")
    ttl = _positive_number(manifest["ttlSeconds"], "ttlSeconds")
    if ttl > 300:
        raise BridgeContractError("ttlSeconds exceeds the public bridge maximum")
    return manifest


def build_job_payload(
    stats: dict[str, Any], source_file_name: str, slicer_version: str = ""
) -> dict[str, Any]:
    source_name = normalize_source_file_name(source_file_name)
    time_seconds = stats.get("printTimeSeconds")
    weights = stats.get("materialWeightsGrams") or []
    if not time_seconds and not weights:
        raise BridgeContractError("No supported print time or filament weight was found")

    materials = [
        {
            "id": f"filament-{index + 1}",
            "name": f"Filament {index + 1}",
            "weightGrams": weight,
        }
        for index, weight in enumerate(weights[:MAX_MATERIALS])
    ]
    totals: dict[str, Any] = {}
    if time_seconds:
        totals["printTimeSeconds"] = int(time_seconds)
    if weights:
        totals["filamentWeightGrams"] = round(sum(weights), 4)

    classification = "3mf-sliced" if source_name.lower().endswith(".3mf") else "stl-mesh"
    return {
        "schemaVersion": JOB_SCHEMA_VERSION,
        "slicer": {
            "id": "orca-slicer",
            "name": "OrcaSlicer",
            "version": str(slicer_version or "")[:64],
        },
        "materials": materials,
        "totals": totals,
        "sourceFile": {"name": source_name, "classification": classification},
    }


def build_job_envelope(payload: dict[str, Any], ttl_seconds: int, now_ms: int | None = None) -> dict[str, Any]:
    job_id = str(uuid.uuid4())
    created_at = int(now_ms if now_ms is not None else time.time() * 1000)
    return {
        "envelopeVersion": ENVELOPE_VERSION,
        "jobId": job_id,
        "createdAt": created_at,
        "expiresAt": created_at + int(ttl_seconds) * 1000,
        "payload": {**payload, "jobId": job_id},
    }


def write_job_atomically(manifest: dict[str, Any], envelope: dict[str, Any]) -> Path:
    """Write exactly one bounded job to the manifest-selected channel directory."""

    payload_bytes = json.dumps(envelope["payload"], separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    envelope_bytes = json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(payload_bytes) > int(manifest["maxPayloadBytes"]):
        raise BridgeContractError("Job payload exceeds the bridge limit")
    if len(envelope_bytes) > int(manifest["maxEnvelopeBytes"]):
        raise BridgeContractError("Job envelope exceeds the bridge limit")

    destination = Path(manifest["jobDirectory"])
    destination.mkdir(parents=True, exist_ok=True)
    final_path = destination / f"{envelope['jobId']}.json"
    descriptor, temporary_name = tempfile.mkstemp(prefix=".gkp-", suffix=".tmp", dir=destination)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(envelope_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, final_path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return final_path


class GkpSlicingPipeline(orca.slicing.SlicingPipelineCapabilityBase):
    """Documented OrcaSlicer post-processing capability."""

    def get_name(self):
        return "GKP OrcaSlicer Bridge"

    def get_default_config(self):
        return {
            "enabled": False,
            "channel": "gkp-test",
            "source_file_name": "",
        }

    def execute(self, ctx):
        if ctx.step != orca.slicing.Step.psGCodePostProcess:
            return orca.ExecutionResult.success()
        if ctx.cancelled():
            return orca.ExecutionResult.skipped("Slicing was cancelled")

        try:
            config = json.loads(self.get_config() or "{}")
            if not isinstance(config, dict):
                raise BridgeContractError("Plugin configuration must be an object")
            if not config.get("enabled", False):
                return orca.ExecutionResult.skipped("GKP bridge is disabled")

            channel = str(config.get("channel", ""))
            source_name = normalize_source_file_name(config.get("source_file_name"))
            manifest = load_bridge_manifest(bridge_manifest_path(channel), channel)
            stats = parse_gcode_stats(ctx.gcode_path)
            payload = build_job_payload(stats, source_name, getattr(ctx, "orca_version", ""))
            envelope = build_job_envelope(payload, int(manifest["ttlSeconds"]))
            job_path = write_job_atomically(manifest, envelope)
            return orca.ExecutionResult.success(
                json.dumps(
                    {
                        "adapterVersion": ADAPTER_VERSION,
                        "jobId": envelope["jobId"],
                        "jobFile": job_path.name,
                    },
                    separators=(",", ":"),
                )
            )
        except (BridgeContractError, FileNotFoundError, json.JSONDecodeError, OSError) as error:
            return orca.ExecutionResult.failure(
                orca.PluginResult.RecoverableError,
                f"GKP bridge handoff was not completed: {error}",
            )


@orca.plugin
class GkpOrcaSlicerBridge(orca.base):
    def register_capabilities(self):
        orca.register_capability(GkpSlicingPipeline)

