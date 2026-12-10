/* _trisc_fast: the TRISC CPU loop in C.

   Optional accelerator for trisc.py. It runs the same instruction set as
   CPU._run_py in trisc.py and works on the same Python objects:

     cpu.regs   array('q', 27)   registers, each in -LIM..+LIM
     cpu.counts array('q', 9)    statistics, in CPU.STAT_KEYS order
     cpu.pc, cpu.cycles, cpu.halted, cpu.on_print
     bus.ram    array('i')       RAM words
     bus.touched, bus.ccache     bytearrays (see RamBus in trisc.py)
     bus.screen.pix / .dirty / .w / .writes   when bus.vram_size > 0
     bus.read_io(addr), bus.write_io(addr, value)   every other address
     bus.breaks                  None, or bytearray: 1 = stop before this address
     cpu.skip_break, cpu.hit_break, cpu.waiting   (see CPU.run_cycles in trisc.py)
     bus.key_port, bus.cycles_port, bus.keys, bus.mmio_ops
                                 polling an empty KEY queue or the CYCLES port
                                 is answered here, without calling Python

   Build it with:  python3 build.py
*/
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdint.h>
#include <string.h>

#define MOD 387420489LL        /* 3^18 */
#define LIM 193710244LL        /* (3^18 - 1) / 2 */

enum { OP_SYS, OP_OP, OP_ADDI, OP_LUI, OP_SHLI, OP_SHRI, OP_LD, OP_ST,
       OP_BR, OP_BRN, OP_JAL, OP_JALR, N_OPS };
enum { F_ADD, F_SUB, F_MUL, F_CMP, F_TAND, F_TOR, F_SHL, F_SHR, N_FUNCT };
enum { S_ALU, S_ALUI, S_LOAD, S_STORE, S_BRANCH, S_TAKEN, S_JUMP, S_SYS, S_MUL, N_STATS };

typedef struct {
    int32_t imm, joff;
    int16_t boff;
    int8_t funct, cond;
    uint8_t valid, op, a, b, c, fidx;
} Dec;

static const int64_t P3[19] = {
    1, 3, 9, 27, 81, 243, 729, 2187, 6561, 19683, 59049, 177147, 531441,
    1594323, 4782969, 14348907, 43046721, 129140163, 387420489};

static PyObject *BusFault = NULL, *perf_counter = NULL;

static inline int64_t wrap(int64_t v) {
    v %= MOD;
    if (v > LIM) v -= MOD;
    else if (v < -LIM) v += MOD;
    return v;
}

/* the value of the lowest k balanced trits of x */
static inline int64_t brem(int64_t x, int k) {
    int64_t p = P3[k], h = p / 2, r = x % p;
    if (r > h) r -= p;
    else if (r < -h) r += p;
    return r;
}

static inline int64_t shift(int64_t x, int64_t n) {
    if (n == 0) return x;
    if (n >= 18 || n <= -18) return 0;
    if (n > 0) return wrap(x * P3[n]);
    return (x - brem(x, (int)-n)) / P3[-n];
}

static int64_t tritwise(int64_t x, int64_t y, int is_min) {
    int64_t out = 0;
    for (int i = 0; i < 18; i++) {
        int64_t tx = brem(x, 1), ty = brem(y, 1);
        x = (x - tx) / 3;
        y = (y - ty) / 3;
        out += (is_min ? (tx < ty ? tx : ty) : (tx > ty ? tx : ty)) * P3[i];
    }
    return out;
}

static inline int field_index(int64_t v) { return v > 0 ? (int)(2 * v - 1) : (int)(-2 * v); }

