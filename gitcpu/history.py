"""Project-owned execution repositories and synchronous clocks."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

from .assembler import assemble
from .circuit import cpu
from .engine import MergeEngine, clean_env, decode, encode, validate_pair

PROJECT = Path(__file__).resolve().parent.parent
RUNS = PROJECT / 'runs'
MARKER = 'gitcpu-execution-v1'


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def boot():
    widths = dict(a=4, pc=4, carry=1, halted=1, fault=1, out=4,
                  wait=1, take=1, emit=1, m0=4, m1=4, m2=4, m3=4)
    return dict(cycle=0, signals={k: encode(0, w) for k, w in widths.items()},
                inputs=[], output=[])


def transition(engine, circuit, state, value=None, progress=None):
    """Snapshot -> evaluate all gates -> new snapshot. No in-place feedback."""
    pins = dict(input=encode(0 if value is None else value),
                ready=encode(int(value is not None), 1))
    signals, stats = engine.evaluate(circuit, dict(state['signals'], **pins), progress)
    # This is I/O capture and clock bookkeeping, not instruction semantics.
    output = list(state['output'])
    if decode(signals['emit']):
        output.append(decode(signals['out']))
    next_state = dict(cycle=state['cycle'] + 1, signals=signals,
                      inputs=state['inputs'] + [pins], output=output)
    return next_state, stats


class Machine:
    def __init__(self, path):
        self.path = Path(path).resolve()
        # Never accept the source repository or an arbitrary other repository.
        if not (self.path / '.git').is_dir():
            raise ValueError('not a standalone execution repository')
        if (self.path / 'machine-id').read_text().strip() != MARKER:
            raise ValueError('not a GitCPU execution repository')
        self.engine = MergeEngine()
        self.circuit = json.loads((self.path / 'circuit.json').read_text())
        self.manifest = json.loads((self.path / 'manifest.json').read_text())
        if self.manifest['git'] != self.engine.version:
            raise ValueError(f'Git version mismatch: saved {self.manifest["git"]!r}, '
                             f'found {self.engine.version!r}; select the saved Git version on PATH')
        self.assert_clean()

    def git(self, *args):
        return subprocess.check_output(
            [self.engine.binary, '-c', 'core.hooksPath=' + os.devnull,
             '-c', 'core.fsmonitor=false', '-c', 'core.attributesFile=' + os.devnull,
             '-c', 'commit.gpgSign=false', '-c', 'gc.auto=0',
             '-c', 'user.name=GitCPU', '-c', 'user.email=cpu@git.invalid',
             *args], cwd=self.path, env=clean_env(), stderr=subprocess.PIPE).decode().strip()

    @classmethod
    def create(cls, source, name=None):
        # Parse/compile before touching disk; existing directories are never reused.
        rom = assemble(source)
        circuit = cpu(rom)
        RUNS.mkdir(exist_ok=True)
        name = name or time.strftime('run-%Y%m%d-%H%M%S') + f'-{time.time_ns() % 1000000:06d}'
        if not name or name in ('.', '..') or any(ch not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for ch in name):
            raise ValueError('run name must contain only letters, digits, - and _')
        path = RUNS / name
        path.mkdir()
        obj = object.__new__(cls)
        obj.path, obj.engine, obj.circuit = path, MergeEngine(), circuit
        # Empty template and explicit hooks override: no inherited executable hooks.
        obj.git('init', '--quiet', '--template=', '--initial-branch=main')
        (path / 'machine-id').write_text(MARKER + '\n')
        (path / '.gitattributes').write_text('* -filter -text -ident\n')
        (path / '.gitignore').write_text('__pycache__/\n*.pyc\n')
        (path / 'program.asm').write_text(source)
        dump(path / 'rom.json', rom)
        dump(path / 'circuit.json', circuit)
        obj.manifest = {'format': 1, 'git': obj.engine.version,
                        'merges_per_cycle': len(circuit['gates'])}
        dump(path / 'manifest.json', obj.manifest)
        capsule = path / 'capsule' / 'gitcpu'
        capsule.mkdir(parents=True)
        for file in (PROJECT / 'gitcpu').glob('*.py'):
            shutil.copyfile(file, capsule / file.name)
        obj.save(boot())
        obj.commit('boot: immutable ROM, circuit, engine and initial state')
        obj.git('branch', 'origin/main')  # LOCAL baseline for the ahead-of-origin joke.
        return obj

    def assert_clean(self):
        if self.git('status', '--porcelain'):
            raise ValueError('execution repository has uncommitted changes; preserve/commit them before continuing')

    def state(self):
        state = json.loads((self.path / 'state.json').read_text())
        for word in state['signals'].values():
            for pair in word:
                validate_pair(pair)
        return state

    def save(self, state):
        dump(self.path / 'state.json', state)
        lines = [f'cycle = {state["cycle"]}']
        for key, rails in sorted(state['signals'].items()):
            lines.append(f'{key:6} = {decode(rails):X}')
        lines.append('output = ' + ' '.join(f'{v:X}' for v in state['output']))
        (self.path / 'registers.txt').write_text('\n'.join(lines) + '\n')
        # Each memory cell is separately diffable, in addition to canonical rails.
        memory = self.path / 'memory'
        memory.mkdir(exist_ok=True)
        for i in range(4):
            (memory / f'{i}.txt').write_text(f'{decode(state["signals"][f"m{i}"]):X}\n')

    def commit(self, message):
        self.git('add', '--all')
        self.git('commit', '--quiet', '-m', message)
        return self.git('rev-parse', '--short', 'HEAD')

    def step(self, value=None, progress=None):
        self.assert_clean()
        old = self.state()
        state, stats = transition(self.engine, self.circuit, old, value, progress)
        self.save(state)
        sig = state['signals']
        sha = self.commit(f'clock {state["cycle"]:04d}: PC={decode(sig["pc"]):X} A={decode(sig["a"]):X} OUT={decode(sig["out"]):X}')
        return state, stats, sha

    def fork(self, ref, branch):
        self.assert_clean()
        commit = self.git('rev-parse', '--verify', '--end-of-options', ref + '^{commit}')
        self.git('check-ref-format', '--branch', branch)
        if branch.startswith('-'):
            raise ValueError('invalid branch name')
        self.git('switch', '--quiet', '-c', branch, commit)
        # The restored circuit and manifest, not the current source tree, govern.
        return Machine(self.path)

    def replay(self, progress=None):
        self.assert_clean()
        commits = self.git('rev-list', '--reverse', 'HEAD').splitlines()
        if any(len(self.git('rev-list', '--parents', '-n', '1', sha).split()) > 2 for sha in commits):
            raise ValueError('merged histories are not valid execution traces')
        state = json.loads(self.git('show', f'{commits[0]}:state.json'))
        replay_circuit = json.loads(self.git('show', f'{commits[0]}:circuit.json'))
        for index, sha in enumerate(commits[1:], 1):
            expected = json.loads(self.git('show', f'{sha}:state.json'))
            if json.loads(self.git('show', f'{sha}:circuit.json')) != replay_circuit:
                raise ValueError('circuit changed within execution history')
            pins = expected['inputs'][-1]
            # Feed the exact recorded dual rails. No round-trip through guest integers.
            signals, _ = self.engine.evaluate(replay_circuit, dict(state['signals'], **pins))
            output = list(state['output'])
            if decode(signals['emit']):
                output.append(decode(signals['out']))
            state = dict(cycle=state['cycle'] + 1, signals=signals,
                         inputs=state['inputs'] + [pins], output=output)
            if state != expected:
                raise AssertionError(f'replay mismatch at {sha}')
            if progress:
                progress(index, len(commits) - 1, sha)
        return len(commits) - 1
