#include <stdio.h>
int main(void) {
    printf("before");
    *(volatile int *)0xa0123400 = 1; /* no such device */
    return 0;
}
