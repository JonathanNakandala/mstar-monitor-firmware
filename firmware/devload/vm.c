/* RV32IM interpreter with a two-region address space. Guest memory is little endian, assembled byte by byte, so the
 * same source runs on the big-endian AEON and on the host. */
#include "devload.h"

/* Where `size` bytes at guest `addr` live, or null. Code is read only. */
static uint8_t *at(struct dl_vm *v, uint32_t addr, uint32_t size, uint32_t store) {
    if (addr >= DL_RAM_BASE && addr - DL_RAM_BASE <= DL_RAM_BYTES - size)
        return v->ram + (addr - DL_RAM_BASE);
    if (!store && v->code_len >= size && addr <= v->code_len - size)
        return (uint8_t *)v->code + addr;
    return 0;
}

static uint32_t upper_half_of_product(uint32_t a, uint32_t b) {
    const uint32_t al = a & 0xffffu, ah = a >> 16, bl = b & 0xffffu, bh = b >> 16;
    const uint32_t mid = ah * bl + ((al * bl) >> 16);
    const uint32_t cross = al * bh + (mid & 0xffffu);
    return ah * bh + (mid >> 16) + (cross >> 16);
}

static uint32_t muldiv(uint32_t f3, uint32_t a, uint32_t b) {
    const uint32_t overflow = a == 0x80000000u && b == 0xffffffffu;
    switch (f3) {
    case 0: return a * b;
    case 1: return upper_half_of_product(a, b) - ((int32_t)a < 0 ? b : 0) - ((int32_t)b < 0 ? a : 0);
    case 2: return upper_half_of_product(a, b) - ((int32_t)a < 0 ? b : 0);
    case 3: return upper_half_of_product(a, b);
    case 4: return !b ? 0xffffffffu : overflow ? a : (uint32_t)((int32_t)a / (int32_t)b);
    case 5: return !b ? 0xffffffffu : a / b;
    case 6: return !b ? a : overflow ? 0 : (uint32_t)((int32_t)a % (int32_t)b);
    default: return !b ? a : a % b;
    }
}

static uint32_t alu(uint32_t f3, uint32_t alt, uint32_t a, uint32_t b) {
    switch (f3) {
    case 0: return alt ? a - b : a + b;
    case 1: return a << (b & 31u);
    case 2: return (int32_t)a < (int32_t)b;
    case 3: return a < b;
    case 4: return a ^ b;
    case 5: return alt ? (uint32_t)((int32_t)a >> (b & 31u)) : a >> (b & 31u);
    case 6: return a | b;
    default: return a & b;
    }
}

static uint32_t branch_taken(uint32_t f3, uint32_t a, uint32_t b, uint32_t *bad) {
    switch (f3) {
    case 0: return a == b;
    case 1: return a != b;
    case 4: return (int32_t)a < (int32_t)b;
    case 5: return (int32_t)a >= (int32_t)b;
    case 6: return a < b;
    case 7: return a >= b;
    default: *bad = 1; return 0;
    }
}

static uint32_t host_call(struct dl *d, uint32_t *x) {
    switch (x[17]) { /* a7 */
    case DL_H_TICK:
        x[10] = dl_host_tick();
        return DL_OK;
    case DL_H_LOG:
        d->log[d->log_count++ % DL_LOG] = x[10];
        return DL_OK;
    case DL_H_PEEK: {
        uint32_t value = 0;
        x[11] = dl_host_peek(x[10], &value);
        x[10] = value;
        return DL_OK;
    }
    default:
        return DL_BAD_CALL;
    }
}

