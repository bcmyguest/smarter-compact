#!/usr/bin/env python3
"""Render docs/media/smart-compaction.gif and -dark.gif: the context fills, restarts from the agent's notes, and a search brings a detail back."""
from animation_lib import (CH, LW, LX, PILL_H, PITCH, RW, RX, Canvas, build, card, context_bar, heading,
                           instruction_pill, lerp, note_block, note_height, ramp, row_y)

NOTE_TITLE = "restart note"
NOTE_LINES = ["the agent's scratchpad, six sections", "the user's earlier messages, word for word",
              "files read and written, tests run"]
MESSAGES = ["turn 1 · user (task)", "turn 1 · agent", "turn 2 · user", "turn 2 · agent", "turn 3 · user",
            "tool step 1", "tool step 2: writes scratchpad"]
KEPT = {0, 4, 6}
STORE_TAGS = {1: "only here", 2: "quoted in the note", 3: "only here", 5: "only here"}
SEARCHED = 3

# Frame timeline: one constant per storyboard beat.
T_SYS = 0
T_MSG = [3, 8, 13, 18, 23, 28, 48]
T_ASK = 36
T_RESTART = 62
T_NOTE = 68
T_SEARCH = 88
T_EXCERPT = 98
N_FRAMES = 135

BAR_EVENTS = [(T_SYS, 0.10), (T_MSG[0], 0.14), (T_MSG[1], 0.38), (T_MSG[2], 0.42), (T_MSG[3], 0.68), (T_MSG[4], 0.72),
              (T_MSG[5], 1.02), (T_MSG[6], 1.06), (T_RESTART + 2, 0.18), (T_NOTE, 0.29), (T_EXCERPT + 4, 0.33)]

NOTE_Y = row_y(2)
AFTER_Y = NOTE_Y + note_height(NOTE_LINES) + 6
PILL_Y = row_y(7) - 4
STEP2_Y = PILL_Y + PILL_H + 6


def left_column(cv, f):
    heading(cv, LX, "MODEL CONTEXT")
    context_bar(cv, f, BAR_EVENTS)
    card(cv, ramp(f, T_SYS, 3), LX, row_y(0), "system prompt · tools", "untouched")
    out = ramp(f, T_RESTART, 5)
    before = [row_y(i + 1) for i in range(6)] + [STEP2_Y]
    after = {0: row_y(1), 4: AFTER_Y, 6: AFTER_Y + PITCH}
    for i, label in enumerate(MESSAGES):
        shown = ramp(f, T_MSG[i], 3)
        tag = "pinned" if i == 0 else "kept" if i in KEPT and f >= T_NOTE else None
        if i in KEPT:
            card(cv, shown, LX, lerp(before[i], after[i], ramp(f, T_RESTART + 4, 5)), label, tag, hl=i == 6)
        else:
            card(cv, shown * (1 - out), LX, before[i], label)
    instruction_pill(cv, ramp(f, T_ASK, 4) * (1 - out), PILL_Y)
    note_block(cv, ramp(f, T_NOTE + 2, 4), NOTE_Y, NOTE_TITLE, NOTE_LINES)
    c = cv.c
    card(cv, ramp(f, T_EXCERPT + 4, 4), LX, AFTER_Y + 2 * PITCH, "turn 2 excerpt", "from the store",
         fill=c["orange"], outline=c["brown"])


def right_column(cv, f):
    c = cv.c
    heading(cv, RX, "SESSION STORE", "sessions/<sid>.db · every message, as it arrives")
    found = ramp(f, T_SEARCH + 4, 3)
    for i, label in enumerate(MESSAGES):
        hit = i == SEARCHED and found > 0.5
        card(cv, ramp(f, T_MSG[i] + 2, 3), RX, row_y(i), label, STORE_TAGS.get(i) if f >= T_NOTE else None,
             w=RW, fill=c["orange"] if hit else None, outline=c["brown"] if hit else None)

    def draw_call(d):
        y = row_y(7) + 12
        cv.box(d, RX, y, RW, CH, c["card_hl"], c["accent"], 1.5)
        cv.text(d, RX + 14, y + CH / 2, 'smart_compact_search("…")', "mono", c["text"])

    cv.layer(ramp(f, T_SEARCH, 3), draw_call)


def render(theme, f):
    cv = Canvas(theme)
    cv.background()
    left_column(cv, f)
    right_column(cv, f)
    prog = ramp(f, T_EXCERPT - 2, 6)
    start, end = (RX - 6, row_y(SEARCHED) + CH / 2), (LX + LW + 8, AFTER_Y + 2 * PITCH + CH / 2)
    cv.layer(min(1.0, prog * 4), lambda d: cv.dashed_curve(d, start, end, cv.c["brown"], prog))
    return cv.final()


if __name__ == "__main__":
    build("smart-compaction", render, N_FRAMES, (T_ASK + 6, T_NOTE + 8, T_SEARCH + 8, N_FRAMES - 1))
