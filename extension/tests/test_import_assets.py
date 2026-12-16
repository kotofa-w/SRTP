"""Verify import keeps source bytes, provenance and episode boundaries."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from srtp_lekiwi.data import tool_marker, trajectory_tool
from srtp_lekiwi.import_assets import import_assets
from srtp_lekiwi.tools import resolve_tool


class ImportAssetsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / 'managed'
        self.output.mkdir()

    def record(self, label, tool=None, scene='push', episodes=1):
        source = self.root / label
        source.mkdir()
        path = source / 'trajectory.npz'
        rows = episodes * 3
        arrays = dict(states=np.zeros((rows, 15), dtype=np.float32),
                      actions=np.zeros((rows, 9), dtype=np.float32),
                      timestamps=np.tile(np.arange(3) / 30, episodes),
                      episode_index=np.repeat(np.arange(episodes), 3),
                      object_quat=np.tile([1., 0., 0., 0.], (rows, 1)))
        info = dict(source='scripted', frames=rows, episodes=episodes, metadata={'scene': scene})
        if tool:
            info['metadata']['tool'] = resolve_tool(tool).to_dict()
            arrays['srtp_tool_json'] = tool_marker(tool)
        np.savez_compressed(path, **arrays)
        path.with_suffix('.json').write_text(json.dumps(info), encoding='utf-8')
        return path

    def test_legacy_record_copy_and_provenance(self):
        source = self.record('old-claw', episodes=2)
        original_bytes = source.read_bytes()
        original_info = source.with_suffix('.json').read_bytes()
        result = import_assets(source, 'trajectory', self.output)
        self.assertEqual(result['tool'], {'name': 'claw'})
        self.assertEqual(result['episodes'], 2)
        self.assertEqual(result['trajectory_sha256'], hashlib.sha256(original_bytes).hexdigest())
        imported = self.output / 'trajectory.npz'
        self.assertEqual(original_bytes, imported.read_bytes())
        self.assertEqual(original_bytes, source.read_bytes())
        self.assertEqual(original_info, source.with_suffix('.json').read_bytes())
        with np.load(imported, allow_pickle=False) as data:
            np.testing.assert_array_equal(data['episode_index'], [0, 0, 0, 1, 1, 1])

    def test_tagged_plate_does_not_fall_back_to_claw(self):
        source = self.record('plate', tool='plate')
        source.with_suffix('.json').unlink()
        with self.assertRaisesRegex(ValueError, 'JSON'):
            import_assets(source, 'trajectory', self.output)
        self.assertFalse((self.output / 'import.json').exists())

    def test_existing_record_retains_its_artifact_and_identity(self):
        source = self.record('plate', tool='plate')
        manifest = source.with_name('record.json')
        manifest.write_text(json.dumps({'id': 'original_1', 'label': '试采', 'scene': 'push',
                                        'files': {'trajectory': source.name}}), encoding='utf-8')
        # The export can be imported without access to any original runs tree.
        result = import_assets(manifest, 'record', self.output)
        self.assertEqual(result['source_record_id'], 'original_1')
        self.assertEqual((self.output / 'source-record.json').read_bytes(), manifest.read_bytes())
        self.assertEqual(result['source_manifest_sha256'], hashlib.sha256(manifest.read_bytes()).hexdigest())
        self.assertEqual(result['tool'], resolve_tool('plate').to_dict())
        copied = self.output / 'trajectory.npz'
        with np.load(copied, allow_pickle=False) as data:
            tool = trajectory_tool(json.loads(copied.with_suffix('.json').read_text()), data)
        self.assertEqual(tool, result['tool'])

    def test_record_does_not_follow_external_artifact_path(self):
        source = self.root / 'record.json'
        source.write_text(json.dumps({'files': {'trajectory': '../absent.npz'}}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '同一实验目录'):
            import_assets(source, 'record', self.output)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_dataset_does_not_accept_an_unrecognized_schema(self):
        (self.root / 'meta').mkdir()
        (self.root / 'meta/info.json').write_text('{"codebase_version":"v2"}')
        with self.assertRaisesRegex(ValueError, 'LeRobot v3'):
            import_assets(self.root, 'dataset', self.output)


if __name__ == '__main__':
    unittest.main()
