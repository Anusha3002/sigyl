"""Play Sigyl: one player against the Spirit, or two players passing the camera.

  python -m ui.play                 camera + gestures (press 1 or 2 on the start screen to pick the mode)
  python -m ui.play --two-player    start with two players selected
  It also learns from your own sigil drawings in data/sigils.jsonl when that file exists
  (record them with python -m tracking.record_sigils).

Gestures: zoom = start, pinch and draw a card's sigil = pick it, fist = lock it in.
Two players take turns: one drafts all five picks, the camera is handed over (zoom to begin), the other
drafts, and then both sets are revealed together.
Keys (for testing without gestures): s = start, 1 2 3 = pick that card, space = lock in,
on the start and result screens 1 / 2 = one or two players and n = type the two players' names again,
r = back to the start screen, q = quit. While names are being typed every key goes into the name box
(Enter confirms, Esc skips).
"""
import argparse
import json
import os
import time

import cv2

from game.session import DRAFT, HANDOVER, MAX_NAME, RESULT, REVEAL, SOLO, TWO, WAITING, MatchSession
from recognition.dollar1 import load_shapes
from recognition.sigils import SigilRecognizer
from tracking.camera import Camera
from tracking.config import load_config
from tracking.draw import draw_hand, draw_trail
from tracking.gestures import LOCKED, READY, GestureConfig, GestureDetector
from tracking.hands import HandTracker
from tracking.strokes import StrokeCapture
from .screen import CardArt, render

WINDOW = "Sigyl"
MESSAGE_SECONDS = 2.5


