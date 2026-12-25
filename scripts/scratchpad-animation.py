#!/usr/bin/env python3
"""Render docs/media/scratchpad.gif and -dark.gif: the instruction, the pad write and the restart, twice."""
from animation_lib import (CH, LW, LX, PILL_H, PITCH, RW, RX, Canvas, build, card, context_bar, heading,
                           instruction_pill, lerp, mix, note_block, note_height, ramp, row_y)

PAD = [("Objective", "goal, checks, user's rules"), ("Facts and decisions", "paths, values, why"),
       ("Changes", "files written"), ("Verification", "passed, failed, not run"),
       ("Dead ends", "what failed and why"), ("Remaining plan", "exact next action")]
NOTE_TITLE = "restart note: the scratchpad"
NOTE_LINES = ["Objective · Facts and decisions · Changes", "Verification · Dead ends · Remaining plan",
              "+ the user's words, files and tests"]
CALL = 'smart_compact_scratchpad("create")'
WRITE = "writes scratchpad"

# Frame timeline: one constant per storyboard beat.
T_SYS, T_TASK, T_S1, T_S2, T_S3 = 0, 3, 7, 11, 15
T_ASK1, T_WRITE1 = 22, 32
T_RESTART1, T_NOTE1 = 58, 64
T_S5 = 84
T_ASK2, T_WRITE2 = 90, 98
T_RESTART2, T_NOTE2 = 114, 120
N_FRAMES = 155

BAR_EVENTS = [(T_SYS, 0.12), (T_TASK, 0.18), (T_S1, 0.45), (T_S2, 0.74), (T_S3, 1.02), (T_WRITE1, 1.06),
              (T_RESTART1 + 2, 0.18), (T_NOTE1, 0.29), (T_S5, 1.02), (T_WRITE2, 1.06),
              (T_RESTART2 + 2, 0.18), (T_NOTE2, 0.30)]

NOTE_Y = row_y(2)
AFTER_Y = NOTE_Y + note_height(NOTE_LINES) + 6
PILL1_Y = row_y(5) - 4
PILL2_Y = AFTER_Y + 2 * PITCH - 4
PAD_Y = row_y(1) + 14
COPY_Y = PAD_Y + 6 * PITCH + 14


def left_column(cv, f):
    heading(cv, LX, "MODEL CONTEXT")
    context_bar(cv, f, BAR_EVENTS)
    card(cv, ramp(f, T_SYS, 3), LX, row_y(0), "system prompt · tools", "untouched")
    card(cv, ramp(f, T_TASK, 3), LX, row_y(1), "turn 1 · user (task)", "pinned")
    out1, out2 = ramp(f, T_RESTART1, 5), ramp(f, T_RESTART2, 5)
    for i, t in enumerate((T_S1, T_S2, T_S3)):
        card(cv, ramp(f, t, 3) * (1 - out1), LX, row_y(2 + i), f"tool step {i + 1}")
    instruction_pill(cv, ramp(f, T_ASK1, 4) * (1 - out1), PILL1_Y)
    y4 = lerp(PILL1_Y + PILL_H + 6, AFTER_Y, ramp(f, T_RESTART1 + 4, 5))
    card(cv, ramp(f, T_WRITE1, 3) * (1 - out2), LX, y4, "tool step 4", "kept" if f >= T_NOTE1 else WRITE, hl=True)
    card(cv, ramp(f, T_S5, 3) * (1 - out2), LX, AFTER_Y + PITCH, "tool steps 5 to 9")
    instruction_pill(cv, ramp(f, T_ASK2, 4) * (1 - out2), PILL2_Y)
    y10 = lerp(PILL2_Y + PILL_H + 6, AFTER_Y, ramp(f, T_RESTART2 + 4, 5))
    card(cv, ramp(f, T_WRITE2, 3), LX, y10, "tool step 10", "kept" if f >= T_NOTE2 else WRITE, hl=True)
    note_block(cv, ramp(f, T_NOTE1 + 2, 4) * (1 - out2), NOTE_Y, NOTE_TITLE, NOTE_LINES)
    note_block(cv, ramp(f, T_NOTE2 + 2, 4), NOTE_Y, NOTE_TITLE, NOTE_LINES)


def right_column(cv, f):
    c = cv.c
    heading(cv, RX, "SCRATCHPAD", "scratchpad/<sid>.md · 6,000 characters max")

    def draw_call(d):
        cv.box(d, RX, row_y(0), RW, CH, c["card_hl"], c["accent"], 1.5)
        cv.text(d, RX + 14, row_y(0) + CH / 2, CALL, "mono", c["text"])

    calls = ramp(f, T_WRITE1 + 5, 3) * (1 - ramp(f, T_RESTART1, 4)) + ramp(f, T_WRITE2 + 4, 3) * (1 - ramp(f, T_RESTART2, 4))
    cv.layer(calls, draw_call)
    for i, (name, holds) in enumerate(PAD):
        start = T_WRITE2 + 5 + i
        flash = ramp(f, start, 2) * (1 - ramp(f, start + 8, 4))
        card(cv, ramp(f, T_WRITE1 + 8 + 2 * i, 3), RX, PAD_Y + i * PITCH, name, holds, w=RW,
             fill=mix(c["card"], c["orange"], flash), outline=mix(c["border"], c["brown"], flash))
    cv.layer(ramp(f, T_NOTE1 + 6, 3), lambda d: cv.text(d, RX, COPY_Y + 15, "copy at each restart", "label", c["muted"]))
    for k, t in enumerate((T_NOTE1 + 6, T_NOTE2 + 6)):
        def draw_chip(d, k=k):
            x = RX + 194 + k * 130
            cv.box(d, x, COPY_Y, 122, 30, c["card"], c["border"], 1, r=15)
            cv.text(d, x + 61, COPY_Y + 15, f"<sid>.{k + 1}.md", "mono", c["text"], anchor="mm")

        cv.layer(ramp(f, t, 3), draw_chip)


def arrows(cv, f):
    call_in = (RX - 6, row_y(0) + CH / 2)
    pad_out, note_in = (RX - 6, PAD_Y + 3 * PITCH - 3), (LX + LW + 10, NOTE_Y + note_height(NOTE_LINES) / 2)
    write1 = (LX + LW + 4, PILL1_Y + PILL_H + 6 + CH / 2)
    write2 = (LX + LW + 4, PILL2_Y + PILL_H + 6 + CH / 2)
    spans = [(write1, call_in, T_WRITE1 + 1, T_RESTART1), (pad_out, note_in, T_NOTE1, T_S5),
             (write2, call_in, T_WRITE2 + 1, T_RESTART2), (pad_out, note_in, T_NOTE2, N_FRAMES + 10)]
    for p0, p3, start, end in spans:
        prog = ramp(f, start, 6)
        alpha = min(1.0, prog * 4) * (1 - ramp(f, end, 4))
        cv.layer(alpha, lambda d, p0=p0, p3=p3, prog=prog: cv.dashed_curve(d, p0, p3, cv.c["brown"], prog))


def render(theme, f):
    cv = Canvas(theme)
    cv.background()
    left_column(cv, f)
    right_column(cv, f)
    arrows(cv, f)
    return cv.final()


if __name__ == "__main__":
    build("scratchpad", render, N_FRAMES, (T_WRITE1 + 20, T_NOTE1 + 8, T_WRITE2 + 11, N_FRAMES - 1))
