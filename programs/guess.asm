; Guess the secret nibble 7. OUT: 1 = too low, 2 = too high, 3 = hit.
; IN blocks until ready. ST preserves your guess in RAM[0].
    IN
    ST 0
    SUBI 7
    JZ win
    JC high
    LDI 1
    OUT
    HALT
high:
    LDI 2
    OUT
    HALT
win:
    LDI 3
    OUT
    HALT
