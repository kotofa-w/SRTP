"""Use the same registry from the native desk without adding dependencies to legacy V28."""
from functools import lru_cache
import json
from pathlib import Path
import sys

extension = Path(__file__).resolve().parents[1] / "extension"
if str(extension) not in sys.path:
    sys.path.insert(0, str(extension))


@lru_cache(maxsize=1)
def tool_labels():
    data = json.loads((extension / "srtp_lekiwi" / "tool_profiles.json").read_text(encoding="utf-8"))
    return {name: profile["label_zh"] for name, profile in data["tools"].items()}


def tool_label(value):
    name = value.get("name") if isinstance(value, dict) else getattr(value, "name", value)
    return tool_labels().get(name, "末端未知") if isinstance(name, str) else "末端未知"


def resolve_tool(value=None):
    from srtp_lekiwi.tools import resolve_tool as resolve
    return resolve(value)


def tool_names():
    from srtp_lekiwi.tools import tool_names as names
    return names()


def configure_tool(name, **options):
    from srtp_lekiwi.tools import configure_tool as configure
    return configure(name, **options)


def encode_tool_spec(value):
    from srtp_lekiwi.tools import encode_tool_spec as encode
    return encode(value)


def contact_normal_wrist(value, rpy=None):
    """Use the MJCF builder's order and native geometry axis, rather than a UI approximation."""
    from srtp_lekiwi.tool_mjcf import _mount_rotation
    tool = resolve_tool(value)
    angles = tool.profile.mount_rpy_deg if rpy is None else rpy
    return tuple(map(float, _mount_rotation(angles) @ tool.tcp_axes[:, 0]))
