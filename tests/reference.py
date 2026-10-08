"""Independent integer ISA oracle. NEVER imported by the runtime."""


def step(rom, before, value=None):
    s = dict(before)
    s.update(wait=0, take=0, emit=0)
    if s['halted'] or s['fault']:
        return s
    instruction = rom[s['pc']]
    op, arg = instruction // 16, instruction % 16
    if op >= 12 or (op in (4, 5) and arg >= 4):
        s['fault'] = 1
        return s
    next_pc = (s['pc'] + 1) % 16
    if op == 1:
        s['a'] = arg
    elif op == 2:
        n = s['a'] + arg
        s['a'], s['carry'] = n % 16, int(n >= 16)
    elif op == 3:
        n = s['a'] - arg
        s['a'], s['carry'] = n % 16, int(n >= 0)
    elif op == 4:
        s['a'] = s[f'm{arg}']
    elif op == 5:
        s[f'm{arg}'] = s['a']
    elif op == 6:
        next_pc = arg
    elif op == 7 and s['a'] == 0:
        next_pc = arg
    elif op == 8 and s['carry']:
        next_pc = arg
    elif op == 9:
        if value is None:
            s['wait'] = 1
            next_pc = s['pc']
        else:
            s['a'], s['take'] = value, 1
    elif op == 10:
        s['out'], s['emit'] = s['a'], 1
    elif op == 11:
        s['halted'] = 1
        next_pc = s['pc']
    s['pc'] = next_pc
    return s
