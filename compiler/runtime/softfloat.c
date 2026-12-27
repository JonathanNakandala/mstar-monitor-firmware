/* Floating point in software, written for this project from IEEE 754 and from the observed results of the firmware's own
 * routines. Plain integer C: one generic implementation over a
 * format descriptor serves float and double (a value is the raw bits: float one word, double two words, low word first, which is
 * also the ABI of u32 and u64 arguments). Rounding is to nearest even; denormals are supported; the exception flags and the
 * rounding mode do not exist. Compiled to IR by runtime/gen_rt_fp.py and spliced into aeon_rt.ll between the markers there.
 * Rules for this file: no float types, no division operator, no builtins that become libcalls (clz is written out), no i64 divide. */
typedef unsigned int u32;
typedef int s32;
typedef unsigned long long u64;
typedef long long s64;

/* mantissa bits, exponent bits, bias, all-ones exponent, the bit the stock routines OR into every NaN they return (it is
 * bit 20 for float, not the IEEE quiet bit 22, so a stock "quiet" float NaN keeps bit 22 as it was; double uses bit 51) */
typedef struct { int M; int EB; int bias; int emax; int Q; } Fmt;
static const Fmt FS = {23, 8, 127, 255, 20};
static const Fmt FD = {52, 11, 1023, 2047, 51};

enum { ZERO, NUM, INF, NAN_ };
typedef struct { int cls; int sign; int e; u64 m; u64 pay; } U;   /* value = m * 2^(e-63), bit 63 of m set; pay = NaN fraction */

static int clz64(u64 x) {
  int n = 0;
  if (!(x >> 32)) { n += 32; x <<= 32; }
  if (!(x >> 48)) { n += 16; x <<= 16; }
  if (!(x >> 56)) { n += 8; x <<= 8; }
  if (!(x >> 60)) { n += 4; x <<= 4; }
  if (!(x >> 62)) { n += 2; x <<= 2; }
  if (!(x >> 63)) { n += 1; }
  return n;
}

static void unpack(const Fmt *f, u64 x, U *u) {
  u64 frac = x & (((u64)1 << f->M) - 1);
  int ex = (int)((x >> f->M) & (u64)f->emax);
  u->sign = (int)((x >> (f->M + f->EB)) & 1);
  u->pay = 0;
  u->m = 0;
  u->e = 0;
  if (ex == f->emax) {
    u->cls = frac ? NAN_ : INF;
    u->pay = frac;
  } else if (ex == 0) {
    if (!frac) { u->cls = ZERO; return; }
    int s = clz64(frac);
    u->cls = NUM;
    u->m = frac << s;
    u->e = 64 - s - f->bias - f->M;
  } else {
    u->cls = NUM;
    u->m = (frac | ((u64)1 << f->M)) << (63 - f->M);
    u->e = ex - f->bias;
  }
}

static u64 pack_inf(const Fmt *f, int sign) { return ((u64)sign << (f->M + f->EB)) | ((u64)f->emax << f->M); }
static u64 pack_zero(const Fmt *f, int sign) { return (u64)sign << (f->M + f->EB); }

/* value = m * 2^(e-63) with bit 63 of m set (bit 0 may carry a sticky bit); round to nearest even and pack */
static u64 round_pack(const Fmt *f, int sign, int e, u64 m) {
  int biased = e + f->bias;
  int s = 63 - f->M;                      /* bits below the mantissa */
  if (biased < 1) s += 1 - biased;        /* denormal: shift further */
  u64 q;
  if (biased >= f->emax) return pack_inf(f, sign);
  if (s > 64) {
    q = 0;
  } else if (s == 64) {
    q = (m > ((u64)1 << 63)) ? 1 : 0;
  } else {
    q = m >> s;
    u64 rem = m & (((u64)1 << s) - 1);
    u64 half = (u64)1 << (s - 1);
    if (rem > half || (rem == half && (q & 1))) q++;
  }
  if (biased >= 1) q += (u64)(biased - 1) << f->M;
  if (q >= ((u64)f->emax << f->M)) return pack_inf(f, sign);
  return ((u64)sign << (f->M + f->EB)) | q;
}

