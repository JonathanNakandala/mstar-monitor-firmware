/* The average of n readings, or 0 when there are none. */
unsigned average(const unsigned short *values, unsigned n) {
    unsigned sum = 0;
    for (unsigned i = 0; i < n; i++)
        sum += values[i];
    return n ? sum / n : 0;
}
