# A made-up program for the tests of `mstarfw code`, assembled by aeonasm.py. It does nothing useful.
# Written for this project; no part of it comes from a firmware.

        .org  0x40
main:                               # nothing refers to it: found because it lies beside other code
        addi  r1, -8
        jal   greet
        jal   choose
        jal   leaf
        addi  r1, 8
        jr    r9

greet:
        addi  r1, -8
        la    r3, hello
        jal   print
        la    r3, goodbye
        jal   print
        la    r3, t_one
        jal   print
        la    r3, t_two
        jal   print
        la    r3, t_three
        jal   print
        la    r3, t_four
        jal   print
        la    r3, t_five
        jal   print
        la    r3, t_six
        jal   print
        la    r4, 0x450010          # a place in working memory
        jal   print
        addi  r1, 8
        jr    r9

print:                              # no stack frame: known because it is called
        mov   r4, r3
        jr    r9

choose:                             # a switch: its cases are no functions
        addi  r1, -8
        la    r5, cases
        add   r7, r5
        lwz   r7, r7
        jr    r7
case_a: movi  r3, 1
        addi  r1, 8
        jr    r9
case_b: movi  r3, 2
        addi  r1, 8
        jr    r9

leaf:
        la    r5, menu              # uses a list of texts
        jr    r9

listed:                             # only its address in the data refers to it
        movi  r3, 3
        jr    r9

alone:                              # nothing refers to it
        addi  r1, -8
        addi  r1, 8
        jr    r9

        .org  0x400
cases:  .word case_a, case_b
        .org  0x440
menu:   .word m_first, m_second
        .org  0x480
table:  .word listed
        .org  0x503
hello:  .asciz "HELLO FROM NOWHERE"
goodbye: .asciz "Goodbye"
t_one:  .asciz "number one"
t_two:  .asciz "the second"
t_three: .asciz "third of all"
t_four: .asciz "fourth and longest"
t_five: .asciz "fifth text"
t_six:  .asciz "sixth"
m_first: .asciz "Menu entry A"
m_second: .asciz "Menu entry B"
orphan: .asciz "nobody uses this"
        .org  0x1000
