"""One match, as a small state machine. Standard library only: no camera.

Two ways to play:
  solo  you (player 1) against the Spirit, a computer opponent.
  two   pass and play: player 1 and player 2 draft one after the other in front of the same camera,
        and neither sees the other's picks until the reveal. A coin flip decides who drafts first
        in the first match, then the order alternates.

Phases:  waiting --start--> draft (5 picks) --> reveal (slot by slot) --> result --start--> draft ...
Two players:  draft (first player) --> handover --start--> draft (second player) --> reveal

The screen calls:
  set_mode(mode)    1 or 2 players, while waiting or on the result screen
  start(now)        the zoom gesture (also begins the second player's turn after a handover)
  select(index)     a recognized sigil: highlight offer[index] (drawing another one changes it)
  lock(now)         the fist: commit the highlighted card (ignored when nothing is highlighted)
  tick(now)         every frame: handles the pick timer and the reveal pacing
`now` is a time in seconds from any clock, so tests can pass made-up times.
"""
import random
from typing import List, Optional, Tuple

from .bot import HeuristicBot
from .cards import FIZZLE, START_AURA, Card
from .draft import PICKS, Draft
from .match import MatchResult, SlotResult, resolve_match
from .recap import Recap, make_recap

WAITING, DRAFT, HANDOVER, REVEAL, RESULT = "waiting", "draft", "handover", "reveal", "result"
SOLO, TWO = "solo", "two"
NAMES = {SOLO: ("You", "Spirit"), TWO: ("Player 1", "Player 2")}
MAX_NAME = 12   # longest name a player can type


def clean_name(name: str) -> str:
    """Trim, collapse spaces and cut to MAX_NAME. May return "" (the caller then uses the default)."""
    return " ".join(name.split())[:MAX_NAME].strip()


