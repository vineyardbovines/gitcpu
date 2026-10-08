"""A terminal front panel. Observes signals and supplies external inputs only."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from .assembler import assemble
from .engine import decode
from .history import Machine, PROJECT


def progress(done, total, stage):
    if sys.stdout.isatty():
        size = 24
        filled = done * size // max(total, 1)
        print(f'\r  merge-file [{"━" * filled}{"·" * (size - filled)}] '
              f'{done:4}/{total}  {stage:8}', end='', flush=True)
        if done == total:
            print()


def display(machine, result):
    state, stats, sha = result
    s = {k: decode(v) for k, v in state['signals'].items()}
    lamps = ''.join('●' if s['out'] & (1 << i) else '○' for i in (3, 2, 1, 0))
    print(f'  {state["cycle"]:03}  PC {s["pc"]:X}  A {s["a"]:X}  C {s["carry"]}  '
          f'RAM [{s["m0"]:X} {s["m1"]:X} {s["m2"]:X} {s["m3"]:X}]  '
          f'OUT {lamps} {s["out"]:X}  {sha}  '
          f'{stats["merges"]} merges / {stats["seconds"]:.2f}s', flush=True)
    if s['emit']:
        print(f'       guest says: {s["out"]:X}', flush=True)
    if s['fault']:
        # Diagnostic disassembly only: this does not drive machine state.
        instruction = json.loads((machine.path / 'rom.json').read_text())[s['pc']]
        if instruction >> 4 in (4, 5) and instruction & 15 >= 4:
            print('Segmentation fault. Use git reflog to recover your brain.')
        else:
            print('CPU fault: invalid instruction. State is committed.')
    if s['halted']:
        ahead = machine.git('rev-list', '--count', 'origin/main..HEAD')
        print(f'CPU halted. Your processor is {ahead} commits ahead of origin/main.')


def run(machine, limit=64, interactive=False):
    for _ in range(limit):
        signals = machine.state()['signals']
        if decode(signals['halted']) or decode(signals['fault']):
            return
        value = None
        if decode(signals['wait']):
            if not interactive:
                print('  Waiting for input. Supply it with: python3 -m gitcpu step RUN --input N')
                return
            while True:
                try:
                    value = int(input('  Guess a nibble (0–15): '), 0)
                    if 0 <= value <= 15:
                        break
                except ValueError:
                    pass
                print('  Enter a number from 0 to 15.')
        display(machine, machine.step(value, progress))
    print(f'Clock budget reached ({limit}); state is committed and resumable.')


def demo(interactive=False):
    print('\n  G I T C P U  /  a processor with commitment issues\n')
    print('  [PC] → ROM mux → decoder → ALU / RAM → next-state mux → [clock]')
    print('  Every AND/OR rail is a real git merge-file. NOT crosses two wires.\n')
    arithmetic = Machine.create((PROJECT / 'programs/countdown.asm').read_text())
    print('ACT I — Countdown. Guest arithmetic, branching, store and load.')
    print(f'  Repository: {arithmetic.path}')
    run(arithmetic)
    print('\nACT II — Guess 7.  Guest output: 1=too low · 2=too high · 3=hit')
    game = Machine.create((PROJECT / 'programs/guess.asm').read_text())
    print(f'  Repository: {game.path}')
    display(game, game.step(progress=progress))
    checkpoint = game.git('rev-parse', 'HEAD')
    game.git('branch', 'checkpoint', checkpoint)
    game = game.fork(checkpoint, 'guess-low')
    if interactive:
        run(game, interactive=True)
    else:
        print('  Input device supplies 3.')
        display(game, game.step(3, progress))
        run(game)
    print('\nACT III — Restore checkpoint. Same past, different input.')
    game = game.fork(checkpoint, 'guess-hit')
    display(game, game.step(7, progress))
    run(game)
    print('\n  Recomputing the winning branch through Git for deterministic replay…', flush=True)
    count = game.replay(lambda i, n, sha: print(f'    replay {i}/{n} ✓ {sha[:7]}', flush=True))
    print(f'  Verified {count} cycles; every saved state and I/O event matches.\n')
    print(game.git('log', '--all', '--graph', '--oneline', '--decorate'))
    print('\n  Divergent futures — git diff guess-low guess-hit -- registers.txt memory/')
    print(game.git('diff', 'guess-low', 'guess-hit', '--', 'registers.txt', 'memory/'))
    print(f'\n  Keep exploring: git -C {game.path} log --all --graph --oneline')
    print('  Branches are alternative executions. Merging them is not a CPU operation.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    d = commands.add_parser('demo', help='countdown + divergent guessing game + replay')
    d.add_argument('--interactive', action='store_true')
    a = commands.add_parser('assemble')
    a.add_argument('source', type=Path)
    n = commands.add_parser('new')
    n.add_argument('source', type=Path)
    n.add_argument('--name')
    for name in ('step', 'run', 'show', 'fork', 'replay'):
        p = commands.add_parser(name)
        p.add_argument('repo', type=Path)
        if name == 'step':
            p.add_argument('--input', type=lambda x: int(x, 0))
        if name == 'run':
            p.add_argument('--limit', type=int, default=64)
            p.add_argument('--interactive', action='store_true')
        if name == 'fork':
            p.add_argument('ref')
            p.add_argument('branch')
    args = parser.parse_args()
    try:
        if args.command == 'demo':
            demo(args.interactive)
        elif args.command == 'assemble':
            print(json.dumps(assemble(args.source.read_text())))
        elif args.command == 'new':
            print(Machine.create(args.source.read_text(), args.name).path)
        else:
            machine = Machine(args.repo)
            if args.command == 'step':
                display(machine, machine.step(args.input, progress))
            elif args.command == 'run':
                run(machine, args.limit, args.interactive)
            elif args.command == 'show':
                print((machine.path / 'registers.txt').read_text())
            elif args.command == 'fork':
                machine.fork(args.ref, args.branch)
                print(f'Restored {args.ref} on {args.branch}')
            elif args.command == 'replay':
                print(f'Verified {machine.replay()} cycles')
    except EOFError:
        parser.exit(0, 'Input closed; the last committed cycle is available to resume.\n')
    except KeyboardInterrupt:
        parser.exit(130, '\nClock interrupted; inspect the last commit and any uncommitted snapshot files.\n')
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as e:
        parser.exit(1, f'GitCPU: {e}\n')


if __name__ == '__main__':
    main()
