import copy
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from gitcpu.assembler import assemble
from gitcpu.circuit import Circuit, cpu
from gitcpu.engine import MergeEngine, clean_env, decode, encode
from gitcpu.history import Machine, PROJECT, boot, transition
from tests.reference import step as reference_step


class GitCPU(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = MergeEngine()

    def evaluate(self, c, inputs):
        outputs, stats = self.engine.evaluate(c.export(), inputs)
        self.assertEqual(stats['merges'], len(c.gates))
        return {key: decode(value) for key, value in outputs.items()}

    def test_01_primitive_truth_tables(self):
        # Independent of Circuit.raw and its constant folding.
        with tempfile.TemporaryDirectory(prefix='gitcpu-truth-') as directory:
            root = Path(directory)
            for value in (0, 1):
                (root / str(value)).write_text(f'{value}\n')
            for base, a, b in itertools.product((0, 1), repeat=3):
                p = subprocess.run([self.engine.binary, 'merge-file', '-p',
                                    str(root / str(a)), str(root / str(base)),
                                    str(root / str(b))], cwd=root,
                                   env=clean_env(), capture_output=True)
                self.assertEqual(p.returncode, 0)
                self.assertEqual(p.stdout, f'{(a | b) if base == 0 else (a & b)}\n'.encode())

    def test_02_composed_complete_truth_tables(self):
        c = Circuit()
        a, b, s = [c.input(n)[0] for n in ('a', 'b', 's')]
        total, carry = c.add([a], [b], s)
        c.outputs = {'and': [c.AND(a, b)], 'or': [c.OR(a, b)],
                     'not': [c.NOT(a)], 'xor': [c.XOR(a, b)],
                     'mux': [c.mux(s, a, b)], 'equal': [c.equal([a], [b])],
                     'sum': total, 'carry': [carry]}
        for av, bv, sv in itertools.product((0, 1), repeat=3):
            result = self.evaluate(c, dict(a=encode(av, 1), b=encode(bv, 1), s=encode(sv, 1)))
            self.assertEqual(result, {'and': av & bv, 'or': av | bv, 'not': 1-av,
                                      'xor': av ^ bv, 'mux': av if sv else bv,
                                      'equal': int(av == bv), 'sum': (av+bv+sv) % 2,
                                      'carry': (av+bv+sv) // 2})

    def test_03_exhaustive_four_bit_arithmetic(self):
        c = Circuit()
        a, b, sub = c.input('a', 4), c.input('b', 4), c.input('sub')[0]
        result, carry = c.add(a, [c.XOR(x, sub) for x in b], sub)
        c.outputs = {'result': result, 'carry': [carry]}
        for av, bv, subtract in itertools.product(range(16), range(16), range(2)):
            actual = self.evaluate(c, dict(a=encode(av), b=encode(bv), sub=encode(subtract, 1)))
            n = av - bv if subtract else av + bv
            self.assertEqual(actual, {'result': n % 16,
                                     'carry': int(n >= 0) if subtract else int(n >= 16)},
                             (av, bv, subtract))

    def test_04_eight_bit_ripple_overflow(self):
        c = Circuit()
        a, b = c.input('a', 8), c.input('b', 8)
        total, carry = c.add(a, b)
        c.outputs = {'sum': total, 'carry': [carry]}
        for av, bv in [(0, 0), (255, 1), (127, 1), (255, 255), (85, 170), (128, 128)]:
            self.assertEqual(self.evaluate(c, dict(a=encode(av, 8), b=encode(bv, 8))),
                             {'sum': (av+bv) % 256, 'carry': (av+bv) // 256})

    def assert_cpu(self, rom, state, value=None):
        before = copy.deepcopy(state)
        actual, stats = transition(self.engine, cpu(rom), state, value)
        expected = reference_step(rom, {k: decode(v) for k, v in state['signals'].items()}, value)
        self.assertEqual({k: decode(v) for k, v in actual['signals'].items()}, expected)
        self.assertEqual(state, before, 'clock must not mutate previous state')
        return actual

    def test_05_isa_against_independent_reference(self):
        rng = random.Random(17)
        rom = [(i << 4) | (i % 4 if i in (4, 5) else (i * 7) % 16) for i in range(16)]
        # Every opcode at every flag combination; fetch all 16 PC addresses.
        for pc, a_zero, carry in itertools.product(range(16), range(2), range(2)):
            state = boot()
            state['signals']['pc'] = encode(pc)
            state['signals']['a'] = encode(0 if a_zero else rng.randrange(1, 16))
            state['signals']['carry'] = encode(carry, 1)
            for i in range(4):
                state['signals'][f'm{i}'] = encode(rng.randrange(16))
            self.assert_cpu(rom, state, 11 if carry else None)

    def test_06_all_memory_addresses_and_traps(self):
        # All 16 encoded addresses, including faults. No accidental wrap to 2 bits.
        for op, address in itertools.product((4, 5), range(16)):
            rom = [0x00, (op << 4) | address] + [0xB0] * 14
            state = boot()
            state['signals']['pc'] = encode(1)
            state['signals']['a'] = encode(13)
            for i in range(4):
                state['signals'][f'm{i}'] = encode(i + 5)
            self.assert_cpu(rom, state)

    def test_07_synchronous_feedback_and_io(self):
        rom = assemble('IN\nST 1\nLDI 0\nLD 1\nADDI 1\nOUT\nHALT')
        state = boot()
        for value in [None, None, 15, None, None, None, None, None, None, 7]:
            state = self.assert_cpu(rom, state, value)
        self.assertEqual(state['output'], [0])
        self.assertEqual(decode(state['signals']['carry']), 1)
        self.assertEqual(decode(state['signals']['m1']), 15)
        self.assertEqual(decode(state['signals']['halted']), 1)
        self.assertEqual(decode(state['signals']['emit']), 0)
        # PC wrap and frozen fault.
        state = boot()
        state['signals']['pc'] = encode(15)
        self.assertEqual(decode(self.assert_cpu([0]*16, state)['signals']['pc']), 0)
        state['signals']['fault'] = encode(1, 1)
        self.assert_cpu([0x10]*16, state, 5)

    def test_08_assembler(self):
        self.assertEqual(assemble('start: LDI 0xf\nJMP start')[:2], [0x1F, 0x60])
        for source in ('x: NOP\nx: NOP', 'LD 4', 'LDI 16', 'IN 1', 'JMP missing',
                       'NOP\n'*17, 'HALT\nend:\nJMP end\n' + 'NOP\n'*15):
            with self.assertRaises(ValueError):
                assemble(source)

    def test_09_rail_validation(self):
        c = Circuit()
        a = c.input('a')[0]
        c.outputs['a'] = [a]
        for invalid in [['0', '0'], ['1', '1'], ['x', '0']]:
            with self.assertRaises(ValueError):
                self.evaluate(c, {'a': [invalid]})
        c.pairs.append(('0', '0'))
        with self.assertRaises(ValueError):
            self.evaluate(c, {'a': encode(0, 1)})

    def test_10_adjacent_lines_are_not_independent(self):
        with tempfile.TemporaryDirectory(prefix='gitcpu-batching-') as directory:
            root = Path(directory)
            for name, content in [('base', '0\n0\n'), ('a', '1\n0\n'), ('b', '0\n1\n')]:
                (root / name).write_text(content)
            p = subprocess.run([self.engine.binary, 'merge-file', '-p',
                                str(root/'a'), str(root/'base'), str(root/'b')],
                               cwd=root, env=clean_env(), capture_output=True)
            self.assertNotEqual((p.returncode, p.stdout), (0, b'1\n1\n'))

    def test_11_history_replay_fork_hooks_and_resume(self):
        machine = Machine.create('IN\nST 0\nOUT\nHALT')
        # A hook which would break commits must never execute.
        hook = machine.path / '.git' / 'hooks' / 'pre-commit'
        hook.parent.mkdir(exist_ok=True)
        hook.write_text('#!/bin/sh\nexit 99\n')
        hook.chmod(0o755)
        machine.step()
        checkpoint = machine.git('rev-parse', 'HEAD')
        results = {}
        for branch, value in [('low', 3), ('high', 7), ('same', 3)]:
            machine = machine.fork(checkpoint, branch)
            # Reload from disk on every clock. There is no hidden runtime state.
            for pin in [value, None, None, None]:
                machine = Machine(machine.path)
                machine.step(pin)
            self.assertEqual(machine.state()['output'], [value])
            self.assertEqual(machine.replay(), 5)
            results[branch] = machine.state()
        self.assertEqual(results['low'], results['same'])
        self.assertNotEqual(results['low'], results['high'])
        self.assertIn('clock', machine.git('log', '--all', '--oneline'))
        self.assertIn('-3', machine.git('diff', 'low', 'high', '--', 'memory/0.txt'))
        self.assertEqual(machine.git('merge-base', 'low', 'high'), checkpoint)
        self.assertEqual(machine.git('status', '--porcelain'), '')
        # Run the preserved implementation in a fresh interpreter.
        shown = subprocess.check_output(['python3', '-m', 'gitcpu', 'show', str(machine.path)],
                                        cwd=machine.path / 'capsule').decode()
        self.assertIn('output = 3', shown)
        (machine.path / 'registers.txt').write_text('unsaved work\n')
        with self.assertRaises(ValueError):
            machine.fork(checkpoint, 'must-not-clobber')
        self.assertEqual((machine.path / 'registers.txt').read_text(), 'unsaved work\n')
        print(f'\nHistory test repository retained: {machine.path}', flush=True)

    def test_12_configuration_isolation_and_serial_equivalence(self):
        c = Circuit()
        a, b = c.input('a')[0], c.input('b')[0]
        c.outputs['result'] = [c.XOR(a, b)]
        inputs = dict(a=encode(1, 1), b=encode(0, 1))
        with patch.dict(os.environ, {'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'merge.conflictStyle',
                                     'GIT_CONFIG_VALUE_0': 'invalid', 'GIT_DIR': '/nonexistent'}):
            serial, _ = MergeEngine(jobs=1).evaluate(c.export(), inputs)
            parallel, _ = MergeEngine(jobs=4).evaluate(c.export(), inputs)
        self.assertEqual(serial, parallel)


if __name__ == '__main__':
    unittest.main(verbosity=2)
