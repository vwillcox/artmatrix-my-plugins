# ruff: noqa: F821
# the assembler's registers, labels and instructions aren't python names

import micropython
from array import array

# the mandelbrot sum itself, in the board's floating point hardware, which
# python's numbers can't reach directly. a step of it is around ten times
# quicker than doing it in whole numbers in viper
#
# render(frame, job, CONSTANTS) works along the frame from job[AT] until it has
# spent job[SPEND] iterations or reached job[TOTAL], and returns where it
# stopped. each pixel gets the iteration it escaped on plus one, or 0 for in
# the set. the point for a pixel comes from whole numbers in units of 2^-28, so
# it's exactly the same in every frame that has it.
#
# a seeded frame has the frame before's points at its even pixels, each way.
# those are skipped unless they're 255, not worked out yet. every other pixel
# is worked out, whatever was in the buffer before

# where the numbers are in a job, as the kernel reads them (byte offsets / 4)
LEFT = const(0)
TOP = const(1)
STEP = const(2)
SHIFT = const(3)  # log2 of the frame's width
LIMIT = const(4)  # iterations before a point counts as in the set
AT = const(5)  # the next pixel to work out
SPEND = const(6)  # iterations to spend this call
TOTAL = const(7)  # pixels in the frame
MASK = const(8)  # the frame's width less one
SEEDED = const(9)  # the frame's width plus one for a seeded frame, else 0

CONSTANTS = array("f", [1 / (1 << 28), 4.0, 0.25, 1.0, 1 / 16])


@micropython.asm_thumb
def render(r0, r1, r2):
    # r0 the frame's bytes, r1 the job's numbers, r2 CONSTANTS
    # s0 2^-28, s1 4, s2 1/4, s3 1, s13 1/16
    vldr(s0, [r2, 0])
    vldr(s1, [r2, 4])
    vldr(s2, [r2, 8])
    vldr(s3, [r2, 12])
    vldr(s13, [r2, 16])
    # r3 the pixel, r4 iterations spent
    ldr(r3, [r1, 20])
    mov(r4, 0)

    label(PIXEL)
    ldr(r5, [r1, 28])
    cmp(r3, r5)
    bge(DONE)
    ldr(r5, [r1, 24])
    cmp(r4, r5)
    bge(DONE)
    # a seeded frame's even pixels, x and y, are done unless they're 255
    ldr(r6, [r1, 36])
    cmp(r6, 0)
    beq(WORK)
    mov(r5, r3)
    and_(r5, r6)
    cmp(r5, 0)
    bne(WORK)
    add(r6, r0, r3)
    ldrb(r5, [r6, 0])
    cmp(r5, 255)
    bne(NEXT)
    label(WORK)

    # s4 = (left + x * step) / 2^28
    mov(r5, r3)
    ldr(r6, [r1, 32])
    and_(r5, r6)
    ldr(r6, [r1, 8])
    mul(r5, r6)
    ldr(r6, [r1, 0])
    add(r5, r5, r6)
    vmov(s4, r5)
    vcvt_f32_s32(s4, s4)
    vmul(s4, s4, s0)
    # s5 = (top - y * step) / 2^28
    mov(r5, r3)
    ldr(r6, [r1, 12])
    lsr(r5, r6)
    ldr(r6, [r1, 8])
    mul(r5, r6)
    ldr(r6, [r1, 4])
    sub(r6, r6, r5)
    vmov(s5, r6)
    vcvt_f32_s32(s5, s5)
    vmul(s5, s5, s0)

    # the main cardioid and the bulb to its left are solid set, and the slowest
    # to work out, so they're checked for first. q (q + x - 1/4) <= y^2 / 4,
    # with q = (x - 1/4)^2 + y^2, then (x + 1)^2 + y^2 <= 1/16
    vsub(s10, s4, s2)
    vmul(s11, s5, s5)
    vmul(s14, s10, s10)
    vadd(s14, s14, s11)
    vadd(s15, s14, s10)
    vmul(s15, s14, s15)
    vmul(s12, s11, s2)
    vcmp(s15, s12)
    vmrs(APSR_nzcv, FPSCR)
    ble(INSIDE)
    vadd(s10, s4, s3)
    vmul(s10, s10, s10)
    vadd(s10, s10, s11)
    vcmp(s10, s13)
    vmrs(APSR_nzcv, FPSCR)
    ble(INSIDE)

    # z = z^2 + c from z = 0, with s6, s7 = z and r7 counting, until |z|^2 > 4
    mov(r7, 0)
    vmov(s6, r7)
    vmov(s7, r7)
    ldr(r5, [r1, 16])
    label(ITERATE)
    vmul(s8, s6, s6)
    vmul(s9, s7, s7)
    vadd(s10, s8, s9)
    vcmp(s10, s1)
    vmrs(APSR_nzcv, FPSCR)
    bgt(ESCAPED)
    vmul(s7, s6, s7)
    vadd(s7, s7, s7)
    vadd(s7, s7, s5)
    vsub(s6, s8, s9)
    vadd(s6, s6, s4)
    add(r7, 1)
    cmp(r7, r5)
    blt(ITERATE)

    # never escaped, so in the set
    add(r4, r4, r7)
    label(INSIDE)
    add(r4, 4)
    mov(r5, 0)
    b(STORE)

    label(ESCAPED)
    add(r4, r4, r7)
    add(r4, 4)
    mov(r5, r7)
    add(r5, 1)

    label(STORE)
    add(r6, r0, r3)
    strb(r5, [r6, 0])
    label(NEXT)
    add(r3, 1)
    b(PIXEL)

    label(DONE)
    mov(r0, r3)


