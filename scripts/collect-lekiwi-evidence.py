"""Collect installed versions and existing acceptance artifacts; do not rerun experiments."""
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import numpy as np
import torch
import torchcodec

destination = Path(sys.argv[1])
destination.mkdir(parents=True, exist_ok=True)
repo = Path(os.environ.get('LEKIWI_ROOT', Path.home()/'projects/lekiwi'))
runtime = Path(os.environ.get('SRTP_LEKIWI_ROOT', Path.home()/'projects/srtp-lekiwi'))
versions = {name:metadata.version(name) for name in
            ('mujoco','numpy','lerobot','torch','torchvision','torchcodec','pyarrow','srtp-lekiwi')}
result = {'kernel':platform.release(), 'python':platform.python_version(), 'versions':versions,
          'upstream_commit':subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip(),
          'upstream_changes':subprocess.check_output(['git','-C',str(repo),'status','--short'],text=True),
          'cuda_runtime':torch.version.cuda, 'gpu':torch.cuda.get_device_name(),
          'torchcodec_import':'passed', 'display':os.getenv('DISPLAY'), 'wayland':os.getenv('WAYLAND_DISPLAY')}
artifacts = {
    'control-check.json':runtime/'runs/control-check.json',
    'pushing.json':runtime/'runs/push-visual/pushing_metrics.json',
    'collection.json':runtime/'runs/scripted-collection/demonstrations.json',
    'dataset.json':runtime/'runs/dataset-verified/lerobot.json',
    'training_metrics.json':runtime/'runs/training-verified/bc/training_metrics.json',
}
for name, source in artifacts.items():
    if not source.is_file():
        raise FileNotFoundError(source)
    shutil.copyfile(source, destination/name)
with np.load(runtime/'runs/terminal-test.npz',allow_pickle=False) as archive:
    events = json.loads((runtime/'runs/terminal-test/keyboard-events.json').read_text())
    keyboard = {'source':'CLI stdin test, not human expert demonstrations', 'frames':len(archive['states']),
                'keys':[row['key'] for row in events],
                'nonzero_base_action_frames':int(np.any(archive['actions'][:,6:] != 0,axis=1).sum()),
                'shoulder_range_deg':float(np.ptp(archive['states'][:,0])),
                'base_xy_travel_m':float(np.linalg.norm(archive['states'][-1,6:8]-archive['states'][0,6:8]))}
assert keyboard['nonzero_base_action_frames'] > 0 and keyboard['shoulder_range_deg'] > 1
(destination/'keyboard.json').write_text(json.dumps(keyboard,indent=2)+'\n')
freeze = subprocess.check_output([str(Path.home()/'.local/bin/uv'),'pip','freeze','--python',sys.executable],text=True)
(destination/'requirements-native.txt').write_text(freeze)
(destination/'environment.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
