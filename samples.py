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

# ---------------------------------------------------------------------------
# Item 1.7: more sample programs. Paste this block into samples.py, anywhere
# above the line  DEFAULT_SAMPLE = ...  (each entry appears in the drop-down).
# ---------------------------------------------------------------------------

SAMPLES["Sieve of primes"] = """
; Sieve of Eratosthenes. Prints every prime below LIMIT, then how many there are.
; flags[i] = 1 marks i as composite. Only i*i, i*i+i, ... need marking.
        .equ LIMIT, 200
        li   s0, 2              ; i
        li   s3, 0              ; how many primes so far
outer:  li   t0, LIMIT
        bge  s0, t0, done
        li   t1, flags
        add  t1, t1, s0
        ld   t2, 0(t1)
        bnez t2, next           ; already marked: composite
        print s0
        addi s3, s3, 1
        mul  t3, s0, s0         ; j = i*i
inner:  li   t0, LIMIT
        bge  t3, t0, next
        li   t1, flags
        add  t1, t1, t3
        li   t4, 1
        st   t4, 0(t1)          ; flags[j] = 1
        add  t3, t3, s0
        j    inner
next:   addi s0, s0, 1
        j    outer
done:   print s3                ; 46 primes below 200
        halt
flags:  .space LIMIT
"""

SAMPLES["Ternary clock"] = """
; A counter shown in balanced ternary: 9 squares, most significant on the left.
; A trit of -1 is red, 0 is gray, +1 is green. The counter goes up every TICK
; cycles (read from the CYCLES port), so the speed follows the CPU clock.
; The decimal value is printed to the console at each tick.
        .equ TICK, 50000
        li   s6, CYCLES
        li   s0, 0              ; the counter
        ld   s1, 0(s6)          ; cycle count at the last tick
frame:  mv   s2, s0             ; the number being split into trits
        li   s3, SCREEN_CX
        addi s3, s3, 35         ; x of the rightmost (lowest) trit
        li   s4, 9              ; squares left to draw
cell:   shri t0, s2, 1          ; the lowest trit of s2 is s2 - 3*round(s2/3)
        shli t1, t0, 1
        sub  t2, s2, t1
        mv   s2, t0
        li   a2, GRAY
        bgez t2, notneg
        li   a2, RED
notneg: blez t2, notpos
        li   a2, GREEN
notpos: mv   a0, s3
        li   a1, SCREEN_CY
        addi a1, a1, -4
        li   a3, 8
        li   a4, 8
        call rect
        addi s3, s3, -10
        addi s4, s4, -1
        bgtz s4, cell
        print s0
tw:     ld   t0, 0(s6)          ; wait until TICK cycles have passed
        sub  t0, t0, s1
        li   t1, TICK
        blt  t0, t1, tw
        ld   s1, 0(s6)
        addi s0, s0, 1
        j    frame

rect:   li   t0, SCREEN_W       ; fill a rectangle: a0=x a1=y a2=colour a3=w a4=h
        mul  t1, a1, t0
        add  t1, t1, a0
        li   t2, SCREEN
        add  t1, t1, t2
        sub  t5, t0, a3
        mv   t3, a4
rr:     mv   t4, a3
rc:     st   a2, 0(t1)
        addi t1, t1, 1
        addi t4, t4, -1
        bgtz t4, rc
        add  t1, t1, t5
        addi t3, t3, -1
        bgtz t3, rr
        ret
"""

