"""Measure real merge clocks, including complete execution commits."""
import argparse
import json
import platform
import statistics
import time

from .engine import MergeEngine
from .history import Machine, PROJECT


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cycles', type=int, default=3)
    args = p.parse_args()
    if args.cycles < 1:
        p.error('--cycles must be positive')
    result = {'platform': platform.platform(), 'python': platform.python_version(),
              'git': MergeEngine().version, 'runs': []}
    for program in ('countdown', 'guess'):
        source = (PROJECT / 'programs' / f'{program}.asm').read_text()
        for jobs in (1, 4):
            machine = Machine.create(source)
            machine.engine = MergeEngine(jobs=jobs)
            times, wall = [], []
            for _ in range(args.cycles):
                started = time.perf_counter()
                _, stats, _ = machine.step()
                wall.append(time.perf_counter() - started)
                times.append(stats['seconds'])
            row = dict(program=program, jobs=jobs, merges_per_cycle=len(machine.circuit['gates']),
                       seconds=times, median_seconds=statistics.median(times),
                       committed_seconds=wall, median_committed_seconds=statistics.median(wall))
            result['runs'].append(row)
            print(json.dumps(row), flush=True)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
