/* Test only: a question that arrives on one input while another is on the screen. */
#include <stdint.h>

#define BYTE(address) (*(volatile uint8_t *)(address))

int answer_message(void); /* stock */

unsigned test(int asked_on, int shown) {
    volatile uint8_t *settings = *(volatile uint8_t **)0x3c41b0;

    settings[0xe4] = 0;
    settings[0xe5] = shown;
    BYTE(0x4c19d0) = asked_on;
    BYTE(0x4ec618) = 0x82; /* the message "get 60" */
    BYTE(0x4ec619) = 0x01;
    BYTE(0x4ec61a) = 0x60;
    answer_message();
    return BYTE(0x4ec620);
}
