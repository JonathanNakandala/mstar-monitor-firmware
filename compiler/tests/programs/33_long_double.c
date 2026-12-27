#include "m.h"
static NI long double scale(long double a, long double b) { return a * b + 0.5L; }
void test(void) { long double x = scale(V(3), 1.25L); emitd((double)x); emit((u32)(x > 4.0L)); emit(sizeof(long double)); }
