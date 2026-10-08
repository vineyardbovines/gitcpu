"""Two-pass assembler; host arithmetic here happens before execution."""
import re

OPS = {'NOP': 0, 'LDI': 1, 'ADDI': 2, 'SUBI': 3, 'LD': 4, 'ST': 5,
       'JMP': 6, 'JZ': 7, 'JC': 8, 'IN': 9, 'OUT': 10, 'HALT': 11}
NO_ARG = {'NOP', 'IN', 'OUT', 'HALT'}


def assemble(source):
    labels, instructions = {}, []
    for line_number, line in enumerate(source.splitlines(), 1):
        line = line.split(';', 1)[0].strip()
        if not line:
            continue
        if ':' in line:
            label, line = line.split(':', 1)
            label, line = label.strip(), line.strip()
            if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', label) or label in labels:
                raise ValueError(f'line {line_number}: invalid/duplicate label {label}')
            labels[label] = len(instructions)
        if line:
            instructions.append((line_number, line.split()))
    if len(instructions) > 16:
        raise ValueError('ROM has only 16 instruction slots')
    result = []
    for line_number, tokens in instructions:
        op = tokens[0].upper()
        if op not in OPS or len(tokens) != (1 if op in NO_ARG else 2):
            raise ValueError(f'line {line_number}: invalid instruction')
        value = 0
        if op not in NO_ARG:
            arg = tokens[1]
            try:
                value = labels[arg] if arg in labels else int(arg, 0)
            except ValueError as e:
                raise ValueError(f'line {line_number}: unknown operand {arg}') from e
        limit = 4 if op in {'LD', 'ST'} else 16
        if not 0 <= value < limit:
            raise ValueError(f'line {line_number}: operand outside 0..{limit - 1}')
        result.append((OPS[op] << 4) | value)
    return result + [0xB0] * (16 - len(result))
