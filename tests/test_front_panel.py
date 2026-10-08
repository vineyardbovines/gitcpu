"""Observe the UI without supplying a second implementation of the CPU."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from gitcpu.__main__ import display, run
from gitcpu.engine import encode
from gitcpu.history import boot


class FrontPanel(unittest.TestCase):
    def test_errors_only_on_fault_and_halt_only_on_halt(self):
        with tempfile.TemporaryDirectory(prefix='gitcpu-panel-') as directory:
            path = Path(directory)
            (path / 'rom.json').write_text(json.dumps([0x44] * 16))
            machine = SimpleNamespace(path=path, git=lambda *args: '247')
            state = boot()
            def render():
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    display(machine, (state, {'merges': 10, 'seconds': 0.1}, 'abcdef0'))
                return output.getvalue()
            self.assertNotIn('fault', render())
            self.assertNotIn('halted', render())
            state['signals']['fault'] = encode(1, 1)
            self.assertIn('Segmentation fault. Use git reflog to recover your brain.', render())
            (path / 'rom.json').write_text(json.dumps([0xF0] * 16))
            self.assertIn('invalid instruction', render())
            self.assertNotIn('Segmentation', render())
            state['signals']['fault'] = encode(0, 1)
            state['signals']['halted'] = encode(1, 1)
            self.assertIn('247 commits ahead of origin/main', render())
