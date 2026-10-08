"""Runtime boundary: route bytes through Git; never evaluate Boolean functions."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


def git_binary():
    binary = shutil.which('git')
    if not binary:
        raise RuntimeError('Git is required')
    return binary


def clean_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_ATTR_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0', LC_ALL='C')
    return env


def encode(value, width=4):
    """Only for external inputs, boot constants, assemblers and tests."""
    if not 0 <= value < 2 ** width:
        raise ValueError(f'{value} does not fit in {width} bits')
    return [[str((value >> i) & 1), str(1 - ((value >> i) & 1))]
            for i in range(width)]


def decode(rails):
    """Only for observers, validation, and test oracles. Never drives gates."""
    return sum(int(pair[0]) << i for i, pair in enumerate(rails))


def validate_pair(pair):
    if list(pair) not in [['0', '1'], ['1', '0']]:
        raise ValueError(f'broken dual rail: {pair!r}')


class MergeEngine:
    def __init__(self, jobs=None):
        self.jobs = int(os.environ.get("GITCPU_JOBS", "4")) if jobs is None else jobs
        if not 1 <= self.jobs <= 32:
            raise ValueError("GITCPU_JOBS must be 1..32")
        self.binary = git_binary()
        self.version = subprocess.check_output([self.binary, '--version'],
                                               env=clean_env()).decode().strip()

    def evaluate(self, netlist, inputs, progress=None):
        if netlist['format'] != 1:
            raise ValueError('unsupported circuit format')
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix='gitcpu-gates-') as directory:
            root = Path(directory)
            env = clean_env()
            env['GIT_CEILING_DIRECTORIES'] = str(root.parent)
            paths, values = {}, {}

            def put(name, value):
                if value not in ('0', '1'):
                    raise ValueError('gate output must be exactly one bit')
                # Filenames are allocated by the harness, not netlist names.
                path = root / str(len(paths))
                path.write_text(value + '\n')
                paths[name], values[name] = str(path), value

            put('0', '0')
            put('1', '1')
            for name, wires in netlist['inputs'].items():
                if len(inputs[name]) != len(wires):
                    raise ValueError(f'incorrect input width: {name}')
                for pair, names in zip(inputs[name], wires):
                    validate_pair(pair)
                    for wire, value in zip(names, pair):
                        put(wire, value)
            count = len(netlist['gates'])
            # Level scheduling depends only on wire topology. Each gate retains
            # its own single-line merge; no textual multi-gate batching occurs.
            depths = {name: 0 for name in paths}
            layers = {}
            for gate in netlist['gates']:
                out, base, left, right, stage = gate
                if base not in ('0', '1') or out in depths:
                    raise ValueError('invalid gate')
                depth = 1 + max(depths[left], depths[right])
                depths[out] = depth
                layers.setdefault(depth, []).append(gate)

            def merge(gate):
                out, base, left, right, stage = gate
                p = subprocess.run(
                    [self.binary, '-c', 'core.hooksPath=' + os.devnull,
                     'merge-file', '-p', paths[left], paths[base], paths[right]],
                    cwd=root, env=env, capture_output=True)
                if p.returncode != 0 or p.stdout not in (b'0\n', b'1\n'):
                    raise RuntimeError(f'Git merge gate {out} failed: {p.stderr!r} {p.stdout!r}')
                return out, p.stdout.decode().strip()

            completed = 0
            if self.jobs == 1:
                for gate in netlist['gates']:
                    put(*merge(gate))
                    completed += 1
                    if progress and (completed % 64 == 0 or completed == count):
                        progress(completed, count, gate[4])
            else:
                with ThreadPoolExecutor(max_workers=self.jobs) as pool:
                    for layer in layers.values():
                        # Materialize all results before changing the wire map.
                        results = list(pool.map(merge, layer))
                        for out, value in results:
                            put(out, value)
                        completed += len(layer)
                        if progress:
                            progress(completed, count, layer[-1][4])
            # Verify *every* dual-rail intermediate, without repairing any.
            for positive, negative in netlist['pairs']:
                validate_pair([values[positive], values[negative]])
            outputs = {name: [[values[p], values[n]] for p, n in wires]
                       for name, wires in netlist['outputs'].items()}
        return outputs, {'merges': count, 'seconds': time.perf_counter() - started}
