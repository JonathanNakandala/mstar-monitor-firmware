/* Ours. The option below comes after the level, so it wins.
   { dg-options "-O2" } */
#ifdef __OPTIMIZE__
int main(void) { return 0; }
#else
int main(void) { return 1; }
#endif
