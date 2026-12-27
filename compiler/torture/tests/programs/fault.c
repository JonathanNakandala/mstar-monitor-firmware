/* Ours. Reads an address where the emulator board has nothing. */
int main(void) { return *(volatile int *)0xA0001000; }