static u64 quiet(const Fmt *f) { return (u64)1 << f->Q; }
static u64 nan_bits(const Fmt *f, int sign, u64 pay) { return pack_inf(f, sign) | pay | quiet(f); }
static u64 default_nan(const Fmt *f) { return nan_bits(f, 0, 0); }

static u64 repack(const Fmt *f, const U *u) {   /* a number or zero back to bits */
  if (u->cls == ZERO) return pack_zero(f, u->sign);
  return round_pack(f, u->sign, u->e, u->m);
}

/* ---- add and subtract ------------------------------------------------------------------------------------------------------ */
static u64 addsub(const Fmt *f, u64 a, u64 b, int negb) {
  U x, y;
  unpack(f, a, &x);
  unpack(f, b, &y);
  y.sign ^= negb;
  if (x.cls == NAN_) return nan_bits(f, x.sign, x.pay);
  if (y.cls == NAN_) return nan_bits(f, y.sign, y.pay);
  if (x.cls == INF) {
    if (y.cls == INF && x.sign != y.sign) return default_nan(f);
    return pack_inf(f, x.sign);
  }
  if (y.cls == INF) return pack_inf(f, y.sign);
  if (x.cls == ZERO && y.cls == ZERO) return pack_zero(f, x.sign & y.sign);
  if (x.cls == ZERO) return repack(f, &y);
  if (y.cls == ZERO) return repack(f, &x);
  if (x.e < y.e || (x.e == y.e && x.m < y.m)) { U t = x; x = y; y = t; }   /* |x| >= |y| */
  int d = x.e - y.e;
  u64 mb;
  if (d == 0) mb = y.m;
  else if (d >= 64) mb = 1;
  else mb = (y.m >> d) | ((y.m & (((u64)1 << d) - 1)) != 0);
  int e = x.e;
  u64 m;
  if (x.sign == y.sign) {
    m = x.m + mb;
    if (m < x.m) { m = (m >> 1) | ((u64)1 << 63) | (m & 1); e++; }
  } else {
    m = x.m - mb;
    if (m == 0) return pack_zero(f, 0);
    int s = clz64(m);
    m <<= s;
    e -= s;
  }
  return round_pack(f, x.sign, e, m);
}

/* ---- multiply: 64x64 -> 128 on 32-bit limbs ------------------------------------------------------------------------------- */
static void mul128(u64 a, u64 b, u64 *hi, u64 *lo) {
  u64 a0 = a & 0xFFFFFFFFu, a1 = a >> 32, b0 = b & 0xFFFFFFFFu, b1 = b >> 32;
  u64 p00 = a0 * b0, p01 = a0 * b1, p10 = a1 * b0, p11 = a1 * b1;
  u64 mid = (p00 >> 32) + (p01 & 0xFFFFFFFFu) + (p10 & 0xFFFFFFFFu);
  *lo = (p00 & 0xFFFFFFFFu) | (mid << 32);
  *hi = p11 + (p01 >> 32) + (p10 >> 32) + (mid >> 32);
}

static u64 mul(const Fmt *f, u64 a, u64 b) {
  U x, y;
  unpack(f, a, &x);
  unpack(f, b, &y);
  int sign = x.sign ^ y.sign;
  if (x.cls == NAN_) return nan_bits(f, sign, x.pay);   /* stock: the sign of a NaN product is the product sign */
  if (y.cls == NAN_) return nan_bits(f, sign, y.pay);
  if (x.cls == INF || y.cls == INF) {
    if (x.cls == ZERO || y.cls == ZERO) return default_nan(f);
    return pack_inf(f, sign);
  }
  if (x.cls == ZERO || y.cls == ZERO) return pack_zero(f, sign);
  u64 hi, lo;
  mul128(x.m, y.m, &hi, &lo);
  int e = x.e + y.e + 1;                  /* hi has bit 63 or bit 62 set */
  if (!(hi >> 63)) {
    hi = (hi << 1) | (lo >> 63);
    lo <<= 1;
    e--;
  }
  return round_pack(f, sign, e, hi | (lo != 0));
}

