"""One registry for simulated end-effector geometry, identity and control calibration."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from dataclasses import dataclass, field
from hashlib import sha256
from math import isfinite
from pathlib import Path
from types import MappingProxyType
import json
import re

import numpy as np


_PARAMETER_NAMES = ("width_m", "height_m", "thickness_m", "mass_kg", "friction")
_PROFILE_HASH = "profile_sha256"
_OVERRIDES = "profile_overrides"
_EDITABLE_PROFILE_FIELDS = frozenset({
    "mount_xyz_m", "mount_rpy_deg", "normal", "lateral", "contact_center_m", "tcp_offset_m",
    "inertia_kg_m2", "friction_spin", "friction_roll", "compliance", "control",
})
_PROFILE_FILE = Path(__file__).with_name("tool_profiles.json")


def _number(value, label, *, positive=False):
    if type(value) not in (int, float) or not isfinite(value) or (positive and value <= 0):
        raise ValueError(f"Invalid tool parameter: {label}")
    return value


def _vec(value, count, label):
    if not isinstance(value, (tuple, list)) or len(value) != count:
        raise ValueError(f"Invalid {count}-component tool vector: {label}")
    return tuple(_number(x, label) for x in value)


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def _axes(normal, lateral):
    normal = np.array(normal, dtype=float)
    lateral = np.array(lateral, dtype=float)
    n, l = np.linalg.norm(normal), np.linalg.norm(lateral)
    if not n or not l:
        raise ValueError("Tool axes must be nonzero and orthogonal")
    normal /= n
    lateral /= l
    if abs(normal @ lateral) > 1e-8:
        raise ValueError("Tool axes must be nonzero and orthogonal")
    return np.column_stack((normal, lateral, np.cross(normal, lateral)))


@dataclass(frozen=True)
class UnloadCalibration:
    start_overshoot_m: float
    ramp_span_m: float
    max_frame_gain: float
    joint_offsets_deg: tuple


@dataclass(frozen=True)
class PushCalibration:
    """Reference pose and planar reach for a particular tool, not measured geometry."""
    reach_m: float
    pose: tuple
    unload: UnloadCalibration | None = None

    @property
    def unload_supported(self):
        return self.unload is not None


@dataclass(frozen=True)
class Compliance:
    """Bounded passive compression along the surface normal; simulation SI values."""
    stiffness_n_m: float
    damping_n_s_m: float
    travel_m: float


@dataclass(frozen=True)
class ToolProfile:
    family: str
    label_zh: str
    model_revision: int
    defaults: object
    gripper: bool
    grasp_supported: bool
    mount_xyz_m: tuple
    mount_rpy_deg: tuple
    normal: tuple
    lateral: tuple
    contact_center_m: tuple
    tcp_offset_m: tuple
    tcp_body: str
    tcp_geom: str
    surface_tcp: bool
    contact_bodies: tuple
    inertia_kg_m2: tuple | None
    friction_spin: float
    friction_roll: float
    compliance: Compliance | None
    control: PushCalibration
    fingerprint: str
    geometry_fingerprint: str


def _profile(name, data):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name):
        raise ValueError(f"Invalid tool ID: {name}")
    row = dict(data)
    if row.get("family") not in ("oem", "rigid", "compliant"):
        raise ValueError(f"Unknown simulated tool model family: {name}")
    for key in ("gripper", "grasp_supported", "surface_tcp"):
        if type(row[key]) is not bool:
            raise ValueError(f"Invalid tool capability: {key}")
    if row["grasp_supported"] and not row["gripper"]:
        raise ValueError("Grasp capability requires a gripper")
    if type(row["model_revision"]) is not int or row["model_revision"] < 1:
        raise ValueError("Expected a positive tool model revision")
    for key in ("label_zh", "tcp_body", "tcp_geom"):
        if not isinstance(row[key], str) or not row[key].strip():
            raise ValueError(f"Missing tool description or model binding: {key}")
    for key in ("mount_xyz_m", "mount_rpy_deg", "normal", "lateral", "contact_center_m", "tcp_offset_m"):
        row[key] = _vec(row[key], 3, key)
    _axes(row["normal"], row["lateral"])
    if row["inertia_kg_m2"] is not None:
        inertia = _vec(row["inertia_kg_m2"], 3, "inertia_kg_m2")
        if min(inertia) <= 0 or 2 * max(inertia) > sum(inertia):
            raise ValueError("Principal inertias must be positive and satisfy the triangle bound")
        row["inertia_kg_m2"] = inertia
    for key in ("friction_spin", "friction_roll"):
        if _number(row[key], key) < 0:
            raise ValueError("Tool friction terms cannot be negative")
    names = row["contact_bodies"]
    if (not isinstance(names, list) or not names or any(not isinstance(x, str) or not x for x in names)
            or len(set(names)) != len(names) or row["tcp_body"] not in names):
        raise ValueError("Tool contact classification must include its TCP body")
    row["contact_bodies"] = tuple(names)
    if set(row["defaults"]) != set(_PARAMETER_NAMES):
        raise ValueError("Incomplete tool geometry defaults")
    row["defaults"] = MappingProxyType({
        key: _number(row["defaults"][key], key, positive=True) for key in _PARAMETER_NAMES})
    compliance = row["compliance"]
    if (row["family"] == "compliant") != (compliance is not None):
        raise ValueError("Only a compliant family has passive slide parameters")
    if compliance is not None:
        row["compliance"] = Compliance(**{k: _number(v, k, positive=True) for k, v in compliance.items()})
    control = dict(row["control"])
    control["reach_m"] = _number(control["reach_m"], "reach_m", positive=True)
    control["pose"] = _vec(control["pose"], 6, "push pose in degrees")
    unload = control["unload"]
    if unload is not None:
        unload = dict(unload)
        edits = tuple(_vec(pair, 2, "unload joint offset") for pair in unload.pop("joint_offsets_deg"))
        if (not edits or any(type(slot) is not int or not 0 <= slot < 6 for slot, _ in edits)
                or len({slot for slot, _ in edits}) != len(edits)):
            raise ValueError("Invalid or duplicate joint slot in unload calibration")
        control["unload"] = UnloadCalibration(**{
            k: _number(v, k, positive=True) for k, v in unload.items()}, joint_offsets_deg=edits)
        if control["unload"].max_frame_gain > 1:
            raise ValueError("Unload gain cannot exceed one per frame")
    row["control"] = PushCalibration(**control)
    row["fingerprint"] = _digest({k:v for k,v in data.items() if k != "label_zh"})
    row["geometry_fingerprint"] = _digest({
        k:v for k,v in data.items() if k not in {"label_zh", "control", "defaults"}})
    return ToolProfile(**row)


def _registry_rows(path):
    original = json.loads(Path(path).read_text(encoding="utf-8"))
    if (not isinstance(original, dict) or original.get("format") != 1
            or not isinstance(original.get("tools"), dict)):
        raise ValueError("Unsupported tool configuration")
    return original["tools"]


def load_tool_profiles(path=_PROFILE_FILE):
    return MappingProxyType({name: _profile(name, data) for name,data in _registry_rows(path).items()})


_TOOL_ROWS = _registry_rows(_PROFILE_FILE)
TOOL_PROFILES = MappingProxyType({name: _profile(name, data) for name,data in _TOOL_ROWS.items()})


def _with_profile_fields(name, updates):
    """Merge only numeric fields; a stored run cannot substitute model bindings or load a file."""
    row = dict(_TOOL_ROWS[name])
    if not isinstance(updates, dict) or not set(updates) <= _EDITABLE_PROFILE_FIELDS:
        raise ValueError("Unknown editable end-effector field")
    if TOOL_PROFILES[name].family == "oem" and updates:
        raise ValueError("This workspace keeps the original OEM claw configuration fixed")
    normalized = {}
    for key, value in updates.items():
        if key in ("control", "compliance"):
            fields = {"reach_m", "pose"} if key == "control" else {"stiffness_n_m", "damping_n_s_m", "travel_m"}
            if row[key] is None or not isinstance(value, dict) or not set(value) <= fields:
                raise ValueError(f"Unsupported end-effector settings: {key}")
            diff = {k:v for k,v in value.items() if v != row[key][k]}
            if diff:
                normalized[key] = diff
                row[key] = {**row[key], **diff}
        elif value != row[key]:
            normalized[key] = value
            row[key] = value
    # Parse the entire effective profile before accepting even no-op edits.
    return (_profile(name, row) if normalized else TOOL_PROFILES[name]), normalized
PUSH_CALIBRATIONS = {name: profile.control for name,profile in TOOL_PROFILES.items()}

# Frozen R3 encodings are still accepted without expanded metadata, only while their
# model bindings and calibration have the same meaning. Modified profiles require hashes.
_LEGACY_PROFILE_HASHES = {'claw': '364bd5c140e7e4db905805d18ac93c8ff0dfdf518d30dfed97d3361a19fce5cd', 'plate': '57962a29d3bbb2e5625a10db2bd0d4e23adb8a0052cfd30fab472c3378ff1efa'}
_R3_PLATE_GEOMETRY = "6ddcbb22dbdbd61f5043dfffb4c00db085c090290fcb867c053851e22895fb7d"

# Public historical constant for callers controlled by earlier tool snapshots.
TCP_AXES = _axes((-.96241764, -.27157373, 0.), (0., 0., 1.))


def tool_names():
    return tuple(TOOL_PROFILES)


def tool_label(value):
    name = value.get("name") if isinstance(value, dict) else getattr(value, "name", value)
    if not isinstance(name, str):
        return "末端未知"
    profile = TOOL_PROFILES.get(name)
    return profile.label_zh if profile else "末端未知"


@dataclass(frozen=True)
class ToolSpec:
    name: str = "claw"
    width_m: float | None = None
    height_m: float | None = None
    thickness_m: float | None = None
    mass_kg: float | None = None
    friction: float | None = None
    _overrides_json: str | None = field(default=None, repr=False)
    _resolved_profile: ToolProfile = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if not isinstance(self.name, str) or self.name not in TOOL_PROFILES:
            raise ValueError(f"Unknown simulated tool; choose from {', '.join(tool_names())}")
        profile, overrides = _with_profile_fields(
            self.name, json.loads(self._overrides_json) if self._overrides_json is not None else {})
        object.__setattr__(self, "_resolved_profile", profile)
        object.__setattr__(self, "_overrides_json",
                           json.dumps(overrides, sort_keys=True, separators=(",",":"), allow_nan=False) if overrides else None)
        for key in _PARAMETER_NAMES:
            value = getattr(self, key)
            if value is None:
                value = self.profile.defaults[key]
            _number(value, key, positive=True)
            if self.profile.family == "oem" and value != self.profile.defaults[key]:
                raise ValueError("OEM geometry is derived from the preserved upstream model")
            object.__setattr__(self, key, value)

    @property
    def profile(self):
        return self._resolved_profile

    @property
    def control(self):
        return self.profile.control if self._overrides_json is not None else PUSH_CALIBRATIONS[self.name]

    @property
    def pose(self):
        return self.control.pose

    @property
    def reach_m(self):
        return self.control.reach_m

    @property
    def gripper(self):
        return self.profile.gripper

    @property
    def supports_grasp(self):
        return self.profile.grasp_supported

    @property
    def contact_bodies(self):
        return frozenset(self.profile.contact_bodies)

    @property
    def body(self):
        return self.profile.tcp_body

    @property
    def tcp_geom(self):
        return self.profile.tcp_geom

    @property
    def tcp_axes(self):
        return _axes(self.profile.normal, self.profile.lateral)

    @property
    def contact_area_m2(self):
        """Planar box face area; OEM claw patches are governed by upstream geometry."""
        return None if not self.profile.surface_tcp else self.width_m * self.height_m

    @property
    def effective_inertia_kg_m2(self):
        """Nominal principal inertia (normal/lateral/up); OEM is read from its model."""
        if self.profile.family == "oem":
            return None
        if self.profile.inertia_kg_m2 is not None:
            return self.profile.inertia_kg_m2
        w, h, t = self.width_m, self.height_m, self.thickness_m
        return tuple(self.mass_kg * value / 12 for value in (w*w+h*h, t*t+h*h, t*t+w*w))

    @property
    def legacy_plate_geometry(self):
        return self.name == "plate" and self.profile.geometry_fingerprint == _R3_PLATE_GEOMETRY

    @property
    def needs_profile_hash(self):
        return self.profile.fingerprint != _LEGACY_PROFILE_HASHES.get(self.name)

    def to_dict(self):
        result = {"name": self.name}
        if self.profile.family != "oem":
            result.update({key: getattr(self, key) for key in _PARAMETER_NAMES})
        if self.needs_profile_hash:
            result[_PROFILE_HASH] = self.profile.fingerprint
        if self._overrides_json is not None:
            result[_OVERRIDES] = json.loads(self._overrides_json)
        return result


def configure_tool(name, *, dimensions=None, profile_updates=None, base=None):
    """Apply only explicit edits, optionally inheriting an existing experimental variant."""
    if dimensions is None:
        dimensions = {}
    if not isinstance(dimensions, dict) or not set(dimensions) <= set(_PARAMETER_NAMES):
        raise ValueError("Unknown end-effector dimension or mass parameter")
    if profile_updates is not None and not isinstance(profile_updates, dict):
        raise ValueError("Expected a set of numeric end-effector changes")
    updates = dict(profile_updates or {})
    if base is not None:
        base = resolve_tool(base)
        if base.name != name:
            raise ValueError("Cannot inherit settings from a different end effector")
        dimensions = {**{key: getattr(base, key) for key in _PARAMETER_NAMES}, **dimensions}
        inherited = json.loads(base._overrides_json) if base._overrides_json is not None else {}
        for key, value in updates.items():
            if key in ("control", "compliance") and isinstance(value, dict):
                value = {**inherited.get(key, {}), **value}
            inherited[key] = value
        updates = inherited
    return ToolSpec(name, **dimensions, _overrides_json=(
        json.dumps(updates, sort_keys=True, allow_nan=False) if updates else None))


def encode_tool_spec(value):
    """Canonical small payload for the existing Windows-to-WSL command channel."""
    raw = json.dumps(resolve_tool(value).to_dict(), sort_keys=True, separators=(",",":"), allow_nan=False).encode()
    return urlsafe_b64encode(raw).decode()


def decode_tool_spec(value):
    if (not isinstance(value, str) or len(value) > 4096
            or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", value)):
        raise ValueError("Invalid end-effector configuration payload")
    try:
        data = json.loads(urlsafe_b64decode(value))
    except (Base64Error, ValueError) as error:
        raise ValueError("Invalid end-effector configuration payload") from error
    if not isinstance(data, dict):
        raise ValueError("Expected tagged end-effector metadata")
    return resolve_tool(data)


def resolve_tool(value=None):
    if isinstance(value, ToolSpec):
        return value
    if isinstance(value, dict):
        allowed = {"name", _PROFILE_HASH, _OVERRIDES, *_PARAMETER_NAMES}
        if "name" not in value or not set(value) <= allowed:
            raise ValueError("Invalid tool metadata")
        kwargs = {key: _number(value[key], key, positive=True) for key in _PARAMETER_NAMES if key in value}
        tool = configure_tool(value["name"], dimensions=kwargs, profile_updates=value.get(_OVERRIDES))
        if tool.profile.family == "oem" and kwargs:
            raise ValueError("OEM metadata must not contain substitute geometry")
        marker = value.get(_PROFILE_HASH)
        if _PROFILE_HASH in value or _OVERRIDES in value or tool.needs_profile_hash:
            if not isinstance(marker, str) or marker != tool.profile.fingerprint:
                raise ValueError("Missing or mismatched end-effector profile fingerprint")
            if tool.profile.family != "oem" and len(kwargs) != len(_PARAMETER_NAMES):
                raise ValueError("Incomplete dimensions and physical parameters for tagged tool")
        return tool
    return ToolSpec("claw" if value is None else value)
