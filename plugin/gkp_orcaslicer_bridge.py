# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "GKP OrcaSlicer Bridge"
# description = "Exports bounded slicer statistics to the public GKP bridge contract."
# author = "Game kNight Prints"
# version = "0.3.0-alpha.1"
# ///

"""Independent OrcaSlicer adapter for the public GKP local bridge contract.

This module intentionally contains no pricing, licensing, CRM, inventory, or
other proprietary GKP application logic. OrcaSlicer is an external process and
this plugin uses only its documented Python plugin API.
"""

from __future__ import annotations

import json
import csv
import hashlib
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

import orca


ADAPTER_VERSION = "0.3.0-alpha.1"
JOB_SCHEMA_VERSION = 1
ENVELOPE_VERSION = 1
SUPPORTED_CHANNELS = ("gkp", "gkp-beta", "gkp-test")
MAX_GCODE_BYTES = 32 * 1024 * 1024
MAX_MATERIALS = 200
JOB_TTL_SECONDS = 5 * 60
MAX_ENVELOPE_BYTES = 540672
SLICE_SNAPSHOT_MAX_AGE_SECONDS = 15 * 60
_active_pipeline: Any | None = None

PIPELINE_CONFIG_KEYS = (
    "print_settings_id",
    "printer_settings_id",
    "printer_model",
    "nozzle_diameter",
    "curr_bed_type",
    "bed_type",
    "filament_settings_id",
    "filament_type",
    "filament_colour",
    "filament_density",
    "layer_height",
    "sparse_infill_density",
    "wall_loops",
    "enable_support",
    "plate_name",
)

FRESHNESS_CONFIG_KEYS = (
    "print_settings_id",
    "printer_settings_id",
    "nozzle_diameter",
    "filament_settings_id",
    "filament_type",
    "filament_colour",
    "layer_height",
    "sparse_infill_density",
    "wall_loops",
    "enable_support",
    "plate_name",
)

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


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return str(value)