/* ---- divide: 63 quotient bits by restoring division ------------------------------------------------------------------------ */
static u64 divide(const Fmt *f, u64 a, u64 b) {
  U x, y;
  unpack(f, a, &x);
  unpack(f, b, &y);
  int sign = x.sign ^ y.sign;
  if (x.cls == NAN_) return nan_bits(f, x.sign, x.pay);
  if (y.cls == NAN_) return nan_bits(f, y.sign, y.pay);
  if (x.cls == INF) {
    if (y.cls == INF) return default_nan(f);
    return pack_inf(f, sign);
  }
  if (y.cls == INF) return pack_zero(f, sign);
  if (y.cls == ZERO) {
    if (x.cls == ZERO) return default_nan(f);
    return pack_inf(f, sign);
  }
  if (x.cls == ZERO) return pack_zero(f, sign);
  u64 r = x.m >> 1, d = y.m >> 1, q = 0;
  for (int i = 0; i < 63; i++) {
    q <<= 1;
    if (r >= d) { q |= 1; r -= d; }
    r <<= 1;
  }
  int e = x.e - y.e;
  /* q = ratio * 2^62, the ratio in (0.5, 2) */
  if (q >> 62) q <<= 1;
  else { q <<= 2; e--; }
  return round_pack(f, sign, e, q | (r != 0));
}

/* ---- compare: 2 = unordered, else -1, 0, 1 ----------------------------------------------------------------------------------- */
static int cmp(const Fmt *f, u64 a, u64 b) {
  u64 mask = ((u64)1 << (f->M + f->EB)) - 1;
  u64 sbit = (u64)1 << (f->M + f->EB);
  u64 ma = a & mask, mb = b & mask;
  u64 inf = (u64)f->emax << f->M;
  if (ma > inf || mb > inf) return 2;
  int sa = (a & sbit) != 0, sb = (b & sbit) != 0;
  if (ma == 0 && mb == 0) return 0;
  if (sa != sb) return sa ? -1 : 1;
  if (ma == mb) return 0;
  int lt = ma < mb;
  return (lt != sa) ? -1 : 1;
}

/* ---- conversions ---------------------------------------------------------------------------------------------------------- */
static u64 from_u64(const Fmt *f, int sign, u64 v) {
  if (!v) return pack_zero(f, 0);
  int s = clz64(v);
  return round_pack(f, sign, 63 - s, v << s);
}

/* truncate toward zero; *ovf set when the magnitude does not fit `bits` (value) bits; returns the magnitude */
static u64 to_mag(const Fmt *f, u64 x, int *sign, int *ovf, int *nan, int bits) {
  U u;
  unpack(f, x, &u);
  *sign = u.sign;
  *ovf = 0;
  *nan = u.cls == NAN_;
  if (u.cls == NAN_ || u.cls == INF) { *ovf = 1; return 0; }
  if (u.cls == ZERO || u.e < 0) return 0;
  if (u.e >= bits) { *ovf = 1; return 0; }
  return u.m >> (63 - u.e);
}

static u64 ext(const Fmt *from, const Fmt *to, u64 x) {
  U u;
  unpack(from, x, &u);
  if (u.cls == NAN_) return nan_bits(to, u.sign, (u.pay << 30) & (((u64)1 << to->M) - 1));
  if (u.cls == INF) return pack_inf(to, u.sign);
  if (u.cls == ZERO) return pack_zero(to, u.sign);
  return round_pack(to, u.sign, u.e, u.m);
}
static u64 trunc_(const Fmt *from, const Fmt *to, u64 x) {
  U u;
  unpack(from, x, &u);
  if (u.cls == NAN_) return nan_bits(to, u.sign, ((u.pay >> 30) | ((u.pay & 0x3FFFFFFFu) != 0)) & (((u64)1 << to->M) - 1));
  if (u.cls == INF) return pack_inf(to, u.sign);
  if (u.cls == ZERO) return pack_zero(to, u.sign);
  return round_pack(to, u.sign, u.e, u.m);
}

