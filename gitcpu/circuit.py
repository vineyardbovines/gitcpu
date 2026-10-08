"""Compile a static dual-rail netlist. This module never runs guest instructions."""
from functools import reduce


class Circuit:
    def __init__(self):
        self.gates = []
        self.inputs = {}
        self.outputs = {}
        self.pairs = []
        self.cache = {}
        self.stage = 'logic'
        self.zero = ('0', '1')
        self.one = ('1', '0')

    def bit(self, value):
        return self.one if value else self.zero

    def word(self, value, width=4):
        return [self.bit((value >> i) & 1) for i in range(width)]

    def input(self, name, width=1):
        wires = [(f'{name}.{i}+', f'{name}.{i}-') for i in range(width)]
        self.inputs[name] = wires
        self.pairs.extend(wires)
        return wires

    def raw(self, base, a, b):
        # Compile-time identities/CSE only: a/b are wire NAMES, never guest bits.
        if a == b:
            return a
        identity, absorbing = ('1', '0') if base else ('0', '1')
        if absorbing in (a, b):
            return absorbing
        if a == identity:
            return b
        if b == identity:
            return a
        a, b = sorted((a, b))
        key = (base, a, b)
        if key not in self.cache:
            out = f'g{len(self.gates)}'
            self.gates.append([out, str(base), a, b, self.stage])
            self.cache[key] = out
        return self.cache[key]

    @staticmethod
    def NOT(a):
        return a[1], a[0]

    def AND(self, a, b):
        pair = (self.raw(1, a[0], b[0]), self.raw(0, a[1], b[1]))
        self.pairs.append(pair)
        return pair

    def OR(self, a, b):
        pair = (self.raw(0, a[0], b[0]), self.raw(1, a[1], b[1]))
        self.pairs.append(pair)
        return pair

    def XOR(self, a, b):
        return self.OR(self.AND(a, self.NOT(b)), self.AND(self.NOT(a), b))

    def mux(self, select, yes, no):
        return self.OR(self.AND(select, yes), self.AND(self.NOT(select), no))

    def muxword(self, select, yes, no):
        return [self.mux(select, a, b) for a, b in zip(yes, no)]

    def all(self, bits):
        return reduce(self.AND, bits, self.one)

    def any(self, bits):
        return reduce(self.OR, bits, self.zero)

    def equal(self, a, b):
        return self.all([self.NOT(self.XOR(x, y)) for x, y in zip(a, b)])

    def add(self, a, b, carry=None):
        carry = self.zero if carry is None else carry
        result = []
        for x, y in zip(a, b):
            xy = self.XOR(x, y)
            result.append(self.XOR(xy, carry))
            carry = self.OR(self.AND(x, y), self.AND(xy, carry))
        return result, carry

    def select(self, address, words):
        # A full binary mux tree. No host indexing with a guest address.
        rows = list(words)
        for bit in address:
            rows = [self.muxword(bit, rows[i + 1], rows[i])
                    for i in range(0, len(rows), 2)]
        return rows[0]

    def export(self):
        return dict(format=1, inputs=self.inputs, outputs=self.outputs,
                    gates=self.gates, pairs=self.pairs)


def cpu(rom):
    c = Circuit()
    a = c.input('a', 4)
    pc = c.input('pc', 4)
    carry = c.input('carry')[0]
    halted = c.input('halted')[0]
    fault = c.input('fault')[0]
    out = c.input('out', 4)
    ram = [c.input(f'm{i}', 4) for i in range(4)]
    data = c.input('input', 4)
    ready = c.input('ready')[0]
    c.stage = 'fetch'
    instruction = c.select(pc, [c.word(byte, 8) for byte in rom])
    arg, op = instruction[:4], instruction[4:]
    c.stage = 'decode'
    dec = [c.equal(op, c.word(i)) for i in range(12)]
    active = c.NOT(c.OR(halted, fault))
    valid = c.any(dec)
    memory = c.OR(dec[4], dec[5])
    bad_address = c.AND(memory, c.any(arg[2:]))
    trap = c.AND(active, c.OR(c.NOT(valid), bad_address))
    execute = c.AND(active, c.NOT(trap))
    enable = [c.AND(execute, d) for d in dec]
    wait = c.AND(enable[9], c.NOT(ready))
    take = c.AND(enable[9], ready)
    c.stage = 'alu'
    subtract = dec[3]
    operand = [c.XOR(b, subtract) for b in arg]
    total, cout = c.add(a, operand, subtract)
    zero = c.NOT(c.any(a))
    arithmetic = c.OR(enable[2], enable[3])
    c.stage = 'memory'
    load = c.select(arg[:2], ram)
    for i in range(4):
        write = c.AND(enable[5], c.equal(arg[:2], c.word(i, 2)))
        c.outputs[f'm{i}'] = c.muxword(write, a, ram[i])
    c.stage = 'latch'
    next_a = a
    for select, value in [(enable[1], arg), (arithmetic, total),
                          (enable[4], load), (take, data)]:
        next_a = c.muxword(select, value, next_a)
    c.outputs['a'] = next_a
    c.outputs['carry'] = [c.mux(arithmetic, cout, carry)]
    c.outputs['out'] = c.muxword(enable[10], a, out)
    c.outputs['halted'] = [c.OR(halted, enable[11])]
    c.outputs['fault'] = [c.OR(fault, trap)]
    c.outputs['wait'] = [wait]
    c.outputs['take'] = [take]
    c.outputs['emit'] = [enable[10]]
    c.stage = 'pc'
    incremented, _ = c.add(pc, c.word(1))
    jump = c.any([enable[6], c.AND(enable[7], zero),
                  c.AND(enable[8], carry)])
    next_pc = c.muxword(jump, arg, incremented)
    advance = c.all([execute, c.NOT(wait), c.NOT(enable[11])])
    c.outputs['pc'] = c.muxword(advance, next_pc, pc)
    return c.export()