static int decode(int64_t w, Dec *d) {
    int64_t op = brem(w, 3); w = (w - op) / 27;
    int64_t a = brem(w, 3);  w = (w - a) / 27;
    int64_t b = brem(w, 3);  w = (w - b) / 27;
    int64_t imm = w, t = w;
    int64_t c = brem(t, 3);  t = (t - c) / 27;
    int64_t f = brem(t, 3);
    int64_t cond = brem(imm, 1);
    int oi = field_index(op), fi = field_index(f);
    if (oi >= N_OPS) {
        PyErr_Format(PyExc_RuntimeError, "illegal opcode %lld", (long long)op);
        return -1;
    }
    d->op = (uint8_t)oi;
    d->a = (uint8_t)field_index(a);
    d->b = (uint8_t)field_index(b);
    d->c = (uint8_t)field_index(c);
    d->fidx = fi < N_FUNCT ? (uint8_t)fi : 255;
    d->funct = (int8_t)f;
    d->imm = (int32_t)imm;
    d->cond = (int8_t)cond;
    d->boff = (int16_t)((imm - cond) / 3);
    d->joff = (int32_t)(b + 27 * imm);
    d->valid = 1;
    return 0;
}

/* ---------------------------------------------------------- attribute helpers */

static int get_ll(PyObject *o, const char *name, long long *out) {
    PyObject *v = PyObject_GetAttrString(o, name);
    if (!v) return -1;
    *out = PyLong_AsLongLong(v);
    Py_DECREF(v);
    return (*out == -1 && PyErr_Occurred()) ? -1 : 0;
}

static int get_bool(PyObject *o, const char *name, int *out) {
    PyObject *v = PyObject_GetAttrString(o, name);
    if (!v) return -1;
    *out = PyObject_IsTrue(v);
    Py_DECREF(v);
    return *out < 0 ? -1 : 0;
}

static int set_ll(PyObject *o, const char *name, long long x) {
    PyObject *v = PyLong_FromLongLong(x);
    if (!v) return -1;
    int r = PyObject_SetAttrString(o, name, v);
    Py_DECREF(v);
    return r;
}

static int set_bool(PyObject *o, const char *name, int x) {
    return PyObject_SetAttrString(o, name, x ? Py_True : Py_False);
}

static int get_buf(PyObject *o, const char *name, Py_buffer *view, Py_ssize_t min_bytes) {
    PyObject *v = PyObject_GetAttrString(o, name);
    if (!v) return -1;
    int r = PyObject_GetBuffer(v, view, PyBUF_WRITABLE);
    Py_DECREF(v);
    if (r < 0) return -1;
    if (view->len < min_bytes) {
        PyErr_Format(PyExc_ValueError, "%s is too small for the machine", name);
        PyBuffer_Release(view);
        view->obj = NULL;
        return -1;
    }
    return 0;
}

static void release(Py_buffer *view) {
    if (view->obj) PyBuffer_Release(view);
    view->obj = NULL;
}

static int call_ll(PyObject *fn, long long arg, long long *out) {
    PyObject *a = PyLong_FromLongLong(arg);
    if (!a) return -1;
    PyObject *r = PyObject_CallFunctionObjArgs(fn, a, NULL);
    Py_DECREF(a);
    if (!r) return -1;
    if (out) {
        *out = PyLong_AsLongLong(r);
        Py_DECREF(r);
        return (*out == -1 && PyErr_Occurred()) ? -1 : 0;
    }
    Py_DECREF(r);
    return 0;
}

static int call_ll2(PyObject *fn, long long x, long long y) {
    PyObject *a = PyLong_FromLongLong(x), *b = PyLong_FromLongLong(y), *r = NULL;
    if (a && b) r = PyObject_CallFunctionObjArgs(fn, a, b, NULL);
    Py_XDECREF(a);
    Py_XDECREF(b);
    if (!r) return -1;
    Py_DECREF(r);
    return 0;
}

/* ---------------------------------------------------------- run */