SAMPLES["Mandelbrot (fixed point)"] = """
; The Mandelbrot set with integer arithmetic. A number v stands for v/729, so
; the scale is 3^6 and shri by 6 (a rounding divide) rescales a product.
; Pixel step 15 = 0.0206; the view is centred on -0.55. Points that never
; escape in MAXIT rounds are black; the others are coloured by how fast they
; escape. At the default 100 kHz clock this takes minutes: drag the clock slider.
        .equ MAXIT, 24
        .equ PIXSTEP, 15
        .equ ESC2, 2916         ; 4 * 729: escape when |z|^2 > 4
        li   s7, SCREEN         ; pixel pointer
        li   s0, 0              ; y
yloop:  li   t0, SCREEN_CY
        sub  t0, s0, t0
        li   t1, PIXSTEP
        mul  s3, t0, t1         ; ci = (y - CY) * step
        li   s1, 0              ; x
xloop:  li   t0, SCREEN_CX
        sub  t0, s1, t0
        li   t1, PIXSTEP
        mul  s2, t0, t1
        addi s2, s2, -400       ; cr = (x - CX) * step - 0.55
        li   s4, 0              ; zr
        li   s5, 0              ; zi
        li   s6, 0              ; iterations
iter:   mul  t0, s4, s4
        shri t0, t0, 6          ; zr*zr
        mul  t1, s5, s5
        shri t1, t1, 6          ; zi*zi
        add  t2, t0, t1
        li   t3, ESC2
        bgt  t2, t3, escaped
        mul  t2, s4, s5
        shri t2, t2, 6
        add  t2, t2, t2         ; 2*zr*zi
        add  s5, t2, s3         ; zi = 2*zr*zi + ci
        sub  s4, t0, t1
        add  s4, s4, s2         ; zr = zr*zr - zi*zi + cr
        addi s6, s6, 1
        li   t0, MAXIT
        blt  s6, t0, iter
        li   t4, BLACK          ; never escaped: inside the set
        j    plot
escaped: li  t0, 10
        mul  t0, t0, s6
        addi t0, t0, -111       ; red   = 10*n - 111
        li   t1, -5
        mul  t1, t1, s6
        addi t1, t1, 121        ; blue  = 121 - 5*n
        li   t2, B_STEP
        mul  t1, t1, t2
        add  t4, t0, t1         ; colour = red + B_STEP * blue
plot:   st   t4, 0(s7)
        addi s7, s7, 1
        addi s1, s1, 1
        li   t0, SCREEN_W
        blt  s1, t0, xloop
        addi s0, s0, 1
        li   t0, SCREEN_H
        blt  s0, t0, yloop
        halt
"""

