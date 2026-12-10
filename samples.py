"""Sample programs for the trisc machine.

Predefined names available in every program (see machine.Machine.constants):
  SCREEN SCREEN_W SCREEN_H SCREEN_SIZE SCREEN_CX SCREEN_CY   KEY CONSOLE DISK_ADDR DISK_DATA CYCLES
  RAM_WORDS   BLACK WHITE GRAY RED GREEN BLUE YELLOW CYAN MAGENTA   RANDOM TIME
"""

SAMPLES = {}

SAMPLES["Hello (console)"] = """
; Print a string by writing characters to the CONSOLE port.
        li   a0, msg
        call puts
        halt

puts:   li   t1, CONSOLE        ; a0 = address of a 0-terminated string
pl:     ld   t0, 0(a0)
        beqz t0, pdone
        st   t0, 0(t1)          ; storing to CONSOLE prints one character
        addi a0, a0, 1
        j    pl
pdone:  ret

msg:    .string "Hello from a ternary machine!\\n"
"""

SAMPLES["Color pattern (x*y)"] = """
; Fill the screen. The low 15 trits of each word are the colour (5 per channel),
; so the product x*y wraps around the red channel and spills into green.
        li   a0, SCREEN         ; pointer into video memory
        li   s0, 0              ; y
yl:     li   s1, 0              ; x
xl:     mul  t0, s0, s1
        st   t0, 0(a0)
        addi a0, a0, 1
        addi s1, s1, 1
        li   t1, SCREEN_W
        blt  s1, t1, xl
        addi s0, s0, 1
        li   t1, SCREEN_H
        blt  s0, t1, yl
        halt
"""

SAMPLES["Gradient (243 levels)"] = """
; Red follows x and green follows y, each through all 243 levels (-121..+121);
; blue is the opposite of red. colour = r + G_STEP*g + B_STEP*b.
; There is no divide, so r = 242*x/(SCREEN_W-1) - 121 is built up exactly with an
; accumulator: add 242 per pixel, and carry 1 into r whenever it passes SCREEN_W-1.
        li   a0, SCREEN         ; pixel pointer
        li   s6, SCREEN_W
        addi s6, s6, -1         ; W-1
        li   s7, SCREEN_H
        addi s7, s7, -1         ; H-1
        li   s8, G_STEP
        li   s9, B_STEP
        li   s2, -121           ; g
        li   s3, 0              ; g accumulator
        li   s0, 0              ; y
row:    li   s1, 0              ; x
        li   s4, -121           ; r
        li   s5, 0              ; r accumulator
        mul  t1, s2, s8         ; G_STEP*g, the same for the whole row
col:    neg  t0, s4             ; b = -r
        mul  t0, t0, s9
        add  t0, t0, t1
        add  t0, t0, s4         ; colour = r + G_STEP*g + B_STEP*b
        st   t0, 0(a0)
        addi a0, a0, 1
        addi s5, s5, 242
rstep:  blt  s5, s6, rdone      ; carry the accumulator into r
        sub  s5, s5, s6
        addi s4, s4, 1
        j    rstep
rdone:  addi s1, s1, 1
        li   t2, SCREEN_W
        blt  s1, t2, col
        addi s3, s3, 242
gstep:  blt  s3, s7, gdone      ; the same for g, once per row
        sub  s3, s3, s7
        addi s2, s2, 1
        j    gstep
gdone:  addi s0, s0, 1
        li   t2, SCREEN_H
        blt  s0, t2, row
        halt
"""

SAMPLES["Ternary carpet"] = """
; A Sierpinski carpet. In BALANCED ternary a pixel (x,y), measured from the
; centre, is a hole if at some trit position both x and y have trit 0.
; The balanced digit of x is  x - 3*round(x/3):  shri rounds to nearest.
        li   a0, SCREEN
        li   s0, -40            ; y, from the centre
rows:   li   s1, -40            ; x, from the centre
cols:   mv   t0, s1
        mv   t1, s0
        li   t2, 4              ; 4 trit positions cover -40..+40
lvl:    shri a3, t0, 1          ; round(x/3)
        shli a4, a3, 1          ; times 3
        sub  a4, t0, a4         ; digit of x  (-1, 0, +1)
        shri a5, t1, 1
        shli t3, a5, 1
        sub  t3, t1, t3         ; digit of y
        bnez a4, nxt
        bnez t3, nxt
        li   t4, BLACK          ; both digits zero -> hole
        j    plot
nxt:    mv   t0, a3
        mv   t1, a5
        addi t2, t2, -1
        bnez t2, lvl
        li   t4, CYAN           ; no hole at any level -> solid
plot:   addi t5, s0, SCREEN_CY  ; screen row    = y + centre row
        li   t6, SCREEN_W
        mul  t5, t5, t6
        add  t5, t5, s1
        addi t5, t5, SCREEN_CX  ; screen column = x + centre column
        add  t5, t5, a0
        st   t4, 0(t5)
        addi s1, s1, 1
        li   t6, 41
        blt  s1, t6, cols
        addi s0, s0, 1
        blt  s0, t6, rows
        halt
"""