/* ---- exported routines (libgcc names) ------------------------------------------------------------------------------------------ */
u32 __addsf3(u32 a, u32 b) { return (u32)addsub(&FS, a, b, 0); }
u32 __subsf3(u32 a, u32 b) { return (u32)addsub(&FS, a, b, 1); }
u32 __mulsf3(u32 a, u32 b) { return (u32)mul(&FS, a, b); }
u32 __divsf3(u32 a, u32 b) { return (u32)divide(&FS, a, b); }
u64 __adddf3(u64 a, u64 b) { return addsub(&FD, a, b, 0); }
u64 __subdf3(u64 a, u64 b) { return addsub(&FD, a, b, 1); }
u64 __muldf3(u64 a, u64 b) { return mul(&FD, a, b); }
u64 __divdf3(u64 a, u64 b) { return divide(&FD, a, b); }

/* unordered results follow the libgcc convention the code generator expects: a "true" test must fail on NaN */
int __eqsf2(u32 a, u32 b) { int c = cmp(&FS, a, b); return c == 0 ? 0 : (c == 2 ? 1 : c); }
int __nesf2(u32 a, u32 b) { int c = cmp(&FS, a, b); return c == 0 ? 0 : (c == 2 ? 1 : c); }
int __ltsf2(u32 a, u32 b) { int c = cmp(&FS, a, b); return c == 2 ? 1 : c; }
int __lesf2(u32 a, u32 b) { int c = cmp(&FS, a, b); return c == 2 ? 1 : c; }
int __gtsf2(u32 a, u32 b) { int c = cmp(&FS, a, b); return c == 2 ? -1 : c; }
int __gesf2(u32 a, u32 b) { int c = cmp(&FS, a, b); return c == 2 ? -1 : c; }
int __cmpsf2(u32 a, u32 b) { int c = cmp(&FS, a, b); return c == 2 ? 1 : c; }
int __unordsf2(u32 a, u32 b) { return cmp(&FS, a, b) == 2; }
int __eqdf2(u64 a, u64 b) { int c = cmp(&FD, a, b); return c == 0 ? 0 : (c == 2 ? 1 : c); }
int __nedf2(u64 a, u64 b) { int c = cmp(&FD, a, b); return c == 0 ? 0 : (c == 2 ? 1 : c); }
int __ltdf2(u64 a, u64 b) { int c = cmp(&FD, a, b); return c == 2 ? 1 : c; }
int __ledf2(u64 a, u64 b) { int c = cmp(&FD, a, b); return c == 2 ? 1 : c; }
int __gtdf2(u64 a, u64 b) { int c = cmp(&FD, a, b); return c == 2 ? -1 : c; }
int __gedf2(u64 a, u64 b) { int c = cmp(&FD, a, b); return c == 2 ? -1 : c; }
int __cmpdf2(u64 a, u64 b) { int c = cmp(&FD, a, b); return c == 2 ? 1 : c; }
int __unorddf2(u64 a, u64 b) { return cmp(&FD, a, b) == 2; }

u32 __floatsisf(s32 v) { return (u32)from_u64(&FS, v < 0, v < 0 ? (u64)(u32)(0u - (u32)v) : (u64)(u32)v); }
/* stock quirk (matched): a value of 2^31 or more loses its lowest bit before rounding, so a round-to-nearest decision that rests on
 * that bit goes the other way (0xE21CE681 gives 0x4F621CE6 where IEEE gives ...E7) */
u32 __floatunsisf(u32 v) { return (u32)from_u64(&FS, 0, (v >> 31) ? (v & ~1u) : v); }
u32 __floatdisf(s64 v) { return (u32)from_u64(&FS, v < 0, v < 0 ? 0ull - (u64)v : (u64)v); }
u32 __floatundisf(u64 v) { return (u32)from_u64(&FS, 0, v); }
u64 __floatsidf(s32 v) { return from_u64(&FD, v < 0, v < 0 ? (u64)(u32)(0u - (u32)v) : (u64)(u32)v); }
u64 __floatunsidf(u32 v) { return from_u64(&FD, 0, v); }
u64 __floatdidf(s64 v) { return from_u64(&FD, v < 0, v < 0 ? 0ull - (u64)v : (u64)v); }
u64 __floatundidf(u64 v) { return from_u64(&FD, 0, v); }

