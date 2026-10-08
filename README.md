# GitCPU

**A tiny computer whose logic gates are Git three-way merges.**

4-bit words. 16 instructions. Four nibbles of RAM. Approximately one instruction
per second, if your definition of “approximately” is generous.

```sh
python3 -m gitcpu demo
```

Requires Python 3.9+ and Git 2.28+ on a Unix-like system. No packages to install.
The tested versions and actual timings are in [performance](docs/PERFORMANCE.md).
The full demo takes a few minutes. It creates fresh repositories under `runs/`
and never resets or rewrites the source repository.

The demo runs a countdown, forks a guessing game into wrong and correct guesses,
recomputes the winning execution, and displays the real Git graph and state diff.
Add `--interactive` to enter the first guess yourself:

```sh
python3 -m gitcpu demo --interactive
```

The terminal shows PC, accumulator, carry, all RAM, binary output lamps, commit
IDs and measured merges/time. On a TTY a live gate progress bar shows actual
completed merges. Redirected output is a readable transcript. Output values in
the game are `1` = too low, `2` = too high, `3` = correct. Those decisions belong
to the guest program; the front panel just prints its nibble.

```text
  [PC] → ROM mux → decoder → ALU / RAM → next-state mux → [clock]
  006  PC 6  A 3  C 1  RAM [7 0 0 0]  OUT ○○●● 3  <commit>  710 merges / <time>s
       guest says: 3
```

The display above illustrates the format, not a saved execution. A recorded
end-to-end transcript is in [demo.txt](docs/demo.txt).

## What actually computes?

Each wire is a one-line file containing `0` or `1`. For each primitive gate:

```sh
git merge-file -p left base right
```

A `0` base computes OR; a `1` base computes AND. Two rails encode each logical
bit, so NOT swaps wire references. AND/OR compute both rails with De Morgan's
laws. XOR, add/subtract, zero detection, ROM selection, instruction decode, RAM
addressing, conditional jumps and every register's next-state mux are built from
those operations. There is **no host-language runtime instruction dispatcher**.

Python generates the circuit, connects files, launches Git, captures input,
clocks completed snapshots, records commits and displays output. It never uses
host arithmetic to compute a guest instruction. A separate integer reference
model lives only under `tests/`. Read the precise [execution boundary](docs/BOUNDARY.md)
and [architecture / ISA](docs/ARCHITECTURE.md).

## Drive it yourself

```sh
python3 -m gitcpu assemble programs/guess.asm
python3 -m gitcpu new programs/guess.asm --name my-game
python3 -m gitcpu step runs/my-game                 # IN stalls; cycle is committed
python3 -m gitcpu fork runs/my-game HEAD guess-three
python3 -m gitcpu step runs/my-game --input 3
python3 -m gitcpu run runs/my-game
python3 -m gitcpu fork runs/my-game main guess-seven # restore the waiting cycle
python3 -m gitcpu step runs/my-game --input 7
python3 -m gitcpu run runs/my-game
python3 -m gitcpu replay runs/my-game

git -C runs/my-game log --all --graph --oneline --decorate
git -C runs/my-game diff guess-three guess-seven -- registers.txt memory/
```

`fork REPO REF NEW_BRANCH` is restoration plus safe continuation: it creates a
new branch at the saved cycle without deleting any future. It accepts commit
IDs, branch names and ordinary Git revision expressions. `run --interactive`
asks for input when the committed circuit says it is waiting. `run --limit N`
limits supplied clocks, not guest instructions. `step` can clock even a halted
machine; architectural registers remain frozen and event pulses clear.

Every commit contains the full state (both rails), ROM, source assembly, circuit
netlist, input history, output transcript and a copy of the engine source. The
human-readable register/memory files are views of the canonical `state.json`.
No process-local data is needed to resume. To use the preserved implementation
from a run, enter `runs/my-game/capsule`, then run:

```sh
python3 -m gitcpu replay ..
python3 -m gitcpu show ..
```

Replay invokes all merges again and compares every complete snapshot and I/O
history. It does not require identical commit timestamps or hashes. The Git
version must match the recorded run. The preserved source requires Python 3.9+;
this is not a bundled operating system or a bundled Git binary. If changing
directories selects another Git installation, put the recorded Git first on
PATH (for the measured Apple Git run, `PATH=/usr/bin:/bin:/usr/sbin:/sbin`).

A local branch named `origin/main` marks boot solely so the halt joke has a real
count. It is not a remote and nothing is pushed. At an actual halt you might see:

> CPU halted. Your processor is 247 commits ahead of origin/main.

The number is computed from the real graph; it is never hard-coded to 247.
Faults are only printed if the circuit raises the fault latch. An actual invalid
RAM address earns “Segmentation fault. Use git reflog to recover your brain.” We do not claim
that merging divergent futures creates a valid machine state; replay rejects
merge commits.

## Tests and measurements

```sh
python3 -m unittest discover -v
python3 -m gitcpu.benchmark --cycles 3
GITCPU_JOBS=1 python3 -m gitcpu demo   # straightforward sequential gate execution
```

Default execution uses four concurrent processes **on independent gates only**.
Each gate still gets a separate `git merge-file` invocation and its own
single-line files. No batching of multiple gates into text lines. Tests include
an actual counterexample to that tempting shortcut.

Tests use real Git merges throughout, including all 512 4-bit add/subtract cases.
Expect several minutes, not milliseconds. Test history repositories are retained
under `runs/` for inspection. See [test results and limits](docs/PERFORMANCE.md).

## Code map

- `gitcpu/circuit.py`: static dual-rail circuit generator and CPU wiring.
- `gitcpu/engine.py`: the small runtime merge harness; audit this first.
- `gitcpu/history.py`: synchronous snapshots, repositories, branches and replay.
- `gitcpu/assembler.py`: labels and 8-bit instruction encoding.
- `gitcpu/__main__.py`: terminal observer/input device and demo choreography.
- `programs/`: countdown and guessing-game guest source.
- `tests/reference.py`: independent test-only ISA oracle.

[Prior art and sources](docs/PRIOR_ART.md). No world-first or Turing-completeness
claim: this is a finite-state 4-bit machine with a very expensive clock.