/* Runs the loaded function from offset 0 with a0, a1. Everything it may touch is reset first. */
uint32_t dl_vm_run(struct dl *d, uint32_t a0, uint32_t a1, uint32_t budget, uint32_t *result) {
    struct dl_vm *v = &d->vm;
    uint32_t *x = v->x, pc = 0;
    v->code = d->code;
    v->code_len = d->expected_len;
    for (uint32_t i = 0; i < 32; i++)
        x[i] = 0;
    for (uint32_t i = 0; i < DL_RAM_BYTES; i++)
        v->ram[i] = 0;
    x[1] = DL_DONE;
    x[2] = DL_RAM_BASE + DL_RAM_BYTES;
    x[10] = a0;
    x[11] = a1;

    for (uint32_t fuel = budget; fuel; fuel--) {
        if (pc == DL_DONE) {
            *result = x[10];
            return DL_OK;
        }
        if (pc & 3u)
            return DL_MISALIGNED;
        if (v->code_len < 4u || pc > v->code_len - 4u)
            return DL_BAD_ADDR;
        const uint8_t *p = v->code + pc;
        const uint32_t in = p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
        const uint32_t op = in & 0x7fu, rd = (in >> 7) & 31u, f3 = (in >> 12) & 7u, f7 = in >> 25;
        const uint32_t a = x[(in >> 15) & 31u], b = x[(in >> 20) & 31u];
        const uint32_t imm_i = (uint32_t)((int32_t)in >> 20);
        uint32_t next = pc + 4u, value = 0, writes = 1;

        switch (op) {
        case 0x37: value = in & 0xfffff000u; break;
        case 0x17: value = pc + (in & 0xfffff000u); break;
        case 0x6f: {
            uint32_t off = (((in >> 31) & 1u) << 20) | (((in >> 12) & 0xffu) << 12) | (((in >> 20) & 1u) << 11) |
                           (((in >> 21) & 0x3ffu) << 1);
            if (in >> 31)
                off |= 0xffe00000u;
            value = next;
            next = pc + off;
            break;
        }
        case 0x67:
            if (f3)
                return DL_BAD_INSN;
            value = next;
            next = (a + imm_i) & ~1u;
            break;
        case 0x63: {
            uint32_t bad = 0;
            uint32_t off = (((in >> 7) & 1u) << 11) | (((in >> 25) & 0x3fu) << 5) | (((in >> 8) & 0xfu) << 1);
            if (in >> 31)
                off |= 0xfffff000u;
            if (branch_taken(f3, a, b, &bad))
                next = pc + off;
            if (bad)
                return DL_BAD_INSN;
            writes = 0;
            break;
        }
        case 0x03: {
            const uint32_t size = 1u << (f3 & 3u), addr = a + imm_i;
            if ((f3 & 3u) == 3u || f3 == 6u)
                return DL_BAD_INSN;
            if (addr & (size - 1u))
                return DL_MISALIGNED;
            const uint8_t *m = at(v, addr, size, 0);
            if (!m)
                return DL_BAD_ADDR;
            for (uint32_t i = 0; i < size; i++)
                value |= (uint32_t)m[i] << (8u * i);
            if (f3 < 2u)
                value = (uint32_t)((int32_t)(value << (32u - 8u * size)) >> (32u - 8u * size));
            break;
        }
        case 0x23: {
            uint32_t off = (f7 << 5) | rd;
            if (in >> 31)
                off |= 0xfffff000u;
            const uint32_t size = 1u << f3, addr = a + off;
            if (f3 > 2u)
                return DL_BAD_INSN;
            if (addr & (size - 1u))
                return DL_MISALIGNED;
            uint8_t *m = at(v, addr, size, 1);
            if (!m)
                return DL_BAD_ADDR;
            for (uint32_t i = 0; i < size; i++)
                m[i] = (uint8_t)(b >> (8u * i));
            writes = 0;
            break;
        }
        case 0x13:
            if ((f3 == 1u && f7) || (f3 == 5u && (f7 & ~0x20u)))
                return DL_BAD_INSN;
            value = alu(f3, f3 == 5u && f7, a, imm_i);
            break;
        case 0x33:
            if (f7 == 1u)
                value = muldiv(f3, a, b);
            else if (!f7 || (f7 == 0x20u && (f3 == 0u || f3 == 5u)))
                value = alu(f3, f7, a, b);
            else
                return DL_BAD_INSN;
            break;
        case 0x0f: writes = 0; break; /* fence */
        case 0x73: {
            if (in != 0x73u)
                return DL_BAD_INSN;
            const uint32_t status = host_call(d, x);
            if (status != DL_OK)
                return status;
            writes = 0;
            break;
        }
        default:
            return DL_BAD_INSN;
        }
        if (writes && rd)
            x[rd] = value;
        pc = next;
    }
    return DL_OUT_OF_FUEL;
}
