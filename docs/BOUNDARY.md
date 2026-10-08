# The execution boundary

The claim is narrow: **Git's built-in textual three-way merge computes every
nonconstant Boolean gate of the guest's next-state circuit.** Git does not parse
the ISA, own the clock, run the UI or construct its own commit messages.

## Why the primitive works

With base 0, changing either side to 1 contributes the same single-line change.
If neither changes, the result stays 0. If both change, their changes agree.
That is OR. With base 1, changing either side to 0 gives the same reasoning for
AND. All eight combinations are clean merges with exactly one output bit and
one newline. A conflict or any other output aborts the clock.

For a dual-rail pair `(x, not-x)`:

```text
NOT (x+, x-)         = (x-, x+)                 wire swap, zero merges
AND (x, y)          = (merge(base=1,x+,y+), merge(base=0,x-,y-))
OR  (x, y)          = (merge(base=0,x+,y+), merge(base=1,x-,y-))
XOR x y             = (x AND NOT y) OR (NOT x AND y)
MUX s yes no        = (s AND yes) OR (NOT s AND no)
```

Constants/identical wires can eliminate gates during compilation. At runtime
both nonconstant output rails are independently computed by Git; Python never
repairs a bad complement. Every pair must be `01` or `10`, including intermediates.

## Allowed host work implemented here

- Parse assembly; resolve labels and encode ROM constants before execution.
- Generate the finite circuit, fold compile-time constants, deduplicate identical
  gates and schedule independent gates from wire dependencies.
- Generate boot/input constants and copy committed rails to files.
- Invoke Git once per scalar AND/OR gate; connect its output file to other gates.
- Advance an external clock counter and atomically *at the logical level* latch
  the whole next state after all gates finish.
- Observe registers, output strobes, waiting, halt/fault, and print a display.
  The fault display disassembles the faulting ROM byte solely to name the error.
- Encode human input as pins, record all supplied pins and append emitted output
  to the transcript when the circuit's emit strobe is asserted.
- Create commits and branches; read snapshots; compare replayed outputs.

Decoding rails to integers occurs only in the observer, transcript recorder,
validation/test oracles, and commit labels. Such integers never choose the
arithmetic operation, instruction, RAM cell, branch, or next register value.
The test-only reference interpreter is not imported by any runtime module.

## Git isolation

Every execution repo is a fresh directory below `runs/`. Existing paths are
refused. Resumption requires a standalone `.git` directory and the GitCPU marker.
Before clocking or branching, dirty tracked/untracked state is refused rather
than overwritten. The source repository is never reset, checked out, or rewritten.

Merge gates run in fresh temporary directories outside execution repositories,
with repository discovery stopped by `GIT_CEILING_DIRECTORIES`. Inherited `GIT_*`
variables are removed, system/global configuration is disabled, and each gate
calls the **built-in `merge-file`**, not `git merge` or a driver. No attributes,
custom merge driver, hook, rerere, ours/theirs resolution or external merge tool
participates. Output bytes and exit status must match the single-bit contract.

History operations use empty init templates, disabled hooks/fsmonitor/signing,
and explicit local author identity. Attributes disable filters, text conversion
and ident expansion. There are no network commands or remote uploads. Gate and
history code use the same Git executable found on PATH. Its version is saved
and must match for resume/replay. A trusted Git executable and ordinary local
filesystem are assumptions; this is not a sandbox for malicious snapshots.

## Scheduling, batching, and failure recovery

The straightforward backend runs every primitive in topological order.
`GITCPU_JOBS=4` (default) runs ready gates in level groups using four workers.
Each worker still launches a separate merge on separate files; the gate wiring
and output are identical. This is process concurrency, not textual batching.

We do **not** pack independent gates into adjacent lines. For example base
`0\\n0\\n`, left `1\\n0\\n`, right `0\\n1\\n` need not produce `1\\n1\\n` cleanly:
Git can treat them as overlapping edits. A real regression test records this
counterexample. No separated-line scheme is used or claimed to be proven safe.

A gate failure occurs before any stored snapshot changes. Snapshot file writes
and Git commit are not one filesystem transaction: interruption during that
phase may leave a dirty repository. Resume refuses it, preserving evidence.
Inspect/copy any partial files before using ordinary Git to restore them from
HEAD. A crash after commit is safe: reopening reads the committed cycle. Only
one controller may write a run at once. No automatic reset or recovery discards
uncommitted work.

## Replay and divergent histories

Each commit contains canonical state, all input pins up to that cycle, all output,
source assembly, ROM, immutable netlist, manifest and archived engine source.
Replay starts at the root snapshot, applies each recorded pin vector through
real Git merges and compares the complete resulting state to each commit.
Wall-clock time, process scheduling and commit timestamps are not guest state.

Restoring creates a new branch from the selected committed snapshot and reloads
its circuit. It does not reuse a circuit from the abandoned future. Input pins
on future cycles can differ. The original future remains reachable on its branch.
A merged history is explicitly rejected by replay: an ordinary merge of state
files is not generally a valid CPU transition.
