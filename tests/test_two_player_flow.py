"""Two players passing the camera, driven by made-up hands: gestures -> strokes -> sigils -> match."""
import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from game.session import DRAFT, HANDOVER, RESULT, REVEAL, SOLO, TWO, WAITING, MatchSession
from recognition.sigils import SigilRecognizer
from tests.test_game_flow import DT, Player
from tracking.gestures import WAITING as DET_WAITING
from ui.play import Game
from ui.screen import H, W, CardArt, render


class TwoPlayers(Player):
    def __init__(self, seed=3, handover_seconds=1.0):
        super().__init__(seed=seed)
        self.game = Game(MatchSession(seed=seed, pick_seconds=30.0, reveal_seconds=0.5, mode=TWO,
                                      handover_seconds=handover_seconds), SigilRecognizer())

    def draft_five(self):
        chosen = []
        for turn in range(5):
            target = self.game.session.offer[turn % 3]
            self.draw(target.title)
            self.fist()
            chosen.append(target)
        return chosen


def test_zoom_starts_the_first_player_and_says_who_goes_first():
    p = TwoPlayers()
    p.zoom()
    s = p.game.session
    assert s.phase == DRAFT and len(s.offer) == 3
    assert p.game.message == f"{s.drafter_name} drafts first"


def test_a_full_two_player_match_by_gestures():
    p = TwoPlayers()
    p.zoom()
    s = p.game.session
    first = s.drafter
    by_player = [None, None]
    by_player[first] = p.draft_five()
    assert s.phase == HANDOVER and s.picks == [] and s.offer == []
    assert p.game.det.phase == DET_WAITING          # a zoom is needed, a stray pinch cannot start anything
    p.feed([None] * int(1.5 / DT))
    p.zoom()
    assert s.phase == DRAFT and s.drafter == 1 - first and s.picks == []
    assert p.game.message == f"{s.drafter_name}: draw the sigil of the card you want"
    by_player[s.drafter] = p.draft_five()
    assert s.phase == REVEAL
    p.feed([None] * int(8 / DT))
    assert s.phase == RESULT
    for i, slot in enumerate(s.result.slots):
        assert slot.cards[0] == by_player[0][i] and slot.cards[1] == by_player[1][i]
    p.zoom()
    assert s.phase == DRAFT and s.drafter == 1 - first      # rematch: the other player goes first


def test_drawing_during_a_handover_changes_nothing():
    p = TwoPlayers(handover_seconds=100.0)
    p.zoom()
    p.draft_five()
    s = p.game.session
    p.draw("Slash")
    p.fist()
    assert s.phase == HANDOVER and s.picks == [] and s.selected is None


def test_a_zoom_that_comes_too_early_is_ignored_and_the_next_zoom_still_works():
    p = TwoPlayers(handover_seconds=6.0)
    p.zoom()
    p.draft_five()
    s = p.game.session
    p.zoom()                                         # the first player's hand is still up
    assert s.phase == HANDOVER
    assert p.game.det.phase == DET_WAITING           # not stuck: the detector is ready for another zoom
    p.feed([None] * int(7 / DT))
    p.zoom()
    assert s.phase == DRAFT


def test_the_mode_key_works_only_between_matches():
    p = TwoPlayers()
    p.game.set_mode(p.now, SOLO)
    assert p.game.session.mode == SOLO and "One player" in p.game.message
    p.game.set_mode(p.now, TWO)
    assert "Two players" in p.game.message
    p.zoom()
    p.game.say(p.now, "")
    p.game.set_mode(p.now, SOLO)
    assert p.game.session.mode == TWO and p.game.message == ""


def test_every_two_player_phase_renders_a_full_picture():
    art = CardArt()
    frame = np.zeros((480, 640, 3), np.uint8)
    p = TwoPlayers()
    s = p.game.session
    shots = [render(frame, s, p.now, art)]                      # menu
    p.zoom()
    shots.append(render(frame, s, p.now, art, *p.game.current_message(p.now)))   # first player drafting
    p.draft_five()
    shots.append(render(frame, s, p.now, art))                  # handover
    p.feed([None] * int(1.5 / DT))
    shots.append(render(frame, s, p.now, art))                  # handover, ready
    p.zoom()
    p.draft_five()
    p.feed([None] * int(1.2 / DT))
    shots.append(render(frame, s, p.now, art))                  # reveal
    p.feed([None] * int(8 / DT))
    assert s.phase == RESULT
    shots.append(render(frame, s, p.now, art))                  # result
    assert all(x.shape == (H, W, 3) for x in shots)


def test_the_handover_picture_does_not_depend_on_what_the_first_player_picked():
    """Two different first drafts must give the same handover screen: nothing leaks onto it."""
    art = CardArt()
    frame = np.full((480, 640, 3), 90, np.uint8)
    shots = []
    for pick_index in (0, 2):
        p = TwoPlayers(seed=3)
        p.zoom()
        s = p.game.session
        for _ in range(5):
            p.draw(s.offer[pick_index].title)
            p.fist()
        assert s.phase == HANDOVER
        p.game.message = ""
        shots.append(render(frame, s, 0.0, art, "", ""))
    assert np.array_equal(shots[0], shots[1])