def _config_values(source: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for key in keys:
        try:
            values[key] = _json_value(source.config_value(key))
        except Exception as error:
            values[key] = {"error": type(error).__name__}
    return values


def _safe_basename(value: Any) -> str:
    raw = str(value or "").strip()
    return raw.replace("\\", "/").rsplit("/", 1)[-1] if raw else ""


def _model_fingerprint(model: Any) -> tuple[str, list[dict[str, Any]]]:
    objects: list[dict[str, Any]] = []
    for model_object in model.objects():
        volumes = [
            {
                "id": int(volume.id()),
                "name": str(volume.name),
                "type": str(volume.type()),
                "facets": int(volume.facets_count()),
                "volumeMm3": float(volume.volume()),
            }
            for volume in model_object.volumes()
        ]
        objects.append(
            {
                "id": int(model_object.id()),
                "name": str(model_object.name),
                "sourceFileName": _safe_basename(getattr(model_object, "input_file", "")),
                "moduleName": str(getattr(model_object, "module_name", "") or ""),
                "instances": int(model_object.instance_count()),
                "volumes": volumes,
            }
        )
    canonical = json.dumps(objects, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), objects


def _snapshot_source_name(objects: list[dict[str, Any]]) -> str:
    names: list[str] = []
    for model_object in objects:
        name = _safe_basename(model_object.get("sourceFileName"))
        if (
            name
            and name.lower().endswith((".stl", ".3mf"))
            and name.lower() not in {item.lower() for item in names}
        ):
            names.append(name)
    return names[0] if len(names) == 1 else ""


def capture_slice_snapshot(ctx: Any, now_ms: int | None = None) -> dict[str, Any]:
    """Bind the current plate, model and resolved settings to one slice run."""

    model = ctx.print.model()
    model_hash, objects = _model_fingerprint(model)
    return {
        "capturedAtEpochMs": int(now_ms if now_ms is not None else time.time() * 1000),
        "activePlateIndex": int(model.current_plate_index()),
        "modelFingerprintSha256": model_hash,
        "sourceFileName": _snapshot_source_name(objects),
        "objects": objects,
        "resolvedConfig": _config_values(ctx, PIPELINE_CONFIG_KEYS),
    }


def capture_host_snapshot(now_ms: int | None = None) -> dict[str, Any]:
    """Capture the UI-thread model/preset state before a one-click export."""

    model = orca.host.model()
    preset_bundle = orca.host.preset_bundle()
    model_hash, objects = _model_fingerprint(model)
    config: dict[str, Any] = {}
    for key in PIPELINE_CONFIG_KEYS:
        try:
            config[key] = _json_value(preset_bundle.full_config_value(key))
        except Exception as error:
            config[key] = {"error": type(error).__name__}
    return {
        "capturedAtEpochMs": int(now_ms if now_ms is not None else time.time() * 1000),
        "activePlateIndex": int(model.current_plate_index()),
        "modelFingerprintSha256": model_hash,
        "sourceFileName": _snapshot_source_name(objects),
        "objects": objects,
        "resolvedConfig": config,
    }


def _plain_config_value(values: dict[str, Any], key: str) -> Any:
    value = values.get(key)
    return None if isinstance(value, dict) and "error" in value else value


def snapshot_matches_export(
    snapshot: dict[str, Any],
    export_config: dict[str, Any],
    now_ms: int | None = None,
) -> bool:
    current_ms = int(now_ms if now_ms is not None else time.time() * 1000)
    age_ms = current_ms - int(snapshot.get("capturedAtEpochMs") or 0)
    if age_ms < 0 or age_ms > SLICE_SNAPSHOT_MAX_AGE_SECONDS * 1000:
        return False
    snapshot_config = snapshot.get("resolvedConfig") or {}
    for key in FRESHNESS_CONFIG_KEYS:
        left = snapshot_config.get(key)
        right = export_config.get(key)
        if isinstance(left, dict) and "error" in left:
            return False
        if isinstance(right, dict) and "error" in right:
            return False
        if str(left or "").strip() != str(right or "").strip():
            return False
    return True


def _first_match(text: str, patterns: tuple[str, ...]) -> str:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return ""


def parse_gcode_facts(path: str | os.PathLike[str]) -> dict[str, str]:
    source = Path(path)
    if source.stat().st_size > MAX_GCODE_BYTES:
        raise BridgeContractError("G-code exceeds the 32 MiB parser limit")
    text = source.read_text(encoding="utf-8", errors="replace")
    return {
        "estimatedPrintTime": _first_match(
            text,
            (
                r"total estimated time:\s*([^;\r\n]+)",
                r"estimated printing time[^=]*=\s*([^;\r\n]+)",
            ),
        ),
        "totalFilamentWeightG": _first_match(
            text,
            (
                r"total filament weight\s*\[g\]\s*:\s*([\d.]+)",
                r"total filament used\s*\[g\]\s*=\s*([\d.]+)",
            ),
        ),
        "filamentUsedG": _first_match(text, (r"filament used\s*\[g\]\s*=\s*([^\r\n]+)",)),
        "filamentUsedCm3": _first_match(text, (r"filament used\s*\[cm3\]\s*=\s*([^\r\n]+)",)),
    }


def _split_values(value: Any, delimiter: str) -> list[str]:
    raw = str(value or "").strip()
    if not raw:
        return []
    if delimiter == ";":
        return [item.strip() for item in next(csv.reader([raw], delimiter=";", quotechar='"'))]
    return [item.strip() for item in raw.split(delimiter)]


def _number(value: Any) -> float | None:
    try:
        number = float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _integer(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    raw = str(value or "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off", ""}:
        return False
    return None


def _material_payloads(facts: dict[str, str], config: dict[str, Any]) -> list[dict[str, Any]]:
    weights = [_number(item) for item in _split_values(facts.get("filamentUsedG"), ",")]
    volumes = [_number(item) for item in _split_values(facts.get("filamentUsedCm3"), ",")]
    types = _split_values(_plain_config_value(config, "filament_type"), ";")
    colors = _split_values(_plain_config_value(config, "filament_colour"), ";")
    profiles = _split_values(_plain_config_value(config, "filament_settings_id"), ";")
    materials: list[dict[str, Any]] = []
    for index, weight in enumerate(weights[:MAX_MATERIALS]):
        if weight is None or weight <= 0:
            continue
        material_type = types[index] if index < len(types) else ""
        profile = profiles[index] if index < len(profiles) else ""
        material: dict[str, Any] = {
            "id": f"material-{index + 1}",
            "name": profile or material_type or f"Material {index + 1}",
            "profileName": profile,
            "materialType": material_type,
            "color": colors[index] if index < len(colors) else "",
            "weightGrams": weight,
        }
        if index < len(volumes) and volumes[index] is not None:
            material["volumeMl"] = volumes[index]
        materials.append(material)
    return materials


def build_snapshot_job_payload(
    *,
    ctx: Any,
    facts: dict[str, str],
    config: dict[str, Any],
    snapshot: dict[str, Any],
    job_id: str,
) -> dict[str, Any]:
    source_name = _safe_basename(snapshot.get("sourceFileName"))
    if not source_name.lower().endswith((".stl", ".3mf")):
        raise BridgeContractError("The slice does not expose one unambiguous STL or 3MF source")
    print_time_seconds = parse_duration_seconds(facts.get("estimatedPrintTime", ""))
    materials = _material_payloads(facts, config)
    if not print_time_seconds or not materials:
        raise BridgeContractError("The G-code does not contain complete time and material totals")
    total_weight = _number(facts.get("totalFilamentWeightG"))
    if total_weight is None:
        total_weight = round(sum(item["weightGrams"] for item in materials), 6)
    plate_index = int(snapshot.get("activePlateIndex") or 0)
    plate_name = str(_plain_config_value(config, "plate_name") or "").strip() or f"Plate {plate_index + 1}"
    nozzle_values = _split_values(_plain_config_value(config, "nozzle_diameter"), ",")
    nozzle_diameter = _number(nozzle_values[0]) if nozzle_values else None
    totals = {"printTimeSeconds": print_time_seconds, "filamentWeightGrams": total_weight}
    material_ids = [item["id"] for item in materials]
    return {
        "schemaVersion": JOB_SCHEMA_VERSION,
        "jobId": job_id,
        "slicer": {
            "id": "orca-slicer",
            "name": "OrcaSlicer",
            "version": str(getattr(ctx, "orca_version", ""))[:64],
        },
        "sourceFile": {
            "name": source_name,
            "title": Path(source_name).stem,
            "classification": "stl-mesh" if source_name.lower().endswith(".stl") else "3mf-sliced",
        },
        "printer": {
            "model": str(_plain_config_value(config, "printer_model") or ""),
            "profile": str(_plain_config_value(config, "printer_settings_id") or ""),
            "nozzleDiameter": nozzle_diameter,
        },
        "process": {
            "profile": str(_plain_config_value(config, "print_settings_id") or ""),
            "layerHeight": _number(_plain_config_value(config, "layer_height")),
            "infill": _number(_plain_config_value(config, "sparse_infill_density")),
            "wallCount": _integer(_plain_config_value(config, "wall_loops")),
            "supportUsed": _boolean(_plain_config_value(config, "enable_support")),
        },
        "materials": materials,
        "plates": [
            {
                "id": f"plate-{plate_index + 1}",
                "name": plate_name,
                "materialIds": material_ids,
                "products": [
                    {
                        "id": f"plate-{plate_index + 1}-product-1",
                        "name": Path(source_name).stem,
                        "objectNames": [
                            str(item.get("name") or "")
                            for item in snapshot.get("objects") or []
                            if str(item.get("name") or "").strip()
                        ],
                        "materialIds": material_ids,
                        "totals": totals,
                    }
                ],
                "totals": totals,
            }
        ],
        "totals": totals,
    }


def spool_directory(channel: str, app_data: str | None = None) -> Path:
    if channel not in SUPPORTED_CHANNELS:
        raise BridgeContractError("Unsupported GKP bridge channel")
    root = app_data or os.environ.get("APPDATA", "")
    if not root:
        raise BridgeContractError("APPDATA is unavailable")
    return Path(root) / "OrcaSlicer" / "gkp-bridge" / "outbox" / channel


def write_spool_envelope(
    payload: dict[str, Any],
    channel: str,
    *,
    app_data: str | None = None,
    now_ms: int | None = None,
) -> Path:
    job_id = str(payload.get("jobId") or "").lower()
    try:
        if str(uuid.UUID(job_id)) != job_id:
            raise ValueError
    except (ValueError, AttributeError):
        raise BridgeContractError("Job ID must be a canonical UUID") from None
    created_at = int(now_ms if now_ms is not None else time.time() * 1000)
    envelope = {
        "envelopeVersion": ENVELOPE_VERSION,
        "jobId": job_id,
        "createdAt": created_at,
        "expiresAt": created_at + JOB_TTL_SECONDS * 1000,
        "payload": payload,
    }
    serialized = json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(serialized) > MAX_ENVELOPE_BYTES:
        raise BridgeContractError("Job envelope exceeds the bridge limit")
    destination = spool_directory(channel, app_data)
    destination.mkdir(parents=True, exist_ok=True)
    temporary = destination / f".{job_id}.{os.getpid()}.tmp"
    target = destination / f"{job_id}.json"
    try:
        with temporary.open("xb") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    return target


class GkpSlicingPipeline(orca.slicing.SlicingPipelineCapabilityBase):
    """Documented OrcaSlicer post-processing capability."""

    def get_name(self):
        return "GKP: Send exported slice"

    def get_default_config(self):
        return {
            "enabled": False,
            "channel": "gkp-test",
        }

    def on_load(self):
        global _active_pipeline
        _active_pipeline = self

    def on_unload(self):
        global _active_pipeline
        if _active_pipeline is self:
            _active_pipeline = None

    def execute(self, ctx):
        capture_steps = tuple(
            step
            for step in (
                getattr(orca.slicing.Step, "posSlice", None),
                getattr(orca.slicing.Step, "psSkirtBrim", None),
            )
            if step is not None
        )
        if ctx.step in capture_steps and getattr(ctx, "print", None) is not None:
            try:
                self._slice_snapshot = capture_slice_snapshot(ctx)
            except Exception as error:
                self._slice_snapshot = {"captureError": type(error).__name__}
            return orca.ExecutionResult.success()

        if ctx.step != orca.slicing.Step.psGCodePostProcess:
            return orca.ExecutionResult.success()
        if ctx.cancelled():
            self._slice_snapshot = None
            return orca.ExecutionResult.skipped("Slicing was cancelled")

        try:
            snapshot = getattr(self, "_slice_snapshot", None)
            self._slice_snapshot = None
            config = json.loads(self.get_config() or "{}")
            if not isinstance(config, dict):
                raise BridgeContractError("Plugin configuration must be an object")
            if not config.get("enabled", False):
                return orca.ExecutionResult.skipped("GKP bridge is disabled")

            channel = str(config.get("channel", ""))
            if channel not in SUPPORTED_CHANNELS:
                raise BridgeContractError("Unsupported GKP bridge channel")
            if not snapshot or snapshot.get("captureError"):
                raise BridgeContractError("No complete snapshot exists for the current slice")
            resolved_config = _config_values(ctx, PIPELINE_CONFIG_KEYS)
            if not snapshot_matches_export(snapshot, resolved_config):
                raise BridgeContractError("Slice settings no longer match the exported G-code")
            facts = parse_gcode_facts(ctx.gcode_path)
            job_id = str(uuid.uuid4()).lower()
            payload = build_snapshot_job_payload(
                ctx=ctx,
                facts=facts,
                config=resolved_config,
                snapshot=snapshot,
                job_id=job_id,
            )
            write_spool_envelope(payload, channel)
            return orca.ExecutionResult.success(
                json.dumps(
                    {
                        "adapterVersion": ADAPTER_VERSION,
                        "jobId": job_id,
                        "channel": channel,
                    },
                    separators=(",", ":"),
                )
            )
        except (BridgeContractError, FileNotFoundError, json.JSONDecodeError, OSError) as error:
            return orca.ExecutionResult.failure(
                orca.PluginResult.RecoverableError,
                f"GKP bridge handoff was not completed: {error}",
            )


def _active_pipeline_channel() -> str:
    if _active_pipeline is None:
        raise BridgeContractError("The GKP slicing-pipeline capability is not active")
    config = json.loads(_active_pipeline.get_config() or "{}")
    if not isinstance(config, dict):
        raise BridgeContractError("Plugin configuration must be an object")
    if not config.get("enabled", False):
        raise BridgeContractError("The GKP slicing-pipeline capability is disabled")
    channel = str(config.get("channel", ""))
    if channel not in SUPPORTED_CHANNELS:
        raise BridgeContractError("Unsupported GKP bridge channel")
    return channel


class GkpSendToGkpAction(orca.script.ScriptPluginCapabilityBase):
    """Schedule a host-owned temporary export through Orca's public API."""

    def get_name(self):
        return "Send to GKP"

    def execute(self):
        try:
            channel = _active_pipeline_channel()
            plater = orca.host.plater()
            export_to_temp = getattr(plater, "export_gcode_to_temp", None)
            if not callable(export_to_temp):
                raise BridgeContractError(
                    "This OrcaSlicer build does not expose the supported temporary-export API"
                )
            _active_pipeline._slice_snapshot = capture_host_snapshot()
            if export_to_temp() is not True:
                _active_pipeline._slice_snapshot = None
                raise BridgeContractError(
                    "OrcaSlicer could not schedule the active plate for temporary export"
                )
            return orca.ExecutionResult.success(
                json.dumps(
                    {
                        "adapterVersion": ADAPTER_VERSION,
                        "channel": channel,
                        "scheduled": True,
                    },
                    separators=(",", ":"),
                )
            )
        except Exception as error:
            if _active_pipeline is not None:
                _active_pipeline._slice_snapshot = None
            return orca.ExecutionResult.failure(
                orca.PluginResult.RecoverableError,
                f"Send to GKP was not started: {error}",
            )


@orca.plugin
class GkpOrcaSlicerBridge(orca.base):
    def register_capabilities(self):
        orca.register_capability(GkpSlicingPipeline)
        orca.register_capability(GkpSendToGkpAction)