SAMPLES["Game of Life"] = """
; Conway's Game of Life on a 32x32 torus (the edges wrap round). Each cell is a
; 2x2 square on a 3-pixel pitch, so the board is 96x96 pixels and fits every
; resolution. Starts from a random pattern (about a third of the cells alive),
; seeded when you press a key, so every run turns out differently.
; cells = the current generation, nxtc = the next one. Each round first shows
; what changed (and copies nxtc to cells), then computes the next generation.
; The random start is stored in nxtc, so the first round draws it.
        .equ GW, 32
        .equ GH, 32
        .equ DELAY, 5000
        .equ CELLS, 1024        ; GW * GH
        li   s6, SCREEN_CX
        addi s6, s6, -48        ; left edge of the board
        li   s7, SCREEN_CY
        addi s7, s7, -48        ; top edge of the board
        li   t0, KEY            ; Reset reseeds RANDOM with a fixed value, so wait
wk:     ld   t1, 0(t0)          ; for a key: the cycle count at that moment
        bnez t1, go             ; (it depends on your timing) becomes the seed
        wait
        j    wk
go:     li   t0, CYCLES
        ld   t1, 0(t0)
        li   t0, RANDOM
        st   t1, 0(t0)          ; writing to RANDOM seeds it
        li   s0, 0              ; cell number
fill:   li   t0, RANDOM
        ld   t2, 0(t0)          ; a random word over the whole range
        shri t2, t2, 17         ; its top trit: -1, 0 or +1
        blez t2, fnext          ; alive on +1: about a third of the cells
        li   t1, nxtc
        add  t1, t1, s0
        li   t3, 1
        st   t3, 0(t1)
fnext:  addi s0, s0, 1
        li   t1, CELLS
        blt  s0, t1, fill

frame:  li   s0, 0              ; ---- show changes: y
cy:     li   s1, 0              ; x
cx:     li   t0, GW
        mul  t0, t0, s0
        add  t0, t0, s1         ; cell number
        li   t1, cells
        add  t1, t1, t0
        li   t2, nxtc
        add  t2, t2, t0
        ld   t3, 0(t1)
        ld   t4, 0(t2)
        beq  t3, t4, same
        st   t4, 0(t1)          ; cells = nxtc
        li   a2, BLACK
        beqz t4, dcol
        li   a2, WHITE
dcol:   shli a0, s1, 1          ; x * 3
        add  a0, a0, s6
        shli a1, s0, 1          ; y * 3
        add  a1, a1, s7
        li   a3, 2
        li   a4, 2
        call rect
same:   addi s1, s1, 1
        li   t0, GW
        blt  s1, t0, cx
        addi s0, s0, 1
        li   t0, GH
        blt  s0, t0, cy

        li   s0, 0              ; ---- next generation: y
gy:     li   s1, 0              ; x
gx:     li   s2, 0              ; live neighbours
        li   s3, -1             ; dy
ndy:    li   s4, -1             ; dx
ndx:    bnez s3, count
        beqz s4, skipn          ; (0, 0) is the cell itself
count:  add  a0, s1, s4
        add  a1, s0, s3
        call get
        add  s2, s2, a0
skipn:  addi s4, s4, 1
        li   t0, 2
        blt  s4, t0, ndx
        addi s3, s3, 1
        blt  s3, t0, ndy
        li   t0, GW             ; the rule: 3 neighbours = alive; 2 = unchanged
        mul  t0, t0, s0
        add  t0, t0, s1
        li   t1, cells
        add  t1, t1, t0
        ld   t2, 0(t1)          ; alive now?
        li   t3, 0              ; alive next?
        li   t4, 3
        beq  s2, t4, born
        li   t4, 2
        bne  s2, t4, setn
        beqz t2, setn
born:   li   t3, 1
setn:   li   t1, nxtc
        add  t1, t1, t0
        st   t3, 0(t1)
        addi s1, s1, 1
        li   t0, GW
        blt  s1, t0, gx
        addi s0, s0, 1
        li   t0, GH
        blt  s0, t0, gy

        li   t0, CYCLES         ; pause a little between generations
        ld   s5, 0(t0)
dly:    ld   t1, 0(t0)
        sub  t1, t1, s5
        li   t2, DELAY
        blt  t1, t2, dly
        j    frame

get:    bgez a0, g1             ; a0 = x, a1 = y, either may be one outside:
        addi a0, a0, GW         ; wrap round -> a0 = cells[y][x]
g1:     li   t0, GW
        blt  a0, t0, g2
        sub  a0, a0, t0
g2:     bgez a1, g3
        addi a1, a1, GH
g3:     li   t0, GH
        blt  a1, t0, g4
        sub  a1, a1, t0
g4:     li   t0, GW
        mul  t0, t0, a1
        add  t0, t0, a0
        li   t1, cells
        add  t0, t0, t1
        ld   a0, 0(t0)
        ret

rect:   li   t0, SCREEN_W       ; fill a rectangle: a0=x a1=y a2=colour a3=w a4=h
        mul  t1, a1, t0
        add  t1, t1, a0
        li   t2, SCREEN
        add  t1, t1, t2
        sub  t5, t0, a3
        mv   t3, a4
rr:     mv   t4, a3
rc:     st   a2, 0(t1)
        addi t1, t1, 1
        addi t4, t4, -1
        bgtz t4, rc
        add  t1, t1, t5
        addi t3, t3, -1
        bgtz t3, rr
        ret

cells:  .space 1024
nxtc:   .space 1024
"""