/* Conversions to integers truncate toward zero and saturate; NaN gives 0. Findings from the stock routines (matched): a negative value
 * converted to an UNSIGNED type is not clamped to 0: the 32-bit forms return the signed result as a word (-1.5 gives 0xFFFFFFFF, below
 * -2^31 gives 0x80000000); the 64-bit forms return the high word as -(m >> 32) and the low word as -m, each saturating at 0x80000000
 * (-2^32 gives 0xFFFFFFFF80000000), where m is the magnitude. C leaves all of this undefined. */
static s32 fix32(const Fmt *f, u64 x) {
  int sg, ovf, nan;
  u64 m = to_mag(f, x, &sg, &ovf, &nan, 31);
  if (nan) return 0;
  if (ovf) return sg ? (s32)0x80000000 : 0x7FFFFFFF;
  return sg ? -(s32)m : (s32)m;
}
static u32 fixu32(const Fmt *f, u64 x) {
  int sg, ovf, nan;
  u64 m = to_mag(f, x, &sg, &ovf, &nan, 32);
  if (nan) return 0;
  if (sg) return (u32)fix32(f, x);
  if (ovf) return 0xFFFFFFFFu;
  return (u32)m;
}
static s64 fix64(const Fmt *f, u64 x) {
  int sg, ovf, nan;
  u64 m = to_mag(f, x, &sg, &ovf, &nan, 63);
  if (nan) return 0;
  if (ovf) return sg ? (s64)0x8000000000000000ull : 0x7FFFFFFFFFFFFFFFll;
  return sg ? -(s64)m : (s64)m;
}
static u64 fixu64(const Fmt *f, u64 x) {
  int sg, ovf, nan;
  u64 m = to_mag(f, x, &sg, &ovf, &nan, 64);
  if (nan) return 0;
  if (!sg) return ovf ? 0xFFFFFFFFFFFFFFFFull : m;
  if (ovf) return 0x8000000080000000ull;
  u64 h = m >> 32;
  u32 hi = h > 0x80000000u ? 0x80000000u : (u32)(0u - (u32)h);
  u32 lo = m >= 0x80000000u ? 0x80000000u : (u32)(0u - (u32)m);
  return ((u64)hi << 32) | lo;
}
s32 __fixsfsi(u32 a) { return fix32(&FS, a); }
u32 __fixunssfsi(u32 a) { return fixu32(&FS, a); }
s64 __fixsfdi(u32 a) { return fix64(&FS, a); }
u64 __fixunssfdi(u32 a) { return fixu64(&FS, a); }
s32 __fixdfsi(u64 a) { return fix32(&FD, a); }
u32 __fixunsdfsi(u64 a) { return fixu32(&FD, a); }
s64 __fixdfdi(u64 a) { return fix64(&FD, a); }
u64 __fixunsdfdi(u64 a) { return fixu64(&FD, a); }

u64 __extendsfdf2(u32 a) { return ext(&FS, &FD, a); }
u32 __truncdfsf2(u64 a) { return (u32)trunc_(&FD, &FS, a); }

/* negation goes through unpack and pack in the stock routine: a NaN keeps its payload, flips its sign and gets the NaN bit */
static u64 neg(const Fmt *f, u64 a) {
  u64 sbit = (u64)1 << (f->M + f->EB);
  if ((a & (sbit - 1)) > ((u64)f->emax << f->M)) return (a ^ sbit) | quiet(f);
  return a ^ sbit;
}
u32 __negsf2(u32 a) { return (u32)neg(&FS, a); }
u64 __negdf2(u64 a) { return neg(&FD, a); }
