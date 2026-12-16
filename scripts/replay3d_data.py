"""Native desktop entry to the portable exact pose reader."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.replay3d import PoseReplay, load_pose_replay

__all__ = ['PoseReplay', 'load_pose_replay']