SAMPLES["Snake (arrow keys)"] = """
; Snake on a 27x27 board (27 = 3^3, so a random cell comes from 3 trits).
; Click the screen and press any key to start: the snake begins at a random
; place, heading toward the middle, with the food somewhere random. Steer with
; the arrow keys. Hitting a wall or yourself
; ends the game: the score (food eaten) is printed and the machine halts.
; The body is a ring buffer of cell coordinates (bx, by); grid marks the cells
; it covers. Each cell is a 2x2 square on a 3-pixel pitch.
        .equ GW, 27
        .equ GH, 27
        .equ RING, 729
        .equ MOVECYC, 10000     ; cycles between moves
        li   t0, SCREEN_CX
        addi t0, t0, -40
        st   t0, ox(zero)
        li   t0, SCREEN_CY
        addi t0, t0, -40
        st   t0, oy(zero)
        ld   a0, ox(zero)       ; a gray frame, then the black board
        addi a0, a0, -1
        ld   a1, oy(zero)
        addi a1, a1, -1
        li   a2, GRAY
        li   a3, 83
        li   a4, 83
        call rect
        ld   a0, ox(zero)
        ld   a1, oy(zero)
        li   a2, BLACK
        li   a3, 81
        li   a4, 81
        call rect
        li   s4, 0              ; ring position of the head
        li   s5, 0              ; ring position of the tail
        li   s6, 0              ; score
        li   s8, KEY
        li   s9, CYCLES
wk:     ld   t1, 0(s8)          ; Reset reseeds RANDOM with a fixed value, so wait
        bnez t1, go             ; for a key: the cycle count at that moment
        wait                    ; (it depends on your timing) becomes the seed
        j    wk
go:     ld   t1, 0(s9)
        li   t0, RANDOM
        st   t1, 0(t0)          ; writing to RANDOM seeds it
        ld   t1, 0(t0)
        shri t1, t1, 15         ; the top 3 trits: -13..+13
        addi s0, t1, 13         ; start x, anywhere on the board
        ld   t1, 0(t0)
        shri t1, t1, 15
        addi s1, t1, 13         ; start y
        ld   t1, 0(t0)
        shri t1, t1, 17         ; the top trit: -1, 0 or +1
        li   s2, 0
        li   s3, 0
        bgtz t1, horiz
        li   s3, 1              ; start moving up or down, toward the middle
        li   t2, 13
        blt  s1, t2, dirdone
        li   s3, -1
        j    dirdone
horiz:  li   s2, 1              ; or left or right, toward the middle
        li   t2, 13
        blt  s0, t2, dirdone
        li   s2, -1
dirdone: li  t1, GW
        mul  t1, t1, s1
        add  t1, t1, s0
        li   t2, grid
        add  t1, t1, t2
        li   t3, 1
        st   t3, 0(t1)          ; the first cell is covered
        st   s0, bx(zero)
        st   s1, by(zero)
        mv   a0, s0
        mv   a1, s1
        li   a2, GREEN
        call cell
        call newfood

tick:   ld   s7, 0(s9)          ; start of this move
rk:     ld   t0, 0(s8)          ; read the keys: 1 left, 2 right, 3 up, 4 down
        beqz t0, step
        li   t1, 1
        bne  t0, t1, k2
        bnez s2, rk             ; left or right only while moving up or down
        li   s2, -1
        li   s3, 0
        j    drain
k2:     li   t1, 2
        bne  t0, t1, k3
        bnez s2, rk
        li   s2, 1
        li   s3, 0
        j    drain
k3:     li   t1, 3
        bne  t0, t1, k4
        bnez s3, rk
        li   s2, 0
        li   s3, -1
        j    drain
k4:     li   t1, 4
        bne  t0, t1, rk
        bnez s3, rk
        li   s2, 0
        li   s3, 1
drain:  ld   t0, 0(s8)          ; one turn per move: ignore the other keys
        bnez t0, drain

step:   add  s0, s0, s2
        add  s1, s1, s3
        bltz s0, dead
        bltz s1, dead
        li   t0, GW
        bge  s0, t0, dead
        li   t0, GH
        bge  s1, t0, dead
        li   t0, GW
        mul  t0, t0, s1
        add  t0, t0, s0
        li   t1, grid
        add  t1, t1, t0
        ld   t2, 0(t1)
        bnez t2, dead           ; ran into itself
        li   t3, 1
        st   t3, 0(t1)
        addi s4, s4, 1          ; add the new head to the ring
        li   t0, RING
        blt  s4, t0, hp
        li   s4, 0
hp:     li   t1, bx
        add  t1, t1, s4
        st   s0, 0(t1)
        li   t1, by
        add  t1, t1, s4
        st   s1, 0(t1)
        mv   a0, s0
        mv   a1, s1
        li   a2, GREEN
        call cell
        ld   t0, fx(zero)       ; on the food?
        bne  s0, t0, nofood
        ld   t0, fy(zero)
        bne  s1, t0, nofood
        addi s6, s6, 1          ; yes: score, grow (the tail stays), new food
        call newfood
        j    wm
nofood: li   t1, bx             ; no: the tail cell is freed
        add  t1, t1, s5
        ld   a0, 0(t1)
        li   t1, by
        add  t1, t1, s5
        ld   a1, 0(t1)
        li   t0, GW
        mul  t0, t0, a1
        add  t0, t0, a0
        li   t1, grid
        add  t1, t1, t0
        st   zero, 0(t1)
        li   a2, BLACK
        call cell
        addi s5, s5, 1
        li   t0, RING
        blt  s5, t0, wm
        li   s5, 0
wm:     ld   t0, 0(s9)          ; wait for the end of this move
        sub  t0, t0, s7
        li   t1, MOVECYC
        blt  t0, t1, wm
        j    tick
dead:   print s6                ; the score
        halt

cell:   addi sp, sp, -1         ; draw board cell (a0, a1) in colour a2
        st   ra, 0(sp)
        shli a0, a0, 1          ; times 3
        ld   t0, ox(zero)
        add  a0, a0, t0
        shli a1, a1, 1
        ld   t0, oy(zero)
        add  a1, a1, t0
        li   a3, 2
        li   a4, 2
        call rect
        ld   ra, 0(sp)
        addi sp, sp, 1
        ret

newfood: addi sp, sp, -1        ; put food on a random free cell
        st   ra, 0(sp)
nf:     li   t0, RANDOM
        ld   t1, 0(t0)
        shri t1, t1, 15         ; the top 3 trits: -13..+13
        addi t3, t1, 13         ; x
        ld   t1, 0(t0)
        shri t1, t1, 15
        addi t2, t1, 13         ; y
        li   t4, GW
        mul  t4, t4, t2
        add  t4, t4, t3
        li   t5, grid
        add  t5, t5, t4
        ld   t6, 0(t5)
        bnez t6, nf             ; covered by the snake: try again
        st   t3, fx(zero)
        st   t2, fy(zero)
        mv   a0, t3
        mv   a1, t2
        li   a2, RED
        call cell
        ld   ra, 0(sp)
        addi sp, sp, 1
        ret

rect:   li   t0, SCREEN_W       ; fill a rectangle: a0=x a1=y a2=colour a3=w a4=h
        mul  t1, a1, t0
        add  t1, t1, a0
        li   t2, SCREEN
        add  t1, t1, t2
        sub  t5, t0, a3
        mv   t3, a4
rr:     mv   t4, a3
rc:     st   a2, 0(t1)
        addi t1, t1, 1
        addi t4, t4, -1
        bgtz t4, rc
        add  t1, t1, t5
        addi t3, t3, -1
        bgtz t3, rr
        ret

ox:     .word 0
oy:     .word 0
fx:     .word 0
fy:     .word 0
grid:   .space 729
bx:     .space 729
by:     .space 729
"""