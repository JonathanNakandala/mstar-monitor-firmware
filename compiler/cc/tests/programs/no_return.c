#include <stdio.h>
/* No return statement: C says that the program then ends with 0. */
int main(void)
{
    printf("%d %d\n", __STDC_HOSTED__, 1234567);
}