static PyObject *run(PyObject *Py_UNUSED(mod), PyObject *args) {
    PyObject *cpu, *bus;
    long long n;
    double deadline;
    if (!PyArg_ParseTuple(args, "OOLd", &cpu, &bus, &n, &deadline)) return NULL;

    Py_buffer bregs = {0}, bcnt = {0}, bram = {0}, btouch = {0}, bcache = {0},
              bpix = {0}, bdirty = {0}, bbrk = {0};
    PyObject *screen = NULL, *on_print = NULL, *read_io = NULL, *write_io = NULL,
             *keys = NULL;
    long long pc, cycles, ram_words, ram_reads, ram_writes, vbase = 0, vsize = 0,
              width = 1, scr_writes = 0, done = 0, key_port = -1, cycles_port = -1,
              mmio = 0;
    int halted, pystale, cstale, loaded = 0, wrote = 0, failed = 1, skip = 0, hit = 0,
        waiting = 0;
    uint8_t *brk = NULL;
    int64_t R[27], cnt[N_STATS];

    if (!perf_counter) {
        PyErr_SetString(PyExc_RuntimeError, "_trisc_fast.setup() was not called");
        return NULL;
    }
    if (get_ll(cpu, "pc", &pc) < 0 || get_ll(cpu, "cycles", &cycles) < 0 ||
        get_bool(cpu, "halted", &halted) < 0 ||
        get_bool(cpu, "skip_break", &skip) < 0 ||
        get_ll(bus, "ram_words", &ram_words) < 0 ||
        get_ll(bus, "ram_reads", &ram_reads) < 0 ||
        get_ll(bus, "ram_writes", &ram_writes) < 0 ||
        get_bool(bus, "ccache_stale", &cstale) < 0 ||
        get_bool(bus, "pycache_stale", &pystale) < 0 ||
        get_ll(bus, "vram_size", &vsize) < 0 ||
        get_buf(cpu, "regs", &bregs, 27 * 8) < 0 ||
        get_buf(cpu, "counts", &bcnt, N_STATS * 8) < 0 ||
        get_buf(bus, "ram", &bram, ram_words * 4) < 0 ||
        get_buf(bus, "touched", &btouch, ram_words) < 0 ||
        get_buf(bus, "ccache", &bcache, ram_words * (Py_ssize_t)sizeof(Dec)) < 0)
        goto out;
    if (bregs.itemsize != 8 || bcnt.itemsize != 8 || bram.itemsize != 4) {
        PyErr_SetString(PyExc_TypeError, "regs/counts must be array('q'), ram array('i')");
        goto out;
    }
    if (vsize > 0) {
        if (get_ll(bus, "screen_base", &vbase) < 0 ||
            !(screen = PyObject_GetAttrString(bus, "screen")) ||
            get_ll(screen, "w", &width) < 0 || get_ll(screen, "writes", &scr_writes) < 0 ||
            get_buf(screen, "pix", &bpix, vsize * 4) < 0 ||
            get_buf(screen, "dirty", &bdirty, (vsize + width - 1) / width) < 0)
            goto out;
        if (bpix.itemsize != 4 || width < 1) {
            PyErr_SetString(PyExc_TypeError, "screen.pix must be array('i')");
            goto out;
        }
    }
    {
        PyObject *b = PyObject_GetAttrString(bus, "breaks");
        if (!b) goto out;
        int none = (b == Py_None);
        Py_DECREF(b);
        if (!none) {
            if (get_buf(bus, "breaks", &bbrk, ram_words) < 0) goto out;
            brk = (uint8_t *)bbrk.buf;
        }
    }
    if (!(on_print = PyObject_GetAttrString(cpu, "on_print")) ||
        !(read_io = PyObject_GetAttrString(bus, "read_io")) ||
        !(write_io = PyObject_GetAttrString(bus, "write_io")))
        goto out;
    if (PyObject_HasAttrString(bus, "key_port")) {
        if (get_ll(bus, "key_port", &key_port) < 0 ||
            get_ll(bus, "cycles_port", &cycles_port) < 0 ||
            get_ll(bus, "mmio_ops", &mmio) < 0 ||
            !(keys = PyObject_GetAttrString(bus, "keys")))
            goto out;
    }

    int64_t *regs = (int64_t *)bregs.buf, *counts = (int64_t *)bcnt.buf;
    int32_t *ram = (int32_t *)bram.buf, *pix = (int32_t *)bpix.buf;
    uint8_t *touched = (uint8_t *)btouch.buf, *dirty = (uint8_t *)bdirty.buf;
    Dec *cache = (Dec *)bcache.buf;
    memcpy(R, regs, sizeof R);
    memcpy(cnt, counts, sizeof cnt);
    if (cstale) memset(cache, 0, (size_t)ram_words * sizeof(Dec));
    loaded = 1;
    const int check_time = deadline < 1e300;

#define SYNC_CYCLES() do { if (set_ll(cpu, "cycles", cycles) < 0) goto out; } while (0)
#define SYNC_MMIO() do { if (keys && set_ll(bus, "mmio_ops", mmio) < 0) goto out; } while (0)
#define SETR(r, v) do { if (r) R[r] = (v); } while (0)

    while (done < n && !halted) {
        if (pc < 0 || pc >= ram_words) {
            PyErr_Format(BusFault, "instruction fetch from unmapped address %lld", pc);
            goto out;
        }
        if (brk && brk[pc]) {
            if (skip) skip = 0;
            else { hit = 1; break; }
        }
        Dec *d = &cache[pc];
        if (!d->valid && decode(ram[pc], d) < 0) goto out;
        long long npc = pc + 1;
        int64_t x, y, v, addr;

        switch (d->op) {
        case OP_ADDI:
            cnt[S_ALUI]++;
            v = R[d->b] + d->imm;
            if (v > LIM) v -= MOD; else if (v < -LIM) v += MOD;
            SETR(d->a, v);
            break;
        case OP_BR:
        case OP_BRN:
            cnt[S_BRANCH]++;
            x = R[d->a]; y = R[d->b];
            if ((((x > y) - (x < y)) == d->cond) == (d->op == OP_BR)) {
                cnt[S_TAKEN]++;
                npc += d->boff;
            }
            break;
        case OP_OP:
            if (d->fidx == 255) {
                PyErr_Format(PyExc_RuntimeError, "illegal ALU function %d", (int)d->funct);
                goto out;
            }
            cnt[S_ALU]++;
            x = R[d->b]; y = R[d->c];
            switch (d->fidx) {
            case F_ADD: v = x + y; if (v > LIM) v -= MOD; else if (v < -LIM) v += MOD; break;
            case F_SUB: v = x - y; if (v > LIM) v -= MOD; else if (v < -LIM) v += MOD; break;
            case F_MUL: cnt[S_MUL]++; v = wrap(x * y); break;
            case F_CMP: v = (x > y) - (x < y); break;
            case F_SHL: v = shift(x, y); break;
            case F_SHR: v = shift(x, -y); break;
            case F_TAND: v = tritwise(x, y, 1); break;
            default: v = tritwise(x, y, 0); break;
            }
            SETR(d->a, v);
            break;
        case OP_LD:
            cnt[S_LOAD]++;
            addr = R[d->b] + d->imm;
            if (addr > LIM) addr -= MOD; else if (addr < -LIM) addr += MOD;
            if (addr >= 0 && addr < ram_words) {
                ram_reads++;
                v = ram[addr];
            } else if (addr - vbase >= 0 && addr - vbase < vsize) {
                v = pix[addr - vbase];
            } else if (addr == cycles_port) {
                mmio++;
                v = wrap(cycles);
            } else if (addr == key_port && PyObject_Length(keys) == 0) {
                mmio++;
                v = 0;
            } else {
                long long got;
                SYNC_CYCLES();
                SYNC_MMIO();
                if (call_ll(read_io, addr, &got) < 0) goto out;
                if (keys && get_ll(bus, "mmio_ops", &mmio) < 0) goto out;
                v = wrap(got);
            }
            SETR(d->a, v);
            break;
        case OP_ST:
            cnt[S_STORE]++;
            addr = R[d->b] + d->imm;
            if (addr > LIM) addr -= MOD; else if (addr < -LIM) addr += MOD;
            v = R[d->a];
            if (addr >= 0 && addr < ram_words) {
                ram_writes++;
                ram[addr] = (int32_t)v;
                touched[addr] = 1;
                cache[addr].valid = 0;
                wrote = 1;
            } else if (addr - vbase >= 0 && addr - vbase < vsize) {
                int64_t i = addr - vbase;
                scr_writes++;
                if (pix[i] != v) {
                    pix[i] = (int32_t)v;
                    dirty[i / width] = 1;
                }
            } else {
                SYNC_CYCLES();
                SYNC_MMIO();
                if (call_ll2(write_io, addr, v) < 0) goto out;
                if (keys && get_ll(bus, "mmio_ops", &mmio) < 0) goto out;
            }
            break;
        case OP_JAL:
            cnt[S_JUMP]++;
            SETR(d->a, wrap(npc));
            npc += d->joff;
            break;
        case OP_JALR:
            cnt[S_JUMP]++;
            v = R[d->b] + d->imm;
            if (v > LIM) v -= MOD; else if (v < -LIM) v += MOD;
            SETR(d->a, wrap(npc));
            npc = v;
            break;
        case OP_LUI:
            cnt[S_ALUI]++;
            SETR(d->a, (int64_t)d->imm * 19683);
            break;
        case OP_SHLI:
            cnt[S_ALUI]++;
            SETR(d->a, shift(R[d->b], d->imm));
            break;
        case OP_SHRI:
            cnt[S_ALUI]++;
            SETR(d->a, shift(R[d->b], -(int64_t)d->imm));
            break;
        default: /* OP_SYS */
            if ((uint32_t)d->imm > 2) {   /* also catches negative codes */
                PyErr_Format(PyExc_RuntimeError, "illegal system call %d", (int)d->imm);
                goto out;
            }
            cnt[S_SYS]++;
            if (d->imm == 0) {
                halted = 1;
            } else if (d->imm == 1) {
                SYNC_CYCLES();
                if (call_ll(on_print, R[d->b], NULL) < 0) goto out;
            } else if (d->imm == 2 && keys && PyObject_Length(keys) == 0) {
                cycles += n - done;       /* wait: idle, the rest of the budget passes */
                done = n;
                waiting = 1;
                goto idle;
            }
            break;
        }
        pc = npc;
        cycles++;
        done++;
        skip = 0;
        if (check_time && !(done & 1023)) {
            PyObject *t = PyObject_CallFunctionObjArgs(perf_counter, NULL);
            if (!t) goto out;
            double now = PyFloat_AsDouble(t);
            Py_DECREF(t);
            if (now > deadline) break;
        }
    }
idle:
    failed = 0;

out:
    if (loaded) {
#if PY_VERSION_HEX >= 0x030C0000
        PyObject *exc = PyErr_GetRaisedException();
#else
        PyObject *et, *ev, *tb;
        PyErr_Fetch(&et, &ev, &tb);
#endif
        memcpy((int64_t *)bregs.buf, R, sizeof R);
        memcpy((int64_t *)bcnt.buf, cnt, sizeof cnt);
        int bad = set_ll(cpu, "pc", pc) < 0 || set_ll(cpu, "cycles", cycles) < 0 ||
                  set_bool(cpu, "halted", halted) < 0 ||
                  set_ll(bus, "ram_reads", ram_reads) < 0 ||
                  set_ll(bus, "ram_writes", ram_writes) < 0 ||
                  (cstale && set_bool(bus, "ccache_stale", 0) < 0) ||
                  (wrote && !pystale && set_bool(bus, "pycache_stale", 1) < 0) ||
                  (screen && set_ll(screen, "writes", scr_writes) < 0) ||
                  (keys && set_ll(bus, "mmio_ops", mmio) < 0) ||
                  set_bool(cpu, "hit_break", hit) < 0 || set_bool(cpu, "waiting", waiting) < 0 ||
                  (done && set_bool(cpu, "skip_break", skip) < 0);
#if PY_VERSION_HEX >= 0x030C0000
        if (exc) PyErr_SetRaisedException(exc);
#else
        if (et) PyErr_Restore(et, ev, tb);
#endif
        if (bad && !failed) failed = 1;
    }
    release(&bregs); release(&bcnt); release(&bram); release(&btouch);
    release(&bcache); release(&bpix); release(&bdirty); release(&bbrk);
    Py_XDECREF(screen); Py_XDECREF(on_print); Py_XDECREF(keys); Py_XDECREF(read_io); Py_XDECREF(write_io);
    if (failed) return NULL;
    return PyLong_FromLongLong(done);
}

