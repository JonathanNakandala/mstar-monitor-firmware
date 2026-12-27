/* LG 27GL850-B, firmware V3.3: look for messages on every input, not only on the one on the screen. */
void poll_channel(int channel); /* stock: answers a message that waits on this channel */

/* Called in place of a stock function that returns 4. */
int poll_all_inputs(void) {
    for (int channel = 0; channel < 3; channel++)
        poll_channel(channel); /* 0 DisplayPort, 1 HDMI 1, 2 HDMI 2 */
    return 4;                  /* stock polls this one next */
}