class MatchSession:
    def __init__(self, seed: Optional[int] = None, pick_seconds: float = 25.0, reveal_seconds: float = 2.5,
                 mode: str = SOLO, handover_seconds: float = 2.0):
        if mode not in NAMES:
            raise ValueError(f"unknown mode: {mode}")
        self.pick_seconds = pick_seconds
        self.reveal_seconds = reveal_seconds
        self.handover_seconds = handover_seconds
        self.mode = mode              # what the next match will be
        self.player_names: Tuple[str, str] = NAMES[TWO]   # typed names for the next two-player match
        self._shown_names: Tuple[str, str] = NAMES[TWO]   # the names on screen for the current match
        self.recap: Optional[Recap] = None                # a plain-language summary, once the match is over
        self.match_mode = mode        # what the match on screen is
        self._seed = seed
        self._games = 0
        self.phase = WAITING
        self.selected: Optional[int] = None
        self.picks: List[Card] = []   # the picks of whoever is drafting right now
        self.result: Optional[MatchResult] = None
        self.revealed = 0          # how many slots of the result are shown so far
        self.drafter = 0           # 0 = you / player 1, 1 = player 2 (two-player only)
        self._first: Optional[int] = None   # who drafted first in the last two-player match
        self._drafts: List[Draft] = []      # [player 1, player 2 or the Spirit]
        self._draft: Optional[Draft] = None # the draft being played right now
        self._bot = None
        self._deadline = 0.0
        self._next_reveal = 0.0
        self._handover_ready_at = 0.0

    # ---- what the screen shows --------------------------------------------
    @property
    def names(self) -> Tuple[str, str]:
        return self._shown_names if self.match_mode == TWO else NAMES[SOLO]

    @property
    def drafter_name(self) -> str:
        return self.names[self.drafter]

    @property
    def next_drafter_name(self) -> str:
        """During a handover: who steps up next."""
        return self.names[1 - self.drafter] if self.phase == HANDOVER else self.names[self.drafter]

    @property
    def offer(self) -> List[Card]:
        return list(self._draft.offer) if self._draft and self.phase == DRAFT else []

    @property
    def turn(self) -> int:
        return len(self.picks) + 1 if self.phase == DRAFT else len(self.picks)

    def time_left(self, now: float) -> float:
        return max(0.0, self._deadline - now) if self.phase == DRAFT else 0.0

    def handover_wait(self, now: float) -> float:
        """Seconds until the next player is allowed to start (the camera has to change hands)."""
        return max(0.0, self._handover_ready_at - now) if self.phase == HANDOVER else 0.0

    @property
    def shown_slots(self) -> List[SlotResult]:
        return self.result.slots[:self.revealed] if self.result else []

    @property
    def aura(self):
        shown = self.shown_slots
        return shown[-1].aura if shown else (START_AURA, START_AURA)

    @property
    def winner(self) -> Optional[int]:
        """0 = you / player 1, 1 = the Spirit / player 2, None = draw. Only meaningful in the result phase."""
        return self.result.winner if self.result and self.phase == RESULT else None

    # ---- actions ----------------------------------------------------------
    def set_mode(self, mode: str) -> bool:
        """Choose one or two players for the next match (not while a match is on)."""
        if mode not in NAMES or self.phase not in (WAITING, RESULT):
            return False
        self.mode = mode
        if self.phase == WAITING:
            self.match_mode = mode
        return True

    def set_names(self, first: str, second: str) -> bool:
        """Names for the two players, used from the next match (or straight away while waiting)."""
        if self.phase not in (WAITING, RESULT):
            return False
        a = clean_name(first) or NAMES[TWO][0]
        b = clean_name(second) or NAMES[TWO][1]
        if a.lower() == b.lower():
            b = f"{b[:MAX_NAME - 2]} 2"
        self.player_names = (a, b)
        if self.phase == WAITING:
            self._shown_names = self.player_names
        return True

    def start(self, now: float) -> bool:
        if self.phase == HANDOVER:
            return self._begin_second_turn(now)
        if self.phase not in (WAITING, RESULT):
            return False
        seed = None if self._seed is None else self._seed + 2 * self._games
        self._games += 1
        self.match_mode = self.mode
        self._shown_names = self.player_names
        self.recap = None
        mine = Draft(seed)
        other = Draft(None if seed is None else seed + 1)
        self._drafts = [mine, other]
        if self.match_mode == SOLO:
            self._bot = HeuristicBot(None if seed is None else seed + 1)
            self.drafter = 0
        else:
            self._bot = None
            self._first = self._choose_first(seed)
            self.drafter = self._first
        self._draft = self._drafts[self.drafter]
        self.picks, self.result, self.revealed, self.selected = [], None, 0, None
        self.phase = DRAFT
        self._deadline = now + self.pick_seconds
        return True

    def select(self, index: int) -> bool:
        if self.phase != DRAFT or not 0 <= index < len(self._draft.offer):
            return False
        self.selected = index
        return True

    def lock(self, now: float) -> bool:
        if self.phase != DRAFT or self.selected is None:
            return False
        self._commit(now)
        return True

    def tick(self, now: float) -> None:
        if self.phase == DRAFT and now >= self._deadline:
            self._commit(now)  # takes the highlighted card, or a Fizzle if none
        elif self.phase == REVEAL and now >= self._next_reveal:
            if self.revealed < len(self.result.slots):
                self.revealed += 1
                self._next_reveal = now + self.reveal_seconds
            else:
                self.phase = RESULT
                self.recap = make_recap(self.result, self.names)

    # ---- internals --------------------------------------------------------
    def _choose_first(self, seed: Optional[int]) -> int:
        """A coin flip the first time, then the other player goes first each rematch."""
        if self._first is not None:
            return 1 - self._first
        return random.Random(seed).randrange(2)

    def _begin_second_turn(self, now: float) -> bool:
        if now < self._handover_ready_at:
            return False
        self.drafter = 1 - self.drafter
        self._draft = self._drafts[self.drafter]
        self.picks, self.selected = [], None
        self.phase = DRAFT
        self._deadline = now + self.pick_seconds
        return True

    def _commit(self, now: float) -> None:
        card = self._draft.pick(self.selected) if self.selected is not None else self._draft.fizzle()
        self.picks.append(card)
        self.selected = None
        if self.match_mode == SOLO:
            spirit = self._drafts[1]
            idx = self._bot.pick_index(spirit)
            spirit.fizzle() if idx is None else spirit.pick(idx)
        if len(self.picks) < PICKS:
            self._deadline = now + self.pick_seconds
        elif self.match_mode == TWO and self.drafter == self._first:
            # the first player is done: hide everything until the second player has drafted
            self.picks = []
            self.phase = HANDOVER
            self._handover_ready_at = now + self.handover_seconds
        else:
            self.result = resolve_match(self._drafts[0].sequence(), self._drafts[1].sequence())
            self.phase = REVEAL
            self.revealed = 0
            self._next_reveal = now + 1.0
