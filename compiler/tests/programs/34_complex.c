#include "m.h"
static NI double cabs2(double _Complex z) { return __real__ z * __real__ z + __imag__ z * __imag__ z; }
void test(void) { double _Complex a = 3.0 + 4.0i, b = 1.0 - 2.0i; double _Complex c = a * b; emitd(cabs2(a)); emitd(__real__ c); emitd(__imag__ c); }