class Game:
    """Connects gestures and strokes to the match. No camera or window in here, so it can be tested."""

    def __init__(self, session: MatchSession, recognizer: SigilRecognizer, gesture_cfg: GestureConfig = None):
        self.session = session
        self.rec = recognizer
        self.det = GestureDetector(gesture_cfg)
        self.cap = StrokeCapture()
        self.message, self.detail, self._message_at = "", "", -1e9
        self.last_stroke, self.last_stroke_at, self.last_ok = None, -1e9, False
        self.stroke_report = None   # filled for one frame when a stroke was just judged (for the timing log)
        self._was_phase = session.phase
        self.entering = None        # 0 or 1 while that player is typing their name, otherwise None
        self.buffer = ""
        self._typed = []
        self.names_set = False      # typed (or skipped) once: do not ask again on every mode change

    def say(self, now: float, message: str, detail: str = "") -> None:
        self.message, self.detail, self._message_at = message, detail, now

    def current_message(self, now: float):
        return (self.message, self.detail) if now - self._message_at < MESSAGE_SECONDS else ("", "")

    # ---- inputs -----------------------------------------------------------
    # ---- typing the players' names ---------------------------------------
    def begin_names(self, now: float) -> bool:
        if self.session.mode != TWO or self.session.phase not in (WAITING, RESULT):
            return False
        self.entering, self.buffer, self._typed = 0, "", []
        return True

    def rename(self, now: float) -> None:
        if not self.begin_names(now) and self.session.phase in (WAITING, RESULT):
            self.say(now, "Names are for two players", "Press 2 first")

    def entry_view(self):
        """What the screen shows while typing: (prompt, text so far, what the first player typed) or None."""
        if self.entering is None:
            return None
        done = f"Player 1: {self._typed[0] or self.session.names[0]}" if self.entering == 1 else ""
        return f"Player {self.entering + 1}, type your name", self.buffer, done

    def type_key(self, now: float, key: int) -> bool:
        """Feed one key code while names are being typed. True if the key was used."""
        if self.entering is None:
            return False
        if key in (13, 10):                                  # Enter
            self._typed.append(self.buffer)
            if self.entering == 0:
                self.entering, self.buffer = 1, ""
            else:
                self._finish_names(now)
        elif key == 27:                                      # Esc: keep the names as they are
            self.entering, self.buffer, self.names_set = None, "", True
            self.say(now, "Names unchanged")
        elif key in (8, 127):                                # Backspace
            self.buffer = self.buffer[:-1]
        elif 32 <= key <= 126 and len(self.buffer) < MAX_NAME and not (key == 32 and not self.buffer):
            self.buffer += chr(key)
        else:
            return False
        return True

    def _finish_names(self, now: float) -> None:
        self.session.set_names(self._typed[0], self._typed[1])
        self.entering, self.buffer, self.names_set = None, "", True
        a, b = self.session.player_names
        self.say(now, f"{a} vs {b}", "Zoom to start")

    def set_mode(self, now: float, mode: str) -> None:
        if not self.session.set_mode(mode):
            return
        if mode == TWO and not self.names_set:
            self.begin_names(now)
        else:
            self.say(now, "One player: duel the Spirit" if mode == SOLO else "Two players: pass the camera")

    def start(self, now: float) -> None:
        if self.entering is not None:        # a zoom while someone is typing their name does not start anything
            self.det.reset()
            self.cap.reset()
            return
        was = self.session.phase
        if not self.session.start(now):
            if was == HANDOVER:              # too early: the camera is still changing hands, zoom again
                self.det.reset()
                self.cap.reset()
            return
        if self.det.phase != READY:      # started with the keyboard: skip the zoom
            self.det.start_ready()
        self.cap.reset()
        if self.session.match_mode == TWO and was != HANDOVER:
            self.say(now, f"{self.session.drafter_name} drafts first", "Draw the sigil of the card you want")
        elif self.session.match_mode == TWO:
            self.say(now, f"{self.session.drafter_name}: draw the sigil of the card you want")
        else:
            self.say(now, "Draw the sigil of the card you want")

    def pick(self, now: float, index: int) -> None:
        if self.session.select(index):
            self.say(now, f"{self.session.offer[index].label} picked", "Fist to lock in, or draw another sigil to change")

    def lock(self, now: float) -> None:
        if self.session.phase != DRAFT:
            return
        if self.session.selected is None:
            self.say(now, "Draw a sigil first")
            return
        name = self.session.offer[self.session.selected].label
        self.session.lock(now)
        self.say(now, f"{name} locked in")

    def handle_key(self, now: float, key: int) -> str:
        """The keyboard shortcuts. Returns "quit", "reset" (back to a fresh start screen) or "".
        While names are being typed every key goes into the name box, so typing a "q" never quits."""
        if self.entering is not None:
            self.type_key(now, key)
            return ""
        if key in (ord("q"), 27):
            return "quit"
        if key == ord("s"):
            self.start(now)
        elif key in (ord("1"), ord("2")) and self.session.phase in (WAITING, RESULT):
            self.set_mode(now, SOLO if key == ord("1") else TWO)
        elif key in (ord("1"), ord("2"), ord("3")):
            self.pick(now, key - ord("1"))
        elif key in (32, 13):
            self.lock(now)
        elif key == ord("n"):
            self.rename(now)
        elif key == ord("r"):
            return "reset"
        return ""

    def on_stroke(self, now: float, points) -> None:
        if self.session.phase != DRAFT:
            return
        offer = self.session.offer
        t0 = time.perf_counter()
        res = self.rec.classify(points, [c.title for c in offer])
        self.stroke_report = {"recognize_ms": round((time.perf_counter() - t0) * 1000.0, 2), "label": res.label,
                              "best": res.best_label, "score": round(res.score, 3), "offer": [c.title for c in offer]}
        self.last_stroke, self.last_stroke_at, self.last_ok = points, now, res.label is not None
        if res.label is None:
            self.say(now, "Not recognized, try again", f"closest: {res.best_label} ({res.score:.2f})" if res.best_label else "")
        else:
            self.pick(now, [c.title for c in offer].index(res.label))
            self.detail += f"   ({res.score:.2f})"

    def update(self, now: float, t_ms: float, hand) -> None:
        """Call once per frame with the tracked hand (or None)."""
        self.stroke_report = None
        state = self.det.update(t_ms, hand)
        stroke = self.cap.update(t_ms, state)
        if "start" in state.events:
            self.start(now)
        if stroke:
            self.on_stroke(now, stroke.points)
            if self.stroke_report is not None:
                self.stroke_report["drawn_ms"] = stroke.t_last_point
                self.stroke_report["points"] = len(stroke.points)
        if "lock" in state.events:
            self.lock(now)
        if self.det.phase == LOCKED and self.session.phase == DRAFT:
            self.det.start_ready()   # ready for the next pick
            self.cap.reset()
        self.session.tick(now)
        if self.session.phase in (RESULT, HANDOVER) and self._was_phase != self.session.phase:
            self.det.reset()         # wait for a zoom (to play again, or for the next player to begin)
            self.cap.reset()
        self._was_phase = self.session.phase


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--camera", type=int)
    ap.add_argument("--shapes", default="data/sigils.jsonl", help="recorded sigil drawings to learn from (used if the file exists)")
    ap.add_argument("--seconds", type=float, default=25.0, help="time per pick")
    ap.add_argument("--two-player", action="store_true", help="start with two players selected")
    ap.add_argument("--log-timing", metavar="FILE", help="write per-frame timings to FILE (for evaluation.report)")
    args = ap.parse_args()

    cfg = load_config(args.config)
    rec = SigilRecognizer()
    if args.shapes and os.path.exists(args.shapes):
        known = set(rec.names())
        for label, pts in load_shapes(args.shapes):
            if label in known:
                rec.add_template(label, pts)
        print(f"Learned from your drawings in {args.shapes}")
    game = Game(MatchSession(pick_seconds=args.seconds, mode=TWO if args.two_player else SOLO), rec,
                GestureConfig.from_dict(cfg.get("gestures")))
    game.begin_names(0.0)        # only does something when two players are selected
    art = CardArt()
    tracker = HandTracker(cfg["model_path"], max_hands=cfg["max_hands"])
    camera = Camera(args.camera if args.camera is not None else cfg["camera_index"], cfg["resolution"], cfg["fps"],
                    cfg["mirror"], cfg["fit"])
    log = open(args.log_timing, "w", encoding="utf-8") if args.log_timing else None
    if log:
        log.write(json.dumps({"header": {"resolution": list(cfg["resolution"]), "fps_target": cfg["fps"],
                                         "templates": sum(len(v) for v in rec._templates.values())}}) + "\n")
    start = time.time()
    try:
        while True:
            t_loop = time.perf_counter()
            frame = camera.read()
            if frame is None:
                break
            t_cam = time.perf_counter()
            now = time.time() - start
            hands = tracker.detect(frame, now * 1000.0)
            t_det = time.perf_counter()
            game.update(now, now * 1000.0, hands[0] if hands else None)
            t_upd = time.perf_counter()
            report = game.stroke_report

            if game.session.phase in (WAITING, DRAFT):
                for h in hands:
                    draw_hand(frame, h)
                draw_trail(frame, game.cap.live_points)
                if game.last_stroke and now - game.last_stroke_at < 1.5:
                    draw_trail(frame, game.last_stroke, color=(120, 255, 120) if game.last_ok else (90, 90, 235),
                               alpha=1.0 - (now - game.last_stroke_at) / 1.5)
            message, detail = game.current_message(now)
            cv2.imshow(WINDOW, render(frame, game.session, now, art, message, detail, game.entry_view()))
            key = cv2.waitKey(1) & 0xFF
            if log:
                t_end = time.perf_counter()
                log.write(json.dumps({"t": round(now, 3), "camera_ms": round((t_cam - t_loop) * 1e3, 2),
                                      "detect_ms": round((t_det - t_cam) * 1e3, 2), "game_ms": round((t_upd - t_det) * 1e3, 2),
                                      "draw_ms": round((t_end - t_upd) * 1e3, 2), "hand": bool(hands),
                                      "phase": game.session.phase}) + "\n")
                if report:
                    # from the moment the hand finished the shape to this frame being on screen
                    report["latency_ms"] = round((time.time() - start) * 1000.0 - report.pop("drawn_ms"), 1)
                    log.write(json.dumps({"t": round(now, 3), "stroke": report}) + "\n")
            action = game.handle_key(now, key)
            if action == "quit":
                break
            if action == "reset":
                names, names_set = game.session.player_names, game.names_set
                game = Game(MatchSession(pick_seconds=args.seconds, mode=game.session.mode), rec,
                            GestureConfig.from_dict(cfg.get("gestures")))
                game.session.set_names(*names)
                game.names_set = names_set
    finally:
        if log:
            log.close()
            print(f"Timing saved to {args.log_timing}. Summarize with:  python -m evaluation.report {args.log_timing}")
        camera.release()
        tracker.close()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
