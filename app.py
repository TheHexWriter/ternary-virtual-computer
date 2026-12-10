"""app.py - a window around the trisc virtual machine.

    python3 app.py                       default machine
    python3 app.py --ram 6561 --hz 1000  smaller RAM, slower clock

Left : program, controls, virtual CPU / RAM / storage panels, stats, registers.
Right: the 640x480 virtual screen (160x120 pixels, each shown 4x4) and a console.
Needs only the Python standard library (tkinter). On Debian/Ubuntu: apt install python3-tk
"""
import argparse
import math
import os
import re
import tkinter as tk
from time import perf_counter
from tkinter import filedialog, messagebox, ttk

from machine import (DEFAULT_RES, TRITS_PER_KIT, TRITS_PER_TRYTE, TRYTES_PER_WORD, Machine,
                     fmt_trits, validate_resolution)
from samples import DEFAULT_SAMPLE, SAMPLES
from trisc import ENGINE, REG_NAMES, W, _fast, disasm

MAX_HZ_LOG10 = 9 if _fast else 7    # slider top: 1 GHz with the C engine, 10 MHz without
RESOLUTIONS = [(160, 120), (320, 240), (400, 300), (640, 480)]   # virtual pixels
SCALES = (1, 2, 3, 4, 5, 6, 8)         # real pixels per virtual pixel
DEFAULT_SCALE = 4
LEFT_W, BELOW_H = 470, 240             # room taken by the left panel / by console + toolbar
BG, PANEL, FG, MUTED, ACCENT = "#17191f", "#20232b", "#d6dae4", "#8a92a6", "#6ea8fe"
GOOD, WARN, BAD = "#7bd88f", "#f2c94c", "#ff6b6b"

HELP = f"""\
WORD  {W} trits = {TRYTES_PER_WORD} trytes
UNITS 1 tryte = {TRITS_PER_TRYTE} trits
      1 KiT   = {TRITS_PER_KIT} trits (3^6)

MEMORY MAP (word addresses)
  0 .. RAM        program, data, stack
  SCREEN          width x height pixels, 1 word each
                  (use SCREEN_W SCREEN_H SCREEN_CX SCREEN_CY)
  KEY      r      next key code (0 = none)
  CONSOLE  w      write a character code
  DISK_ADDR r/w   disk pointer
  DISK_DATA r/w   disk[pointer], then +1
  CYCLES   r      instructions executed
  VIDEO_W VIDEO_H r  screen size in pixels
  MEM_SIZE r      RAM size in words
  RANDOM   r/w    next random word / set seed
  TIME     r      seconds since reset

COLOUR  word = R + 243G + 59049B
  each channel -121..+121 (243 levels)
  G_STEP = 243, B_STEP = 59049
  BLACK WHITE GRAY RED GREEN BLUE
  YELLOW CYAN MAGENTA   (predefined)

KEYS  click the screen first, then type
  arrows = 1 left, 2 right, 3 up, 4 down
  Enter = 10, Backspace = 8

ASSEMBLY  (see Editor...)
  add rd, rs1, rs2   addi rd, rs1, imm
  ld rd, off(rs)     st rs, off(rs)
  beq/bne/blt/bge/bgt/ble rs1, rs2, label
  li mv j call ret nop   wait (idle until a key)
  .equ .word .string .tstring .org .space
  ld t0, label(zero)  reads a variable below 9842

TRIDOS  pick "Boot from disk" (build the disk
  with mkdisk.py), or: app.py --boot
  then type HELP. Programs: .TASM files on
  the disk; type a name to run it. Files to
  and from the host: tridosfs.py
"""
BOOT_ITEM = "Boot from disk (TriDOS)"


def fmt_hz(hz):
    if hz >= 1e6:
        return f"{hz / 1e6:.2f} MHz"
    if hz >= 1e3:
        return f"{hz / 1e3:.1f} kHz"
    return f"{hz:.0f} Hz"


