"""Draws the game screen. No camera here: give it a camera frame and the match state, get a picture.

Layout (1280 x 720):
  left 960 px   the camera (where you draw), with aura bars on top and your five slots at the bottom
  right 320 px  the timer and the three cards on offer
Two players take turns at the same camera, so between turns the screen hides everything (picks face down)
and nothing about the other player's draft is ever drawn.
"""
import os
import textwrap
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from game.cards import MAX_AURA, Card, CardType
from game.session import DRAFT, HANDOVER, RESULT, REVEAL, SOLO, TWO, WAITING, MatchSession

W, H, CAM_W = 1280, 720, 960
PANEL = (28, 34, 44)          # BGR, dark warm brown
GOLD = (80, 190, 240)
WHITE = (245, 245, 245)
GREY = (160, 160, 160)
GREEN = (110, 210, 110)
RED = (90, 90, 235)
PARCHMENT = (170, 215, 240)
FONT = cv2.FONT_HERSHEY_SIMPLEX
CARD_W, CARD_H = 150, 212     # cards on offer
SLOT_W, SLOT_H = 58, 82       # small cards in the slot row
BIG_W, BIG_H = 230, 325       # cards in the reveal


def text(img, s: str, org: Tuple[int, int], scale: float = 0.6, color=WHITE, thick: int = 1, center: bool = False) -> None:
    if center:
        (tw, _), _ = cv2.getTextSize(s, FONT, scale, thick)
        org = (org[0] - tw // 2, org[1])
    cv2.putText(img, s, (org[0] + 2, org[1] + 2), FONT, scale, (0, 0, 0), thick, cv2.LINE_AA)
    cv2.putText(img, s, org, FONT, scale, color, thick, cv2.LINE_AA)


def shade(img, x0: int, y0: int, x1: int, y1: int, amount: float = 0.55) -> None:
    """Darken a rectangle so text on top of the camera stays readable."""
    img[y0:y1, x0:x1] = (img[y0:y1, x0:x1] * (1 - amount)).astype(np.uint8)


class CardArt:
    """Loads assets/cards/<name>.jpg and hands out resized copies."""

    def __init__(self, folder: str = "assets/cards"):
        self.folder = folder
        self._cache: Dict[Tuple[str, int, int], np.ndarray] = {}

    def get(self, card: Optional[Card], w: int, h: int) -> np.ndarray:
        key = ("?" if card is None else card.label, w, h)
        if key not in self._cache:
            self._cache[key] = self._make(card, w, h)
        return self._cache[key]

    def _make(self, card: Optional[Card], w: int, h: int) -> np.ndarray:
        if card is not None and card.title:
            img = cv2.imread(os.path.join(self.folder, card.title.lower() + ".jpg"))
            if img is not None:
                return cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
        img = np.full((h, w, 3), (60, 50, 44) if card is None else PARCHMENT, np.uint8)
        cv2.rectangle(img, (2, 2), (w - 3, h - 3), (30, 60, 90), 2)
        label = "?" if card is None else ("FIZZLE" if card.type == CardType.FIZZLE else card.label.upper())
        scale = max(0.35, min(1.2, w / 150.0)) * (1.6 if card is None else 0.6)
        text(img, label, (w // 2, h // 2 + 6), scale, WHITE if card is None else (40, 40, 60), 2 if card is None else 1, center=True)
        return img


def paste(canvas, img, x: int, y: int) -> None:
    h, w = img.shape[:2]
    canvas[y:y + h, x:x + w] = img


def aura_bar(canvas, x: int, y: int, w: int, value: int, label: str, right: bool = False) -> None:
    cv2.rectangle(canvas, (x, y), (x + w, y + 18), (40, 40, 40), -1)
    fill = int(w * max(0, min(MAX_AURA, value)) / MAX_AURA)
    color = GREEN if value > 50 else (GOLD if value > 20 else RED)
    if right:
        cv2.rectangle(canvas, (x + w - fill, y), (x + w, y + 18), color, -1)
    else:
        cv2.rectangle(canvas, (x, y), (x + fill, y + 18), color, -1)
    cv2.rectangle(canvas, (x, y), (x + w, y + 18), WHITE, 1)
    text(canvas, f"{label}  {value}", (x + (w - 110 if right else 4), y + 40), 0.6, WHITE, 1)


def render(frame, session: MatchSession, now: float, art: CardArt, message: str = "", detail: str = "",
           entry=None) -> np.ndarray:
    """frame: the camera picture (any size, already mirrored, with hand and trail drawn on it).
    entry: (prompt, text typed so far, a note) while a player is typing their name, otherwise None."""
    canvas = np.zeros((H, W, 3), np.uint8)
    canvas[:, :CAM_W] = cv2.resize(frame, (CAM_W, H))
    canvas[:, CAM_W:] = PANEL
    phase = session.phase
    if phase in (REVEAL, RESULT):
        shade(canvas, 0, 0, CAM_W, H, 0.6)

    names = session.names
    two = session.match_mode == TWO
    if phase == HANDOVER:
        shade(canvas, 0, 0, CAM_W, H, 0.75)   # the first player's turn must not stay visible

    # top: aura bars
    shade(canvas, 0, 0, CAM_W, 58)
    aura = session.aura
    aura_bar(canvas, 16, 10, 330, aura[0], names[0].upper())
    aura_bar(canvas, CAM_W - 346, 10, 330, aura[1], names[1].upper(), right=True)

    # bottom: the five slots of whoever is drafting (face down during a handover; hidden in a two-player reveal)
    if not (two and phase in (REVEAL, RESULT)):
        shade(canvas, 0, H - 104, CAM_W, H)
        shown = session.shown_slots
        x0 = (CAM_W - (5 * SLOT_W + 4 * 14)) // 2
        for i in range(5):
            x, y = x0 + i * (SLOT_W + 14), H - 94
            if phase == HANDOVER:
                paste(canvas, art.get(None, SLOT_W, SLOT_H), x, y)
            elif i < len(session.picks):
                paste(canvas, art.get(session.picks[i], SLOT_W, SLOT_H), x, y)
            else:
                cv2.rectangle(canvas, (x, y), (x + SLOT_W, y + SLOT_H), GREY, 1)
                text(canvas, str(i + 1), (x + SLOT_W // 2, y + SLOT_H // 2 + 7), 0.6, GREY, 1, center=True)
            if phase == REVEAL and i == len(shown) - 1:
                cv2.rectangle(canvas, (x - 3, y - 3), (x + SLOT_W + 2, y + SLOT_H + 2), GOLD, 2)
        label = "HIDDEN" if phase == HANDOVER else (f"{names[session.drafter].upper()} SLOTS" if two else "YOUR SLOTS")
        text(canvas, label, (x0 - 140, H - 46), 0.5, GREY)

    if phase == WAITING:
        _menu(canvas, session)
        _panel_help(canvas, two)
    elif phase == DRAFT:
        head = f"{names[session.drafter].upper()}   PICK {session.turn} OF 5" if two else f"PICK {session.turn} OF 5"
        text(canvas, head, (CAM_W // 2, 36), 0.65 if two else 0.8, WHITE, 2, center=True)
        _panel_offer(canvas, session, now, art)
    elif phase == HANDOVER:
        _handover(canvas, session, now)
        _panel_handover(canvas, session)
    elif phase == REVEAL:
        _reveal(canvas, session, art)
        _panel_log(canvas, session)
    elif phase == RESULT:
        _result(canvas, session, art)
        _panel_recap(canvas, session)

    if message:
        text(canvas, message, (CAM_W // 2, 92), 0.75, GOLD, 2, center=True)
    if detail:
        text(canvas, detail, (CAM_W // 2, 120), 0.55, WHITE, 1, center=True)
    if entry:
        _entry(canvas, entry, now)
    return canvas


def _center_banner(canvas, title: str, sub: str, color=WHITE) -> None:
    text(canvas, title, (CAM_W // 2, H // 2 - 20), 2.4, color, 5, center=True)
    text(canvas, sub, (CAM_W // 2, H // 2 + 36), 0.7, WHITE, 1, center=True)


def _menu(canvas, session: MatchSession) -> None:
    text(canvas, "SIGYL", (CAM_W // 2, 250), 2.4, WHITE, 5, center=True)
    options = (("1", "One player: duel the Spirit", SOLO), ("2", "Two players: pass the camera", TWO))
    for i, (key, label, mode) in enumerate(options):
        chosen = session.mode == mode
        text(canvas, f"{'>' if chosen else ' '} {key}   {label}", (CAM_W // 2 - 190, 330 + i * 44), 0.8,
             GOLD if chosen else GREY, 2 if chosen else 1)
    if session.mode == TWO:
        a, b = session.player_names
        text(canvas, f"{a}  vs  {b}      (N to change names)", (CAM_W // 2, 412), 0.6, WHITE, 1, center=True)
    text(canvas, "Press 1 or 2 to choose", (CAM_W // 2, 442), 0.55, GREY, 1, center=True)
    text(canvas, "Zoom to start: pinch, then spread your fingers wide", (CAM_W // 2, 476), 0.7, WHITE, 1, center=True)


def _handover(canvas, session: MatchSession, now: float) -> None:
    done, nxt = session.names[session.drafter], session.next_drafter_name
    text(canvas, f"{nxt.upper()}, YOUR TURN", (CAM_W // 2, H // 2 - 20), 1.8, WHITE, 4, center=True)
    text(canvas, f"{done}: your five picks are locked in and hidden. Step away from the camera.",
         (CAM_W // 2, H // 2 + 36), 0.65, WHITE, 1, center=True)
    wait = session.handover_wait(now)
    sub = "Get ready..." if wait > 0 else "Zoom to begin: pinch, then spread your fingers wide"
    text(canvas, sub, (CAM_W // 2, H // 2 + 80), 0.7, GOLD, 2, center=True)


def _panel_lines(canvas, lines) -> None:
    for i, s in enumerate(lines):
        text(canvas, s, (CAM_W + 22, 60 + i * 30), 0.55 if i else 0.7, GOLD if i == 0 else WHITE, 2 if i == 0 else 1)


def _panel_help(canvas, two: bool = False) -> None:
    if two:
        _panel_lines(canvas, ["TWO PLAYERS", "", "One at a time:", "1. Zoom to start.", "2. Draw a sigil to pick,",
                              "   fist to lock it in.", "3. Five picks, then hand", "   over the camera.",
                              "4. Both sets are revealed", "   slot by slot.", "", "Highest aura wins."])
    else:
        _panel_lines(canvas, ["HOW TO PLAY", "", "1. Zoom to start.", "2. Three cards appear.",
                              "   Pinch and draw the sigil", "   of the card you want.", "3. Make a fist to lock it in.",
                              "4. Five picks, then the", "   cards face the Spirit's,", "   slot by slot.", "",
                              "Highest aura wins."])


def _panel_handover(canvas, session: MatchSession) -> None:
    done, nxt = session.names[session.drafter], session.next_drafter_name
    _panel_lines(canvas, ["HAND OVER", "", f"{done}: look away.", "Your picks stay hidden", "until the reveal.", "",
                          f"{nxt}: step up and", "zoom to begin your", "five picks."])


def _entry(canvas, entry, now: float) -> None:
    prompt, typed, note = entry
    shade(canvas, 0, 0, CAM_W, H, 0.72)
    cx = CAM_W // 2
    cv2.rectangle(canvas, (cx - 320, 190), (cx + 320, 500), (24, 28, 36), -1)    # solid, so the menu does not show through
    cv2.rectangle(canvas, (cx - 320, 190), (cx + 320, 500), (70, 80, 95), 1)
    if note:
        text(canvas, note, (cx, 250), 0.7, GOLD, 2, center=True)
    text(canvas, prompt, (cx, 310), 1.0, WHITE, 2, center=True)
    cv2.rectangle(canvas, (cx - 220, 336), (cx + 220, 392), GOLD, 2)
    cursor = "_" if int(now * 2) % 2 == 0 else " "
    text(canvas, typed + cursor, (cx - 206, 376), 0.9, WHITE, 2)
    text(canvas, "Enter to confirm      Esc to keep the names as they are", (cx, 436), 0.55, GREY, 1, center=True)


def _short(name: str, n: int = 10) -> str:
    return name if len(name) <= n else name[:n - 1] + "."


def _result(canvas, session: MatchSession, art: CardArt) -> None:
    """The end-of-match screen: who won, and every slot with the two cards that were played."""
    names, w = session.names, session.winner
    two = session.match_mode == TWO
    title = "DRAW" if w is None else (f"{names[w].upper()} WINS" if two else ("YOU WIN" if w == 0 else "SPIRIT WINS"))
    text(canvas, title, (CAM_W // 2, 128), 1.9, GOLD if w is not None and (two or w == 0) else WHITE, 4, center=True)
    text(canvas, session.recap.headline, (CAM_W // 2, 170), 0.8, WHITE, 1, center=True)
    text(canvas, "Zoom to play again       1 / 2: change mode       N: change names", (CAM_W // 2, 200), 0.55, GREY, 1, center=True)

    slots = session.result.slots
    cw, ch, col_w = 96, 136, 165
    x_start = 105 + (5 - len(slots)) * col_w // 2
    y0, y1 = 236, 404
    for who, y in ((0, y0), (1, y1)):
        text(canvas, _short(names[who]), (14, y + ch // 2 + 4), 0.45, GREY)
    text(canvas, "AURA", (14, 592), 0.45, GREY)
    for k, slot in enumerate(slots):
        cx = x_start + k * col_w + col_w // 2
        text(canvas, f"SLOT {slot.slot}", (cx, 226), 0.5, GOLD, 1, center=True)
        for who, y in ((0, y0), (1, y1)):
            paste(canvas, art.get(slot.cards[who], cw, ch), cx - cw // 2, y + 6)
            d = slot.delta[who]
            text(canvas, f"{d:+d}" if d else "0", (cx, y + ch + 24), 0.6, GREEN if d > 0 else (RED if d < 0 else GREY), 1, center=True)
        text(canvas, f"{slot.aura[0]} - {slot.aura[1]}", (cx, 592), 0.5, WHITE, 1, center=True)


def _panel_recap(canvas, session: MatchSession) -> None:
    recap, slots = session.recap, session.result.slots
    x, y = CAM_W + 22, 44
    text(canvas, "WHAT HAPPENED", (x, y), 0.7, GOLD, 2)
    y += 34
    for line in recap.summary:
        for part in textwrap.wrap(line, 33):
            text(canvas, part, (x, y), 0.45, WHITE)
            y += 20
    y += 12
    for slot, sentence in zip(slots, recap.slots):
        lines = textwrap.wrap(sentence, 33)
        if y + 22 + 19 * len(lines) > H - 8:
            text(canvas, "...", (x, y), 0.45, GREY)
            break
        text(canvas, f"{slot.slot}. {slot.cards[0].label} vs {slot.cards[1].label}", (x, y), 0.5, GOLD)
        y += 22
        for part in lines:
            text(canvas, part, (x, y), 0.45, GREY)
            y += 19
        y += 8


def _panel_offer(canvas, session: MatchSession, now: float, art: CardArt) -> None:
    left = session.time_left(now)
    frac = left / session.pick_seconds if session.pick_seconds else 0
    color = WHITE if left > 10 else (GOLD if left > 5 else RED)
    text(canvas, f"{int(left + 0.999):2d}s", (CAM_W + 20, 44), 1.1, color, 2)
    cv2.rectangle(canvas, (CAM_W + 110, 22), (W - 20, 40), (55, 60, 70), -1)
    cv2.rectangle(canvas, (CAM_W + 110, 22), (CAM_W + 110 + int((W - 130 - CAM_W) * frac), 40), color, -1)
    x = CAM_W + (W - CAM_W - CARD_W) // 2
    for i, card in enumerate(session.offer):
        y = 66 + i * (CARD_H + 5)
        img = art.get(card, CARD_W, CARD_H)
        if session.selected is not None and session.selected != i:
            img = (img * 0.45).astype(np.uint8)
        paste(canvas, img, x, y)
        if session.selected == i:
            cv2.rectangle(canvas, (x - 5, y - 3), (x + CARD_W + 4, y + CARD_H + 2), GOLD, 4)
            text(canvas, "PICKED", (x - 78, y + CARD_H // 2), 0.5, GOLD, 2)
            text(canvas, "fist to", (x - 78, y + CARD_H // 2 + 22), 0.45, WHITE)
            text(canvas, "lock in", (x - 78, y + CARD_H // 2 + 40), 0.45, WHITE)


def _reveal(canvas, session: MatchSession, art: CardArt) -> None:
    shown = session.shown_slots
    if not shown:
        text(canvas, "All five locked in. Revealing...", (CAM_W // 2, H // 2), 1.0, WHITE, 2, center=True)
        return
    slot = shown[-1]
    text(canvas, f"SLOT {slot.slot} OF {len(session.result.slots) if session.result.knockout else 5}", (CAM_W // 2, 110), 0.9, GOLD, 2, center=True)
    gap = 110
    xa = CAM_W // 2 - gap // 2 - BIG_W
    xb = CAM_W // 2 + gap // 2
    y = 150
    paste(canvas, art.get(slot.cards[0], BIG_W, BIG_H), xa, y)
    paste(canvas, art.get(slot.cards[1], BIG_W, BIG_H), xb, y)
    text(canvas, "VS", (CAM_W // 2, y + BIG_H // 2 + 10), 1.1, WHITE, 2, center=True)
    for who, x, d in ((session.names[0].upper(), xa, slot.delta[0]), (session.names[1].upper(), xb, slot.delta[1])):
        text(canvas, who, (x + BIG_W // 2, y - 10), 0.7, WHITE, 2, center=True)
        s = f"{d:+d} aura" if d else "no change"
        text(canvas, s, (x + BIG_W // 2, y + BIG_H + 34), 0.9, GREEN if d > 0 else (RED if d < 0 else GREY), 2, center=True)
    if slot.note:
        text(canvas, slot.note[:90], (CAM_W // 2, y + BIG_H + 70), 0.55, WHITE, 1, center=True)


def _panel_log(canvas, session: MatchSession) -> None:
    text(canvas, "SLOT BY SLOT", (CAM_W + 22, 44), 0.7, GOLD, 2)
    for i, slot in enumerate(session.shown_slots):
        y = 90 + i * 118
        text(canvas, f"{slot.slot}. {slot.cards[0].label}  vs  {slot.cards[1].label}", (CAM_W + 22, y), 0.52, WHITE)
        for j, (who, d) in enumerate(((session.names[0].lower(), slot.delta[0]), (session.names[1].lower(), slot.delta[1]))):
            text(canvas, f"{who} {d:+d}" if d else f"{who}  0", (CAM_W + 40 + j * 120, y + 26), 0.5,
                 GREEN if d > 0 else (RED if d < 0 else GREY))
        text(canvas, f"aura {slot.aura[0]} - {slot.aura[1]}", (CAM_W + 40, y + 52), 0.5, GREY)