SAMPLES["Bouncing square"] = """
; An animation. To avoid flicker the new square is drawn FIRST, then only the
; one-pixel edges left behind are erased. Change the CPU clock to see the
; frame rate follow the speed of the machine.
        li   s0, 10             ; x
        li   s1, 20             ; y
        li   s2, 1              ; dx
        li   s3, 1              ; dy
frame:  mv   s4, s0             ; remember the old position
        mv   s5, s1
        bgtz s0, xa             ; bounce off the walls by flipping dx / dy
        li   s2, 1
xa:     li   t0, SCREEN_W       ; right wall = SCREEN_W - 8
        addi t0, t0, -8
        blt  s0, t0, xb
        li   s2, -1
xb:     bgtz s1, ya
        li   s3, 1
ya:     li   t0, SCREEN_H       ; bottom wall = SCREEN_H - 8
        addi t0, t0, -8
        blt  s1, t0, go
        li   s3, -1
go:     add  s0, s0, s2         ; move
        add  s1, s1, s3
        mv   a0, s0             ; draw the new 8x8 square
        mv   a1, s1
        li   a2, YELLOW
        li   a3, 8
        li   a4, 8
        call rect
        mv   a0, s4             ; erase the column left behind (1 wide, 8 tall)
        bgtz s2, ec             ; moving right: it is the old left column
        addi a0, a0, 7          ; moving left : it is the old right column
ec:     mv   a1, s5
        li   a2, BLACK
        li   a3, 1
        li   a4, 8
        call rect
        mv   a1, s5             ; erase the row left behind (8 wide, 1 tall)
        bgtz s3, er             ; moving down: it is the old top row
        addi a1, a1, 7          ; moving up  : it is the old bottom row
er:     mv   a0, s4
        li   a2, BLACK
        li   a3, 8
        li   a4, 1
        call rect
        j    frame

rect:   li   t0, SCREEN_W       ; fill a rectangle: a0=x a1=y a2=colour a3=w a4=h
        mul  t1, a1, t0
        add  t1, t1, a0
        li   t2, SCREEN
        add  t1, t1, t2         ; address of the top-left pixel
        sub  t5, t0, a3         ; jump from the end of a row to the next row's start
        mv   t3, a4             ; rows left
rr:     mv   t4, a3             ; pixels left in this row
rc:     st   a2, 0(t1)
        addi t1, t1, 1
        addi t4, t4, -1
        bgtz t4, rc
        add  t1, t1, t5
        addi t3, t3, -1
        bgtz t3, rr
        ret
"""

SAMPLES["Disk run counter"] = """
; Storage demo: the count lives on the virtual disk, so it survives
; Reset and even closing the app. Run this program several times.
        li   a0, DISK_ADDR
        li   a1, DISK_DATA
        st   zero, 0(a0)        ; disk pointer = 0
        ld   t0, 0(a1)          ; read disk[0]   (pointer advances to 1)
        addi t0, t0, 1
        st   zero, 0(a0)        ; rewind
        st   t0, 0(a1)          ; write disk[0] = count
        li   a0, msg
        call puts
        print t0                ; prints the number + newline
        halt

puts:   li   t1, CONSOLE
pl:     ld   t2, 0(a0)
        beqz t2, pdone
        st   t2, 0(t1)
        addi a0, a0, 1
        j    pl
pdone:  ret

msg:    .string "This program has run this many times: "
"""

SAMPLES["Echo keyboard"] = """
; Click the screen, then type. KEY returns 0 when no key is waiting.
; Arrow keys arrive as 1=left 2=right 3=up 4=down, Enter as 10.
        li   a0, KEY
        li   a1, CONSOLE
loop:   ld   t0, 0(a0)
        beqz t0, loop
        st   t0, 0(a1)
        j    loop
"""

SAMPLES["Factorial (recursive)"] = """
; Function calls, a stack, and print.
        li   a0, 8
        call fact
        print a0                ; 8! = 40320
        halt
fact:   bgtz a0, rec            ; sp was set by the machine to the top of RAM
        li   a0, 1
        ret
rec:    addi sp, sp, -2
        st   ra, 0(sp)
        st   a0, 1(sp)
        addi a0, a0, -1
        call fact
        ld   t0, 1(sp)
        ld   ra, 0(sp)
        addi sp, sp, 2
        mul  a0, a0, t0
        ret
"""

DEFAULT_SAMPLE = "Color pattern (x*y)"