# show() from __init__.py, the screen from a frame with the colours put on, to
# the same pixels and around four times quicker. show(frame, pixels, table,
# view) with the same four arguments, view laid out FROM_X, FROM_Y, PACE, ALPHA
#
# the frames are in psram, which comes into the cache 8 bytes at a time, and a
# fetch costs least straight after the one before it. so the part of each of
# the two frame rows a screen row samples is read through once first, in
# order, and the samples then come from the cache. that cuts the time spent
# waiting for psram by more than a third
#
# the assembler only has the older 16 bit instructions, so the ones it hasn't
# got (loads with a register offset, and most that use r8 and up) are written
# out with data(2, ...), each with the instruction beside it. r2 is only used
# in those, which is why ruff thinks it isn't
@micropython.asm_thumb
def show(r0, r1, r2, r3):  # noqa: ARG001
    # r0 the frame's bytes, r1 the screen's pixels, r2 the table, r3 the view
    # r8 to r11 are the caller's, so they're kept; lr and r12 are free
    push({r8, r9, r10, r11})
    ldr(r5, [r3, 8])
    mov(r12, r5)  # r12 pace
    asr(r6, r5, 1)
    mov(r8, r6)  # r8 half the pace
    ldr(r5, [r3, 12])
    mov(r11, r5)  # r11 alpha
    vmov(s0, r0)  # s0 the frame
    ldr(r5, [r3, 4])
    vmov(s1, r5)  # s1 down, x 65536
    ldr(r5, [r3, 0])
    vmov(s2, r5)  # s2 where each row starts across, x 65536
    mov(r4, r1)  # r4 where the next pixel goes
    movwt(r6, 65536)
    add(r6, r6, r1)
    vmov(s3, r6)  # s3 the end of the screen
    # s4 and s5 the first and last column a row samples. if that's more than
    # a row, the view is off the frame and only those two are read ahead
    asr(r6, r5, 16)
    vmov(s4, r6)
    mov(r6, r12)
    mov(r7, 127)
    mul(r6, r7)
    add(r5, r5, r6)
    mov(r6, r8)
    add(r5, r5, r6)
    asr(r5, r5, 16)
    vmov(r6, s4)
    sub(r7, r5, r6)
    cmp(r7, 255)
    bls(SPAN)
    mov(r5, r6)
    label(SPAN)
    vmov(s5, r5)

    label(ROW)
    # r0 the frame row the upper samples are from, r1 the lower
    vmov(r7, s0)
    vmov(r5, s1)
    asr(r6, r5, 16)
    lsl(r6, r6, 8)
    add(r0, r7, r6)
    mov(r6, r8)
    add(r6, r5, r6)
    asr(r6, r6, 16)
    lsl(r6, r6, 8)
    add(r1, r7, r6)
    mov(r6, r12)
    add(r5, r5, r6)
    vmov(s1, r5)
    # each row's samples read through once, a byte from every 8
    vmov(r5, s4)
    vmov(r6, s5)
    add(r7, r0, r5)
    add(r6, r0, r6)
    label(AHEAD_UPPER)
    ldrb(r5, [r7, 0])
    add(r7, 8)
    cmp(r7, r6)
    bls(AHEAD_UPPER)
    ldrb(r5, [r6, 0])
    vmov(r5, s4)
    vmov(r6, s5)
    add(r7, r1, r5)
    add(r6, r1, r6)
    label(AHEAD_LOWER)
    ldrb(r5, [r7, 0])
    add(r7, 8)
    cmp(r7, r6)
    bls(AHEAD_LOWER)
    ldrb(r5, [r6, 0])
    # r3 across, x 65536, and lr the end of the screen row
    vmov(r3, s2)
    movw(r6, 512)
    add(r6, r6, r4)
    mov(lr, r6)
    data(2, 0xF5BB, 0x7F80)  # cmp.w r11, #256
    blt(BLEND)

    # two pixels a time, each the four samples' colours added up, from the
    # left and right columns (r5, r6) of the upper and lower rows
    label(PIXEL)
    asr(r5, r3, 16)
    data(2, 0xEB03, 0x0608)  # add.w r6, r3, r8
    asr(r6, r6, 16)
    data(2, 0x5D47)  # ldrb r7, [r0, r5]
    data(2, 0x5D4D)  # ldrb r5, [r1, r5]
    data(2, 0xF810, 0x9006)  # ldrb.w r9, [r0, r6]
    data(2, 0x5D8E)  # ldrb r6, [r1, r6]
    data(2, 0xF852, 0x7027)  # ldr.w r7, [r2, r7, lsl #2]
    data(2, 0xF852, 0x5025)  # ldr.w r5, [r2, r5, lsl #2]
    data(2, 0xF852, 0x9029)  # ldr.w r9, [r2, r9, lsl #2]
    data(2, 0xF852, 0x6026)  # ldr.w r6, [r2, r6, lsl #2]
    add(r7, r7, r5)
    data(2, 0x444F)  # add r7, r9
    add(r7, r7, r6)
    data(2, 0xF047, 0x477F)  # orr r7, r7, #0xFF000000
    data(2, 0xF844, 0x7B04)  # str r7, [r4], #4
    data(2, 0x4463)  # add r3, r12
    asr(r5, r3, 16)
    data(2, 0xEB03, 0x0608)  # add.w r6, r3, r8
    asr(r6, r6, 16)
    data(2, 0x5D47)  # ldrb r7, [r0, r5]
    data(2, 0x5D4D)  # ldrb r5, [r1, r5]
    data(2, 0xF810, 0x9006)  # ldrb.w r9, [r0, r6]
    data(2, 0x5D8E)  # ldrb r6, [r1, r6]
    data(2, 0xF852, 0x7027)  # ldr.w r7, [r2, r7, lsl #2]
    data(2, 0xF852, 0x5025)  # ldr.w r5, [r2, r5, lsl #2]
    data(2, 0xF852, 0x9029)  # ldr.w r9, [r2, r9, lsl #2]
    data(2, 0xF852, 0x6026)  # ldr.w r6, [r2, r6, lsl #2]
    add(r7, r7, r5)
    data(2, 0x444F)  # add r7, r9
    add(r7, r7, r6)
    data(2, 0xF047, 0x477F)  # orr r7, r7, #0xFF000000
    data(2, 0xF844, 0x7B04)  # str r7, [r4], #4
    data(2, 0x4463)  # add r3, r12
    data(2, 0x4574)  # cmp r4, lr
    bne(PIXEL)

    label(ROW_DONE)
    vmov(r5, s3)
    cmp(r4, r5)
    bne_w(ROW)
    pop({r8, r9, r10, r11})
    mov(r0, 0)
    b(DONE)

    # a pixel at a time, blended over what's there. each channel is
    # (was * (256 - alpha) + new * alpha) >> 8, worked out as
    # ((new - was) * alpha + was * 256) >> 8, the same in 32 bits
    label(BLEND)
    asr(r5, r3, 16)
    data(2, 0xEB03, 0x0608)  # add.w r6, r3, r8
    asr(r6, r6, 16)
    data(2, 0x5D47)  # ldrb r7, [r0, r5]
    data(2, 0x5D4D)  # ldrb r5, [r1, r5]
    data(2, 0xF810, 0x9006)  # ldrb.w r9, [r0, r6]
    data(2, 0x5D8E)  # ldrb r6, [r1, r6]
    data(2, 0xF852, 0x7027)  # ldr.w r7, [r2, r7, lsl #2]
    data(2, 0xF852, 0x5025)  # ldr.w r5, [r2, r5, lsl #2]
    data(2, 0xF852, 0x9029)  # ldr.w r9, [r2, r9, lsl #2]
    data(2, 0xF852, 0x6026)  # ldr.w r6, [r2, r6, lsl #2]
    add(r7, r7, r5)
    data(2, 0x444F)  # add r7, r9
    add(r7, r7, r6)
    # r6 was, r7 new, r10 the blend
    ldr(r6, [r4, 0])
    data(2, 0xB2F5)  # uxtb r5, r6
    data(2, 0xFA5F, 0xF987)  # uxtb.w r9, r7
    data(2, 0xEBA9, 0x0905)  # sub.w r9, r9, r5
    data(2, 0xFB09, 0xF90B)  # mul r9, r9, r11
    data(2, 0xEB09, 0x2905)  # add.w r9, r9, r5, lsl #8
    data(2, 0xEA4F, 0x2A29)  # asr.w r10, r9, #8
    data(2, 0xF3C6, 0x2507)  # ubfx r5, r6, #8, #8
    data(2, 0xF3C7, 0x2907)  # ubfx r9, r7, #8, #8
    data(2, 0xEBA9, 0x0905)  # sub.w r9, r9, r5
    data(2, 0xFB09, 0xF90B)  # mul r9, r9, r11
    data(2, 0xEB09, 0x2905)  # add.w r9, r9, r5, lsl #8
    data(2, 0xEA4F, 0x2929)  # asr.w r9, r9, #8
    data(2, 0xEA4A, 0x2A09)  # orr.w r10, r10, r9, lsl #8
    data(2, 0xF3C6, 0x4507)  # ubfx r5, r6, #16, #8
    data(2, 0xF3C7, 0x4907)  # ubfx r9, r7, #16, #8
    data(2, 0xEBA9, 0x0905)  # sub.w r9, r9, r5
    data(2, 0xFB09, 0xF90B)  # mul r9, r9, r11
    data(2, 0xEB09, 0x2905)  # add.w r9, r9, r5, lsl #8
    data(2, 0xEA4F, 0x2929)  # asr.w r9, r9, #8
    data(2, 0xEA4A, 0x4A09)  # orr.w r10, r10, r9, lsl #16
    data(2, 0xF04A, 0x4A7F)  # orr r10, r10, #0xFF000000
    data(2, 0xF844, 0xAB04)  # str r10, [r4], #4
    data(2, 0x4463)  # add r3, r12
    data(2, 0x4574)  # cmp r4, lr
    bne(BLEND)
    b(ROW_DONE)
    label(DONE)
