/* unsigned int to float, rounded to nearest with ties to even, for boards whose data says `"soft_float": "ieee"`.
 *
 * __floatunsisf of softfloat.c copies a rounding quirk of the firmware routine it was compared with. Link this file with
 * --wrap=__floatunsisf to replace it. A double holds every 32-bit integer exactly, so this rounds once. */
unsigned long long __floatunsidf(unsigned v);
unsigned __truncdfsf2(unsigned long long v);

unsigned __wrap___floatunsisf(unsigned v) { return __truncdfsf2(__floatunsidf(v)); }
