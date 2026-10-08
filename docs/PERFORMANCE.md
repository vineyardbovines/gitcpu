# Measurements, verification, and limitations

Measured 2026-10-07 on macOS 27.0 arm64, Python 3.9.6, `/usr/bin/git` reporting
`git version 2.54.0 (Apple Git-157)`. Raw samples: [performance.json](performance.json).
These are real process/file/commit measurements, not an in-memory gate simulation.

## Straightforward implementation first

Before adding concurrency, a first countdown clock used 678 merges in **6.004 s**;
a first guessing-game clock used 710 merges in **6.314 s**. Then independent-gate
process concurrency was added. The compiler's constant folding/CSE was present
in both implementations. No gates are skipped based on runtime values.

A subsequent isolated benchmark ran three consecutive clocks per program/backend:

| Program | Merge processes allowed concurrently | Merges per clock | Median gate evaluation | Median full clock + commit |
|---|---:|---:|---:|---:|
| Countdown | 1 | 678 | 6.934 s | 6.986 s |
| Countdown | 4 (default) | 678 | 1.720 s | 1.770 s |
| Guess | 1 | 710 | 6.702 s | 6.755 s |
| Guess | 4 (default) | 710 | 1.778 s | 1.828 s |

`python3 -m gitcpu.benchmark --cycles 3` reproduces this method and creates four
fresh project-owned execution repositories. Evaluation time includes temporary
wire-file creation, all Git subprocesses, rail checks and temporary cleanup.
Full-clock time additionally includes clean-tree validation, input/output capture,
snapshot serialization, staging and commit creation. Repo initialization is excluded.
The guess benchmark clocks its waiting IN three times: the full fixed circuit
still runs. The countdown clocks its first three instructions. Every clock of a
given ROM has the same merge count.

Three samples are descriptive, not a statistical performance guarantee. The raw
countdown parallel samples include a 2.683 s evaluation outlier. During concurrent
test/demo execution clocks were typically 2.1–2.4 s. The 46 evaluated clocks in
the complete scripted demo (including eight replay clocks) take around two minutes
on this machine. Other Git binaries, filesystem/security tooling, machines and
background activity can change timings substantially.

No multi-line gate packing is implemented. The adjacent two-line experiment
returned exit code **1**, with a conflict between `1,0` and `0,1`, instead of the
independent-OR result `1,1`. Concurrency preserves separate files/processes.

## Verification actually run

Core suite: `python3 -m unittest tests.test_gitcpu -v` — **12 groups passed in
393.471 s**. [Full log](tests.txt). These tests all use stock Git for gates;
there is no test-only fast Boolean evaluator standing in for Git.

- All eight primitive `(base, left, right)` combinations.
- Complete AND/OR/NOT/XOR/equality/mux and full-adder truth tables.
- **512** four-bit operand/subtract combinations (all 256 additions and all 256
  subtractions), checking result, carry/borrow and dual rails.
- Six eight-bit ripple-adder vectors including `255+1`, `127+1`, `255+255` and
  `128+128`; eight-bit exhaustive testing is not claimed.
- **64** instruction transitions against a separate integer reference model:
  all 16 opcodes, all four zero/nonzero-A and C combinations, all 16 ROM addresses.
- All **32** load/store opcode/address combinations, including invalid addresses.
- Sequential IN stalls/acceptance, store/load feedback, overflow, OUT pulse,
  HALT hold, PC wrap, fault hold, and nonmutation of the old snapshot.
- Assembly labels/range errors and deliberate broken dual rails.
- Adjacent-line merge counterexample.
- Three branches from one input checkpoint; identical input reproduces identical
  complete state, different inputs diverge; every branch replays through Git.
- Reloading the machine from files before every clock; reading it from its archived
  engine in a fresh Python process; real log/diff/common-ancestor assertions.
- A failing pre-commit hook cannot interfere; inherited Git environment/config
  does not affect gates; dirty work is refused and preserved; sequential and
  concurrent evaluators agree on the same composed gate circuit.

The separate [front-panel test](front-panel-tests.txt) passed: fault/halt jokes
only appear under the corresponding conditions. `python3 -m unittest discover -v`
runs both suites (13 test groups). The history test deliberately leaves one dirty
register view behind to demonstrate that refusal preserves it; this is confined
to that test's generated execution repository.

The complete [scripted demo](demo.txt) was run to completion. Its actual saved
states were checked for countdown output `[3,2,1,0]`, wrong-guess output `[1]`,
correct-guess output `[3]`, and a shared input checkpoint. The winning branch
recomputed and matched all eight committed cycles. A separate invocation of
`run --interactive` with input `12` produced `[2]` (“too high”); see the
[interactive transcript](interactive.txt). Replay was also invoked from the
saved guessing-game source capsule in a fresh process with the recorded Git
selected on PATH.

## Honest limits

- 4-bit words, 16 ROM slots, four RAM cells, no stack/OS/interrupts or self-modifying
  code. This finite machine is not claimed to be Turing complete.
- Hundreds of Git process launches per clock; CPU-heavy and intentionally slow.
  The process scheduler/clock/assembler/UI are conventional host code.
- Arithmetic is exhaustively tested at four bits; the entire 34-bit stored-state
  space is not exhausted or formally verified. ISA tests are systematic but not
  exhaustive over all possible complete programs and states.
- Host input must be presented on the IN cycle. There is no hidden keyboard queue;
  pins supplied on a different instruction are recorded but ignored by the circuit.
- No valid “merge two CPU futures” operation. Replay rejects merge commits.
- One writer per run. Snapshot files plus their commit are not a filesystem-wide
  atomic transaction: interrupted writes may leave a dirty tree, which is refused.
- Per-cycle input/output histories duplicate prefixes, so storage grows faster
  than necessary for very long runs. Temporary intermediate wire files are not
  archived; they are reconstructed from the netlist/state/pins during replay.
- The engine source and netlist are preserved, but Git/Python/OS binaries are not.
  Matching Git version is required; a shell with a different Git earlier on PATH
  is rejected. The verifier is for trusted project-generated snapshots, not
  adversarially edited repository metadata or a malicious Git executable.
- Linux/Windows and old Git versions were not validated here. Unix Python 3.9+
  and Git 2.28+ use the required APIs; the measured environment above is the one
  actually verified. No dependencies, services, remote commits or network are used
  during execution.
