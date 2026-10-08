# Architecture and ISA

GitCPU is a Harvard accumulator machine. Its immutable ROM has sixteen 8-bit
instructions, each `oooo aaaa` (opcode, operand). A is four bits. PC is four bits.
RAM is four four-bit words. All internal words are arrays of dual-rail bits,
least-significant bit first. The accumulator and each RAM word are separate
storage elements, not aliases to transient wires.

Storage: `a`, `pc`, `carry`, `halted`, `fault`, `m0`..`m3`, `out`, and event/status
latches `wait`, `take`, `emit`: 34 logical storage bits in total, plus 128
constant ROM bits. Boot zeros all storage. The unbounded cycle counter and I/O
transcript are host bookkeeping; the guest cannot address them. An instruction takes one
clock except IN, which repeats without advancing PC until the ready input is
asserted. Flags are C = carry/no-borrow and a combinational A==0 predicate;
there is no stale Z register. Flags are not inferred by the host.

## Instruction encoding

| Opcode | Assembly | Effect at the next clock |
|---|---|---|
| 0 | `NOP` | PC := PC+1 |
| 1 | `LDI n` | A := n |
| 2 | `ADDI n` | A := (A+n) mod 16; C := carry out |
| 3 | `SUBI n` | A := (A−n) mod 16; C := 1 if no borrow |
| 4 | `LD addr` | A := RAM[addr] |
| 5 | `ST addr` | RAM[addr] := A |
| 6 | `JMP target` | PC := target |
| 7 | `JZ target` | PC := target if old A==0, otherwise PC+1 |
| 8 | `JC target` | PC := target if old C==1, otherwise PC+1 |
| 9 | `IN` | If ready: A := input, take := 1, PC++; otherwise wait := 1 and hold PC |
| A | `OUT` | out := old A; emit := 1; PC++ |
| B | `HALT` | halted := 1; hold PC |
| C–F | reserved | fault := 1; hold PC and all architectural data |

Except jumps, waits, HALT and faults, PC increments modulo 16. C changes only on
ADDI/SUBI. A changes only on LDI/ADDI/SUBI/LD/accepted IN. OUT preserves A.
Input supplied on other instructions is ignored by gates but still recorded.
Unused operand bits of NOP/IN/OUT/HALT are ignored. The assembler emits zero.

Valid RAM addresses are 0..3. The high two operand bits are checked by gates;
raw LD/ST instructions with addresses 4..15 fault rather than aliasing RAM.
The assembler rejects them earlier. Every trap suppresses all writes, I/O,
and PC advancement on the trapping cycle. Halt and fault are sticky.

`wait`, `take`, and `emit` describe the most recently completed clock. They are
recomputed each clock, including clearing after halt/fault. When clocked after
halt/fault, all architectural data holds; event pulses clear. The controller
usually stops supplying clocks at halt/fault. There are no interrupts, stack,
indirect addressing, self-modifying instructions, signed overflow flag or OS.

## Synchronous transition

1. Read all stored dual rails S(t) and external input pins into immutable wire files.
2. Evaluate a static acyclic combinational circuit, writing new temporary files.
3. Check both rails of every logical intermediate and every output.
4. Copy the entire set of output rails to a new snapshot S(t+1).
5. Record supplied input pins, emitted output and cycle metadata, then commit.

No output is fed back during step 2. ST writes a selected cell from old A; LD
reads a mux over old RAM. A self-loop in the guest PC is not a combinational loop.
The feedback edge exists solely between saved snapshots, at the explicit clock.

## Circuit construction

ROM is synthesized as a 16:1 mux tree with constant instruction bits. RAM reads
use a 4:1 mux; four equality/write-enable circuits drive four register muxes.
Opcode decode is a bank of equality circuits. Add/subtract share a ripple adder:
for subtraction, XOR each operand bit with SUB and set initial carry to SUB.
JZ reduces the accumulator through OR and swaps the resulting rails. PC has its
own incrementer and jump/hold muxes.

The compiler performs wire-identity constant folding and common-subexpression
elimination. These decisions use constant bits or *wire names*, never runtime
values. ROM contents therefore affect the gate count, as for synthesized ROM
hardware. The netlist is compiled once, committed, then executed in full on
every clock, including stalls/halt. There is no recompilation or gate skipping
based on the PC, opcode, input data, or whether an output will be used.

## Assembler

Case-insensitive mnemonics; case-sensitive labels; `;` line comments; decimal,
`0x` hexadecimal or `0b` binary operands. Labels can prefix an instruction or
occupy their own line. Two passes resolve forward/backward references. Duplicate
labels, missing operands, unknown names and values outside their width fail.
Programs over 16 instructions fail; unused ROM slots contain HALT. No macros,
linker, data directives or automatic instruction expansion.