/* ---------------------------------------------------------- module */

static PyObject *setup(PyObject *Py_UNUSED(mod), PyObject *args) {
    PyObject *fault, *clock;
    if (!PyArg_ParseTuple(args, "OO", &fault, &clock)) return NULL;
    Py_INCREF(fault);
    Py_INCREF(clock);
    Py_XDECREF(BusFault);
    Py_XDECREF(perf_counter);
    BusFault = fault;
    perf_counter = clock;
    Py_RETURN_NONE;
}

static PyObject *py_decode(PyObject *Py_UNUSED(mod), PyObject *arg) {
    long long w = PyLong_AsLongLong(arg);
    if (w == -1 && PyErr_Occurred()) return NULL;
    Dec d;
    if (decode(wrap(w), &d) < 0) return NULL;
    return Py_BuildValue("(iiiiiiiiii)", d.op, d.a, d.b, d.c,
                         d.fidx == 255 ? -1 : d.fidx, d.funct, d.imm, d.cond, d.boff, d.joff);
}

/* rgb(pix, start, count, levels) -> bytes: pixels start..start+count-1 as r,g,b
   bytes. A pixel's low 15 trits are three 5-trit channels (-121..+121, red lowest);
   levels[channel + 121] is the 8-bit brightness. */
static PyObject *py_rgb(PyObject *Py_UNUSED(mod), PyObject *args) {
    PyObject *pixobj;
    Py_ssize_t start, count;
    Py_buffer pix = {0}, lev = {0};
    if (!PyArg_ParseTuple(args, "Onny*", &pixobj, &start, &count, &lev)) return NULL;
    PyObject *out = NULL;
    if (PyObject_GetBuffer(pixobj, &pix, PyBUF_FORMAT) < 0) goto done;
    if (pix.itemsize != 4) {
        PyErr_SetString(PyExc_TypeError, "pix must be array('i')");
        goto done;
    }
    if (lev.len < 243 || start < 0 || count < 0 || (start + count) * 4 > pix.len) {
        PyErr_SetString(PyExc_ValueError, "rgb: range outside the screen");
        goto done;
    }
    out = PyBytes_FromStringAndSize(NULL, count * 3);
    if (!out) goto done;
    const int32_t *p = (const int32_t *)pix.buf + start;
    const uint8_t *L = (const uint8_t *)lev.buf;
    uint8_t *o = (uint8_t *)PyBytes_AS_STRING(out);
    for (Py_ssize_t i = 0; i < count; i++) {
        int64_t v = p[i];
        int64_t r = brem(v, 5); v = (v - r) / 243;
        int64_t g = brem(v, 5); v = (v - g) / 243;
        int64_t b = brem(v, 5);
        o[0] = L[r + 121];
        o[1] = L[g + 121];
        o[2] = L[b + 121];
        o += 3;
    }
done:
    if (pix.obj) PyBuffer_Release(&pix);
    PyBuffer_Release(&lev);
    return out;
}

static PyMethodDef methods[] = {
    {"run", run, METH_VARARGS, "run(cpu, bus, n, deadline) -> instructions executed"},
    {"setup", setup, METH_VARARGS, "setup(BusFault, perf_counter)"},
    {"rgb", py_rgb, METH_VARARGS, "rgb(pix, start, count, levels) -> RGB bytes"},
    {"decode", py_decode, METH_O, "decode(word) -> the tuple trisc.decode_fast gives"},
    {NULL, NULL, 0, NULL}};

static struct PyModuleDef moddef = {PyModuleDef_HEAD_INIT, "_trisc_fast",
                                    "C inner loop for the TRISC CPU.", -1, methods,
                                    NULL, NULL, NULL, NULL};

PyMODINIT_FUNC PyInit__trisc_fast(void) {
    PyObject *m = PyModule_Create(&moddef);
    if (!m) return NULL;
    if (PyModule_AddIntConstant(m, "VERSION", 5) < 0 ||
        PyModule_AddIntConstant(m, "DEC_SIZE", (long)sizeof(Dec)) < 0) {
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
