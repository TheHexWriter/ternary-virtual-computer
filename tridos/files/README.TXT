Welcome to TriDOS 0.2.

Everything on this disk is ternary: a sector is
243 words, a word is 18 trits, and a file name
is packed one character per tryte.

Try these:
  DIR               the files on the disk
  HELLO             runs HELLO.TASM: TriDOS
                    assembles it, then runs it
  TYPE HELLO.TASM   its source
  ASM HELLO.TASM    makes HELLO.EXE
  ARGS one two      a program gets its arguments
  NOTE              adds a line to NOTES.TXT
  COLORS            243 levels of each colour
  WRITE MY.TASM     write your own program,
                    then type MY to run it

A program ends with  jalr zero, zero, SYS_EXIT