def key_code(event):
    special = {"Left": 1, "Right": 2, "Up": 3, "Down": 4,
               "Return": 10, "KP_Enter": 10, "BackSpace": 8}
    if event.keysym in special:
        return special[event.keysym]
    if event.char and ord(event.char) >= 32:
        return ord(event.char)
    return 0


class App:
    def __init__(self, root, machine, hz=100_000, scale=DEFAULT_SCALE, boot=False):
        self.root, self.m = root, machine
        self.scale = scale
        self.screen_label = None
        self.big = None
        self._apply_scale_limits()
        self.hz = max(1, hz)
        self.running = False
        self.credit = 0.0                    # fractional instructions owed to the CPU
        self.last_tick = self.last_draw = self.last_ui = perf_counter()
        self.disk_changed_at = None          # when a program last changed the disk
        self.autosave = True
        self.rate_t, self.rate_cycles, self.actual_hz = perf_counter(), 0, 0.0
        self.source = SAMPLES[DEFAULT_SAMPLE]
        self.editor = None
        self.v = {}                          # StringVars for the value labels
        self.labels = {}                     # the matching Label widgets

        root.title("TRISC - balanced ternary machine")
        root.configure(bg=BG)
        root.resizable(False, False)
        self._style()
        self._build_left()
        self._build_right()
        root.bind("<Key>", self.on_key)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.log(f"> CPU engine: {ENGINE}\n" if _fast else
                 "> CPU engine: Python (run build.py for a ~100x faster C engine)\n")
        if boot:
            self.sample_var.set(BOOT_ITEM)
            self.boot_disk()
        else:
            self.load_source(self.source, DEFAULT_SAMPLE)
            self.start()
        self.tick()

    # ------------------------------------------------------------ styling
    def _style(self):
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL,
                     bordercolor="#2c303b", lightcolor=PANEL, darkcolor=PANEL)
        st.configure("TFrame", background=BG)
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("Mono.TLabel", font="TkFixedFont")
        st.configure("TLabelframe", background=BG, bordercolor="#2c303b")
        st.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
        st.configure("TButton", background=PANEL, foreground=FG, padding=(8, 3))
        st.map("TButton", background=[("active", "#2d3140")])
        st.configure("TCombobox", fieldbackground=PANEL, background=PANEL,
                     foreground=FG, arrowcolor=FG)
        st.configure("TNotebook", background=BG, bordercolor="#2c303b")
        st.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(10, 3))
        st.map("TNotebook.Tab", foreground=[("selected", FG)],
               background=[("selected", "#2d3140")])
        st.configure("Horizontal.TProgressbar", troughcolor=PANEL, background=ACCENT,
                     bordercolor="#2c303b")
        st.configure("Horizontal.TScale", background=BG, troughcolor=PANEL)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)

    # ------------------------------------------------------------ layout
    def _rows(self, frame, rows):
        """Create 'label ........ value' rows; values live in self.v[key]."""
        for r, (key, text) in enumerate(rows):
            ttk.Label(frame, text=text, style="Muted.TLabel").grid(row=r, column=0, sticky="w")
            self.v[key] = tk.StringVar(value="-")
            lbl = ttk.Label(frame, textvariable=self.v[key], style="Mono.TLabel")
            lbl.grid(row=r, column=1, sticky="e")
            self.labels[key] = lbl
        frame.columnconfigure(1, weight=1)

    def _build_left(self):
        left = ttk.Frame(self.root, padding=(10, 10, 5, 10))
        left.grid(row=0, column=0, sticky="ns")

        # program + controls
        top = ttk.Frame(left)
        top.pack(fill="x")
        self.sample_var = tk.StringVar(value=DEFAULT_SAMPLE)
        combo = ttk.Combobox(top, textvariable=self.sample_var, values=list(SAMPLES) + [BOOT_ITEM],
                             state="readonly", width=24, takefocus=False)
        combo.pack(side="left", fill="x", expand=True)
        combo.bind("<<ComboboxSelected>>", lambda e: self.on_pick_sample())
        ttk.Button(top, text="Editor...", takefocus=False,
                   command=self.open_editor).pack(side="left", padx=(4, 0))
        ttk.Button(top, text="Open...", takefocus=False,
                   command=self.open_file).pack(side="left", padx=(4, 0))

        ctl = ttk.Frame(left)
        ctl.pack(fill="x", pady=(6, 4))
        self.run_btn = ttk.Button(ctl, text="Pause", takefocus=False, command=self.toggle_run)
        self.run_btn.pack(side="left")
        ttk.Button(ctl, text="Step", takefocus=False, command=self.single_step).pack(
            side="left", padx=4)
        ttk.Button(ctl, text="Reset", takefocus=False, command=self.reset).pack(side="left")

        # CPU
        cpu = ttk.LabelFrame(left, text="Virtual CPU", padding=6)
        cpu.pack(fill="x", pady=3)
        self._rows(cpu, [("state", "State"), ("hz", "Clock target"),
                         ("actual", "Clock actual"), ("cycles", "Cycles"),
                         ("pc", "Next instruction")])
        self.speed = ttk.Scale(cpu, from_=0, to=MAX_HZ_LOG10, orient="horizontal",
                               command=self.on_speed)
        self.speed.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.speed.set(math.log10(self.hz))

        # RAM
        ram = ttk.LabelFrame(left, text="Virtual RAM", padding=6)
        ram.pack(fill="x", pady=3)
        self._rows(ram, [("ram_size", "Size"), ("ram_used", "In use"),
                         ("ram_rw", "Reads / writes")])
        self.ram_bar = ttk.Progressbar(ram, maximum=100)
        self.ram_bar.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        # storage
        sto = ttk.LabelFrame(left, text="Virtual storage", padding=6)
        sto.pack(fill="x", pady=3)
        self._rows(sto, [("dk_size", "Capacity"), ("dk_used", "Stored"),
                         ("dk_rw", "Reads / writes")])
        self.disk_bar = ttk.Progressbar(sto, maximum=100)
        self.disk_bar.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        btns = ttk.Frame(sto)
        btns.grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(btns, text="Save disk", takefocus=False, command=self.save_disk).pack(side="left")
        ttk.Button(btns, text="Format", takefocus=False, command=self.format_disk).pack(
            side="left", padx=4)

        # stats / registers / help
        nb = ttk.Notebook(left)
        nb.pack(fill="both", expand=True, pady=(6, 0))
        self.stats_box = self._page(nb)
        self.regs_box = self._page(nb)
        help_box = self._page(nb)
        self._set_text(help_box, HELP)
        nb.add(self.stats_box, text="Stats")
        nb.add(self.regs_box, text="Registers")
        nb.add(self._build_debug(nb), text="Debug")
        nb.add(help_box, text="Help")

    def _build_debug(self, nb):
        """Breakpoints and a memory viewer. Addresses can be numbers or labels."""
        page = tk.Frame(nb, bg=PANEL, padx=8, pady=6)
        def field(row, label, command, buttons):
            ttk.Label(page, text=label, background=PANEL, style="Muted.TLabel").grid(
                row=row, column=0, sticky="w")
            entry = ttk.Entry(page, width=16)
            entry.grid(row=row, column=1, sticky="w", padx=4)
            entry.bind("<Return>", lambda e: command())
            for i, (text, cmd) in enumerate(buttons):
                ttk.Button(page, text=text, takefocus=False, command=cmd).grid(
                    row=row, column=2 + i, sticky="w", padx=(0, 4))
            return entry
        self.bp_entry = field(0, "Break at", self.add_breakpoint,
                              [("Set", self.add_breakpoint), ("Clear", self.clear_breakpoints)])
        self.bp_var = tk.StringVar(value="no breakpoints")
        tk.Label(page, textvariable=self.bp_var, bg=PANEL, fg=MUTED, font="TkFixedFont",
                 anchor="w", justify="left", wraplength=380).grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(2, 6))
        self.mem_entry = field(2, "Memory at", self.show_memory, [("Show", self.show_memory)])
        self.mem_entry.insert(0, "pc")
        self.mem_box = tk.Text(page, height=7, width=50, bg=PANEL, fg=FG, relief="flat",
                               font="TkFixedFont", state="disabled", wrap="none",
                               highlightthickness=0)
        self.mem_box.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 0))
        return page

    def add_breakpoint(self):
        try:
            addr = self.m.resolve(self.bp_entry.get())
            self.m.set_breakpoint(addr)
        except ValueError as e:
            messagebox.showerror("Breakpoint", str(e))
            return
        self.bp_entry.delete(0, "end")
        self.log(f"> breakpoint at {self._addr_name(addr)}\n")
        self.refresh(force=True)

    def clear_breakpoints(self):
        self.m.clear_breakpoints()
        self.refresh(force=True)

    def show_memory(self):
        self.refresh(force=True)

    def _addr_name(self, addr):
        where = self.m.where(addr)
        return f"{addr} ({where})" if where else str(addr)

    def _memory_text(self):
        text = self.mem_entry.get().strip() or "pc"
        try:
            start = self.m.cpu.pc if text == "pc" else self.m.resolve(text)
        except ValueError as e:
            return str(e)
        lines = []
        for addr in range(start, start + 7):
            if not 0 <= addr < self.m.ram_words:
                break
            value = self.m.bus.ram[addr]
            mark = ">" if addr == self.m.cpu.pc else ("*" if addr in self.m.breakpoints else " ")
            label = self.m.where(addr)
            if "+" in label:
                label = ""
            lines.append(f"{mark}{addr:>6} {label[:12]:<12} {value:>10}  {self._instr_at(addr)}")
        return "\n".join(lines)

    def _page(self, notebook):
        """A fixed-size read-only text area (so every tab has the same height)."""
        return tk.Text(notebook, height=10, width=50, bg=PANEL, fg=FG, relief="flat",
                       font="TkFixedFont", state="disabled", wrap="none",
                       highlightthickness=0, padx=8, pady=6)

    @staticmethod
    def _set_text(box, text):
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("1.0", text)
        box.configure(state="disabled")

    def _build_right(self):
        right = ttk.Frame(self.root, padding=(5, 10, 10, 10))
        right.grid(row=0, column=1, sticky="n")

        # toolbar: resolution (virtual pixels) and pixel size (real pixels per virtual pixel)
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text="Resolution", style="Muted.TLabel").pack(side="left")
        self.res_var = tk.StringVar()
        self.res_box = ttk.Combobox(bar, textvariable=self.res_var, state="readonly",
                                    width=10, takefocus=False)
        self.res_box.pack(side="left", padx=(4, 14))
        self.res_box.bind("<<ComboboxSelected>>", lambda e: self.on_resolution())
        ttk.Label(bar, text="Pixel size", style="Muted.TLabel").pack(side="left")
        self.scale_var = tk.StringVar()
        self.scale_box = ttk.Combobox(bar, textvariable=self.scale_var, state="readonly",
                                      width=4, takefocus=False)
        self.scale_box.pack(side="left", padx=(4, 0))
        self.scale_box.bind("<<ComboboxSelected>>", lambda e: self.on_scale())
        self.size_var = tk.StringVar()
        ttk.Label(bar, textvariable=self.size_var, style="Muted.TLabel").pack(side="right")

        self._new_small()
        self.screen_label = tk.Label(right, image=self._current_image(), bd=0,
                                     highlightthickness=2, highlightbackground="#2c303b",
                                     highlightcolor=ACCENT, takefocus=1)
        self.screen_label.pack()
        self.screen_label.bind("<Button-1>", lambda e: self.screen_label.focus_set())
        self._sync_toolbar()

        ttk.Label(right, text="Console", style="Muted.TLabel").pack(anchor="w", pady=(8, 2))
        box = ttk.Frame(right)
        box.pack(fill="both", expand=True)
        self.console = tk.Text(box, height=8, width=80, bg=PANEL, fg=FG, relief="flat",
                               font="TkFixedFont", wrap="word", state="disabled",
                               insertbackground=FG, highlightthickness=0)
        sb = ttk.Scrollbar(box, command=self.console.yview)
        self.console.configure(yscrollcommand=sb.set)
        self.console.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    # ---- screen images:  small = 1 Tk pixel per virtual pixel,
    #                      big   = small magnified by self.scale (None when scale is 1)
    def _new_small(self):
        scr = self.m.screen
        self.small = tk.PhotoImage(width=scr.w, height=scr.h)
        self.small.put("#000000", to=(0, 0, scr.w, scr.h))
        scr.mark_all_dirty()                     # everything must be repainted into it
        self._new_big()

    def _new_big(self):
        scr = self.m.screen
        self.big = (tk.PhotoImage(width=scr.w * self.scale, height=scr.h * self.scale)
                    if self.scale > 1 else None)
        self._rezoom()
        if self.screen_label is not None:
            self.screen_label.configure(image=self._current_image())

    def _current_image(self):
        return self.big if self.big is not None else self.small

    def _rezoom(self):
        if self.big is not None:
            self.big.tk.call(self.big.name, "copy", self.small.name,
                             "-zoom", self.scale, self.scale)

    def _screen_limits(self):
        try:
            return int(self.root.winfo_screenwidth()), int(self.root.winfo_screenheight())
        except Exception:
            return 10**6, 10**6

    def _apply_scale_limits(self):
        """Offer only pixel sizes whose window still fits on the real display."""
        scr = self.m.screen
        sw, sh = self._screen_limits()
        self.allowed_scales = [s for s in SCALES
                               if scr.w * s + LEFT_W <= sw and scr.h * s + BELOW_H <= sh] or [1]
        if self.scale not in self.allowed_scales:
            smaller = [s for s in self.allowed_scales if s <= self.scale]
            self.scale = max(smaller) if smaller else min(self.allowed_scales)

    def _sync_toolbar(self):
        scr = self.m.screen
        resolutions = list(RESOLUTIONS)
        if (scr.w, scr.h) not in resolutions:
            resolutions.append((scr.w, scr.h))
        self.res_box.configure(values=[f"{w} \u00d7 {h}" for w, h in resolutions])
        self.res_var.set(f"{scr.w} \u00d7 {scr.h}")
        self.scale_box.configure(values=[f"{s}\u00d7" for s in self.allowed_scales])
        self.scale_var.set(f"{self.scale}\u00d7")
        self.size_var.set(f"{scr.w * self.scale} \u00d7 {scr.h * self.scale} px on your screen")

    # ------------------------------------------------------------ actions
    def log(self, text):
        t = self.console
        t.configure(state="normal")
        t.insert("end", text)
        lines = int(t.index("end-1c").split(".")[0])
        if lines > 500:
            t.delete("1.0", f"{lines - 500}.0")
        t.see("end")
        t.configure(state="disabled")

    def on_pick_sample(self):
        name = self.sample_var.get()
        if name == BOOT_ITEM:
            self.boot_disk()
        elif self.load_source(SAMPLES[name], name):
            self.start()
        self.screen_label.focus_set()

    def boot_disk(self):
        """Power on from the disk, like a PC: the ROM runs the disk's boot sector."""
        self.pause()
        try:
            self.m.boot()
        except ValueError as e:
            messagebox.showerror("Boot", f"{e}\n\nDisk file: {self.m.disk_path}")
            return False
        self.credit = 0.0
        self.log(f"> booting from {self.m.disk_path}\n")
        self.refresh(force=True)
        self.start()
        return True

    def open_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("Assembly", "*.tasm *.asm *.s *.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            messagebox.showerror("Open", str(e))
            return
        if self.load_source(text, path.split("/")[-1]):
            self.start()

    def load_source(self, text, name="program"):
        """Assemble + load. Returns True on success."""
        self.pause()
        try:
            self.m.load(text)
        except (SyntaxError, ValueError) as e:
            messagebox.showerror("Assembler", str(e))
            return False
        self.source = text
        self.credit = 0.0
        self.log(f"> loaded {name}: {len(self.m.program)} words\n")
        if self.editor is not None:
            self.editor_text.delete("1.0", "end")
            self.editor_text.insert("1.0", text)
        self.refresh(force=True)
        return True

    def start(self):
        if self.m.stopped:
            if not self.m.program:
                return
            self.m.reset()
        self.m.resume()                      # run on past a breakpoint we stopped at
        self.running = True
        self.last_tick = perf_counter()
        self.run_btn.configure(text="Pause")

    def pause(self):
        self.running = False
        self.run_btn.configure(text="Run")

    def toggle_run(self):
        self.pause() if self.running else self.start()
        self.screen_label.focus_set()

    def single_step(self):
        self.pause()
        if not self.m.stopped:
            self.m.step()
            self.after_cycles()
        self.refresh(force=True)
        self.screen_label.focus_set()

    def reset(self):
        self.pause()
        self.m.reset()
        self.credit = 0.0
        self.log("> reset, booting from disk again\n" if self.m.booted else "> reset\n")
        self.refresh(force=True)
        self.screen_label.focus_set()

    def on_scale(self):
        """Pixel size changed: same virtual screen, bigger or smaller on your display."""
        self.scale = int(self.scale_var.get().rstrip("\u00d7"))
        self._new_big()
        self._sync_toolbar()
        self.screen_label.focus_set()

    def on_resolution(self):
        """Resolution changed: a different virtual screen, so the program restarts."""
        w, h = (int(x) for x in re.findall(r"\d+", self.res_var.get()))
        self.pause()
        error = None
        try:
            self.m.set_resolution(w, h)
        except (SyntaxError, ValueError) as e:
            error = e
        self._apply_scale_limits()
        self._new_small()
        self._sync_toolbar()
        if error:
            messagebox.showerror("Resolution", str(error))
        else:
            self.log(f"> resolution {w}x{h}, pixel size {self.scale}x\n")
            self.start()
        self.refresh(force=True)
        self.screen_label.focus_set()

    def on_speed(self, value):
        self.hz = max(1, int(round(10 ** float(value))))
        self.v["hz"].set(fmt_hz(self.hz))

    def save_disk(self):
        try:
            self.m.save_disk()
            self.log(f"> disk saved to {self.m.disk_path}\n")
        except OSError as e:
            messagebox.showerror("Save disk", str(e))

    def autosave_disk(self, now):
        """Like a real disk, writes reach the disk file: half a second after a
        program last changed the disk, it is saved."""
        if not (self.m.disk.dirty and self.autosave):
            self.disk_changed_at = None
            return
        if self.disk_changed_at is None:
            self.disk_changed_at = now
        elif now - self.disk_changed_at > 0.5:
            self.disk_changed_at = None
            try:
                self.m.save_disk()
            except OSError as e:
                self.autosave = False
                self.log(f"! could not save the disk ({e}); use Save disk\n")

    def format_disk(self):
        if messagebox.askyesno("Format", "Erase everything on the virtual disk?"):
            self.m.disk.format()
            self.refresh(force=True)

    def on_key(self, event):
        if self.running:
            code = key_code(event)
            if code:
                self.m.push_key(code)

    def on_close(self):
        if self.m.disk.dirty:                # only if a program changed the disk
            try:
                self.m.save_disk()
            except OSError:
                pass
        self.root.destroy()

    # ------------------------------------------------------------ editor window
    def open_editor(self):
        if self.editor is not None:
            self.editor.lift()
            return
        win = tk.Toplevel(self.root)
        win.title("Assembly editor")
        win.configure(bg=BG)
        self.editor = win
        self.editor_text = tk.Text(win, width=90, height=32, bg=PANEL, fg=FG,
                                   insertbackground=FG, font="TkFixedFont", undo=True,
                                   relief="flat", wrap="none")
        self.editor_text.insert("1.0", self.source)
        self.editor_text.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(bar, text="Assemble & Run", command=self.run_editor).pack(side="left")
        ttk.Button(bar, text="Close", command=self.close_editor).pack(side="left", padx=4)
        win.protocol("WM_DELETE_WINDOW", self.close_editor)

    def run_editor(self):
        if self.load_source(self.editor_text.get("1.0", "end"), "editor"):
            self.start()

    def close_editor(self):
        if self.editor is not None:
            self.editor.destroy()
            self.editor = None

    # ------------------------------------------------------------ main loop
    def after_cycles(self):
        """Called after the CPU has run: report faults and stop at halt."""
        if self.m.fault:
            self.log(f"! FAULT: {self.m.fault}\n")
            self.pause()
        elif self.m.cpu.halted:
            self.pause()
        elif self.m.cpu.hit_break:
            self.log(f"> break at {self._addr_name(self.m.cpu.pc)}\n")
            self.pause()
            self.refresh(force=True)

    def tick(self):
        now = perf_counter()
        dt = min(now - self.last_tick, 0.1)
        self.last_tick = now
        if self.running:
            # the clock slider says how many instructions we owe the CPU
            self.credit = min(self.credit + self.hz * dt, self.hz * 0.05 + 1)
            n = int(self.credit)
            if n:
                done = self.m.run_cycles(n, now + 0.010)   # 10 ms budget keeps the UI alive
                self.credit -= done
                self.after_cycles()
        self.autosave_disk(now)
        self.refresh()
        self.root.after(4, self.tick)

    def refresh(self, force=False):
        now = perf_counter()
        text = self.m.console.take()
        if text:
            self.log(text)
        if force or now - self.last_draw > 0.033:
            self.last_draw = now
            self.draw_screen()
        if force or now - self.last_ui > 0.15:
            self.last_ui = now
            self.update_panels(now)

    def draw_screen(self):
        scr = self.m.screen
        # a per-frame budget keeps big screens smooth: leftover rows are drawn next frame
        rows = scr.take_dirty_rows(max(8, 320_000 // scr.w))
        if not rows:
            return
        runs, start, prev = [], rows[0], rows[0]
        for y in rows[1:]:                       # group neighbouring rows into one put()
            if y != prev + 1:
                runs.append((start, prev))
                start = y
            prev = y
        runs.append((start, prev))
        for a, b in runs:                        # sent as binary PPM: 3 bytes per pixel
            ppm = b"P6 %d %d 255\n" % (scr.w, b + 1 - a) + scr.rgb_rows(a, b + 1)
            self.small.tk.call(self.small.name, "put", ppm, "-format", "ppm", "-to", 0, a)
        self._rezoom()

    # ------------------------------------------------------------ panels
    def update_panels(self, now):
        m, cpu, bus, disk, v = self.m, self.m.cpu, self.m.bus, self.m.disk, self.v

        if now - self.rate_t >= 0.5:
            self.actual_hz = (cpu.cycles - self.rate_cycles) / (now - self.rate_t)
            self.rate_t, self.rate_cycles = now, cpu.cycles
        if not self.running:
            self.actual_hz = 0.0

        state = m.state
        if self.running:
            state = "WAITING for a key" if cpu.waiting else "RUNNING"
        elif cpu.hit_break:
            state = "BREAKPOINT"
        v["state"].set(state)
        self.labels["state"].configure(foreground={
            "RUNNING": GOOD, "WAITING for a key": GOOD, "FAULT": BAD, "HALTED": WARN,
            "BREAKPOINT": WARN}.get(state, FG))
        v["hz"].set(fmt_hz(self.hz))
        v["actual"].set(fmt_hz(self.actual_hz))
        v["cycles"].set(f"{cpu.cycles:,}")
        v["pc"].set(f"{self._addr_name(cpu.pc)}: {self._instr_at(cpu.pc)}")

        v["ram_size"].set(m.size_text(m.ram_words))
        used = m.ram_used()
        v["ram_used"].set(f"{used:,} words, {fmt_trits(used * W)}  (stack {m.stack_depth():,})")
        v["ram_rw"].set(f"{bus.ram_reads:,} / {bus.ram_writes:,}")
        self.ram_bar["value"] = 100 * used / m.ram_words

        v["dk_size"].set(m.size_text(disk.capacity))
        v["dk_used"].set(f"{len(disk.data):,} words, {fmt_trits(len(disk.data) * W)}")
        v["dk_rw"].set(f"{disk.reads:,} / {disk.writes:,}")
        self.disk_bar["value"] = 100 * len(disk.data) / disk.capacity

        self._set_text(self.stats_box, self._stats_text())
        self._set_text(self.regs_box, self._regs_text())
        bps = sorted(m.breakpoints)
        self.bp_var.set("breakpoints: " + ", ".join(self._addr_name(a) for a in bps)
                        if bps else "no breakpoints")
        self._set_text(self.mem_box, self._memory_text())

    def _instr_at(self, pc):
        if not 0 <= pc < self.m.ram_words:
            return "-"
        try:
            return disasm(self.m.bus.word_at(pc))
        except Exception:
            return "(data)"

    def _stats_text(self):
        cpu, bus, scr = self.m.cpu, self.m.bus, self.m.screen
        stats = cpu.stats
        executed = sum(stats[k] for k in ("alu", "alui", "load", "store", "branch", "jump", "sys"))
        total = max(1, executed)
        idle = cpu.cycles - executed
        lines = [f"Instruction mix   ({executed:,} executed"
                 + (f", {idle:,} idle cycles)" if idle > 0 else ")")]
        for key, label in (("alu", "ALU reg"), ("alui", "ALU imm"), ("load", "load"),
                           ("store", "store"), ("branch", "branch"), ("jump", "jump/call"),
                           ("sys", "system")):
            n = cpu.stats[key]
            frac = n / total
            lines.append(f"  {label:<10}{'#' * round(frac * 16):<16} {frac * 100:5.1f}% {n:>10,}")
        br = cpu.stats["branch"]
        taken = 100 * cpu.stats["taken"] / br if br else 0
        lines.append(f"Branches taken {taken:.0f}%   multiplies {cpu.stats['mul']:,}")
        lines.append(f"Pixel writes {scr.writes:,}   device ops {bus.mmio_ops:,}")
        return "\n".join(lines)

    def _regs_text(self):
        rows = []
        for r in range(9):
            cols = []
            for c in range(3):
                i = r + 9 * c
                cols.append(f"{REG_NAMES[i]:>4} {self.m.cpu.regs[i]:>10}")
            rows.append("  ".join(cols))
        return "\n".join(rows)


def parse_resolution(text):
    m = re.fullmatch(r"(\d+)[xX](\d+)", text)
    if not m:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT, e.g. 640x480")
    w, h = int(m.group(1)), int(m.group(2))
    try:
        validate_resolution(w, h)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return w, h


def main():
    ap = argparse.ArgumentParser(description="TRISC virtual machine window")
    ap.add_argument("--ram", type=int, default=3**9, help="RAM size in words (default 19683)")
    ap.add_argument("--disk", type=int, default=3**10, help="disk size in words (default 59049)")
    ap.add_argument("--disk-file", default=None,
                    help="host file backing the disk (default disk.tdsk, or tridos.tdsk with --boot)")
    ap.add_argument("--boot", nargs="?", const="", metavar="DISK",
                    help="boot from a disk image at start (default tridos.tdsk); "
                         "the screen defaults to 320x240 at 3x")
    ap.add_argument("--hz", type=int, default=None,
                    help="initial CPU clock in Hz (default 100000, or the maximum with --boot)")
    ap.add_argument("--res", type=parse_resolution, default=None, metavar="WxH",
                    help="virtual screen resolution (default 160x120)")
    ap.add_argument("--scale", type=int, default=None,
                    help="real pixels per virtual pixel (default 4; 1 = one-to-one)")
    args = ap.parse_args()
    booting = args.boot is not None
    here = os.path.dirname(os.path.abspath(__file__))
    disk_file = args.boot or args.disk_file or (
        os.path.join(here, "tridos.tdsk") if booting else "disk.tdsk")
    res = args.res or ((320, 240) if booting else DEFAULT_RES)
    scale = args.scale or (3 if booting else DEFAULT_SCALE)
    hz = args.hz if args.hz is not None else (10**9 if booting else 100_000)
    machine = Machine(args.ram, args.disk, disk_file, resolution=res)
    root = tk.Tk()
    App(root, machine, hz, scale, boot=booting)
    root.mainloop()


if __name__ == "__main__":
    main()
