; The "original" of this example: written by hand for it, not taken from any firmware.
; It follows the calling rules of the other compiler (see README.md), which SDCC does not share:
;
;   step_towards(target in R7, current in R5) -> R7
;
; Moves the light one step from `current` towards `target`. The step is in the made-up register 0x8010, the new
; level goes to 0x8011. When the target is reached it calls `arrived`, with the level in R7.

        .module original
        .area   CSEG (ABS,CODE)

        .org    0x0100
_step_towards::
        mov     dptr,#0x8010
        movx    a,@dptr
        mov     r6,a            ; r6 = step
        clr     c
        mov     a,r7
        subb    a,r5            ; target - current
        jc      down
        mov     r4,a            ; r4 = distance left
        clr     c
        subb    a,r6
        jc      arrive          ; closer than one step
        jz      arrive
        mov     a,r5
        add     a,r6
        sjmp    store
down:
        clr     c
        mov     a,r5
        subb    a,r7
        mov     r4,a
        clr     c
        subb    a,r6
        jc      arrive
        jz      arrive
        mov     a,r5
        clr     c
        subb    a,r6
store:
        mov     r7,a
        mov     dptr,#0x8011
        movx    @dptr,a
        ret
arrive:
        mov     a,r7
        mov     dptr,#0x8011
        movx    @dptr,a
        lcall   _arrived
        ret

        .org    0x0180
_arrived::                      ; counts arrivals at 0x8012
        mov     dptr,#0x8012
        movx    a,@dptr
        inc     a
        movx    @dptr,a
        ret
