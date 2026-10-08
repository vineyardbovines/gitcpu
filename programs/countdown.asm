; A tiny loop: output 3, 2, 1, 0. RAM[0] is the loop counter.
    LDI 3
loop:
    ST 0
    OUT
    SUBI 1
    JZ done
    ST 0
    LD 0
    JMP loop
done:
    ADDI 0
    OUT
    HALT
