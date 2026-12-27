#include "m.h"
static volatile u32 cell;
void test(void) { u32 old; cell = V(5); old = __sync_fetch_and_add(&cell, 3); emit(old); emit(cell); emit(__sync_bool_compare_and_swap(&cell, 8, 20)); emit(cell); }
