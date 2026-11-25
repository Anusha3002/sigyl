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
    p.game.names_set = True                          # names already typed: no name box this time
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


# ---- typing names ----------------------------------------------------------------------------

def type_text(game, now, text):
    for ch in text:
        game.type_key(now, ord(ch))


def test_choosing_two_players_asks_for_both_names_then_shows_them():
    p = TwoPlayers()
    g = p.game
    g.set_mode(p.now, SOLO)
    g.set_mode(p.now, TWO)
    assert g.entry_view() == ("Player 1, type your name", "", "")
    type_text(g, p.now, "Ana")
    assert g.entry_view()[1] == "Ana"
    g.type_key(p.now, 13)
    assert g.entry_view() == ("Player 2, type your name", "", "Player 1: Ana")
    type_text(g, p.now, "Bo")
    g.type_key(p.now, 13)
    assert g.entry_view() is None and g.session.player_names == ("Ana", "Bo") and g.names_set
    assert g.message == "Ana vs Bo"


def test_typing_keys_are_not_shortcuts_while_a_name_is_being_typed():
    p = TwoPlayers()
    g = p.game
    g.begin_names(p.now)
    for ch in "qsr n123 ":
        assert g.handle_key(p.now, ord(ch)) == ""
    assert g.session.phase == WAITING and g.entering == 0
    assert g.buffer == "qsr n123 "
    assert g.handle_key(p.now, 27) == ""                 # Esc leaves the name box, it does not quit
    assert g.entering is None and g.handle_key(p.now, 27) == "quit"


def test_the_name_box_edits_limits_and_ignores_odd_keys():
    p = TwoPlayers()
    g = p.game
    g.begin_names(p.now)
    assert not g.type_key(p.now, ord(" ")) and g.buffer == ""         # no leading space
    type_text(g, p.now, "Ab")
    g.type_key(p.now, 127)
    assert g.buffer == "A"
    g.type_key(p.now, 8)
    g.type_key(p.now, 8)
    assert g.buffer == ""
    type_text(g, p.now, "x" * 20)
    assert len(g.buffer) == 12
    for odd in (255, 0, 3, 200):
        assert not g.type_key(p.now, odd)
    assert len(g.buffer) == 12


def test_empty_names_keep_the_defaults_and_escape_keeps_what_was_there():
    p = TwoPlayers()
    g = p.game
    g.begin_names(p.now)
    g.type_key(p.now, 13)
    g.type_key(p.now, 13)
    assert g.session.player_names == ("Player 1", "Player 2")
    g.session.set_names("Ana", "Bo")
    g.begin_names(p.now)
    type_text(g, p.now, "Zed")
    g.type_key(p.now, 27)
    assert g.session.player_names == ("Ana", "Bo") and g.entering is None


def test_a_zoom_while_someone_is_typing_does_not_start_the_match():
    p = TwoPlayers()
    p.game.begin_names(p.now)
    p.zoom()
    assert p.game.session.phase == WAITING and p.game.entering == 0
    assert p.game.det.phase == DET_WAITING                 # and the next zoom still works
    type_text(p.game, p.now, "A")
    p.game.type_key(p.now, 13)
    p.game.type_key(p.now, 13)
    p.zoom()
    assert p.game.session.phase == DRAFT


def test_the_n_key_retypes_names_only_in_two_player_mode_and_only_between_matches():
    p = TwoPlayers()
    g = p.game
    g.names_set = True
    assert g.handle_key(p.now, ord("n")) == "" and g.entering == 0
    g.type_key(p.now, 27)
    g.set_mode(p.now, SOLO)
    g.handle_key(p.now, ord("n"))
    assert g.entering is None and "two players" in g.message.lower()
    g.set_mode(p.now, TWO)
    p.zoom()
    g.handle_key(p.now, ord("n"))
    assert g.entering is None                               # not during a match


def test_a_two_player_match_uses_the_typed_names_in_the_messages_and_the_recap():
    p = TwoPlayers()
    p.game.session.set_names("Ana", "Bo")
    p.zoom()
    s = p.game.session
    assert p.game.message == f"{s.drafter_name} drafts first" and s.drafter_name in ("Ana", "Bo")
    p.draft_five()
    p.feed([None] * int(1.5 / DT))
    p.zoom()
    assert p.game.message.startswith(s.drafter_name) and s.drafter_name in ("Ana", "Bo")
    p.draft_five()
    p.feed([None] * int(8 / DT))
    assert s.phase == RESULT and s.recap.summary[0].startswith("Ana:") and s.recap.summary[1].startswith("Bo:")


def test_name_entry_the_menu_and_the_recap_screen_render_with_long_names():
    art = CardArt()
    frame = np.zeros((480, 640, 3), np.uint8)
    p = TwoPlayers()
    s = p.game.session
    s.set_names("Maximilian-ab", "Wolfgang-Amad")
    p.game.begin_names(p.now)
    type_text(p.game, p.now, "Maximilian-ab")
    shots = [render(frame, s, p.now, art, "", "", p.game.entry_view())]
    p.game.type_key(p.now, 13)
    shots.append(render(frame, s, p.now, art, "", "", p.game.entry_view()))
    p.game.type_key(p.now, 13)
    shots.append(render(frame, s, p.now, art))
    p.zoom()
    p.draft_five()
    p.feed([None] * int(1.5 / DT))
    p.zoom()
    p.draft_five()
    p.feed([None] * int(8 / DT))
    assert s.phase == RESULT
    shots.append(render(frame, s, p.now, art))
    assert all(x.shape == (H, W, 3) for x in shots)


def test_the_result_screen_renders_for_every_match_length_in_both_modes():
    art = CardArt()
    frame = np.zeros((480, 640, 3), np.uint8)
    for seed in range(30):
        for mode in (SOLO, TWO):
            s = MatchSession(seed=seed, mode=mode, reveal_seconds=0.1)
            now = 0.0
            s.start(now)
            for _ in range(5 if mode == SOLO else 10):
                if s.phase == DRAFT:
                    s.select(0)
                    s.lock(now)
                elif s.phase == HANDOVER:
                    now += 5
                    s.start(now)
                    s.select(0)
                    s.lock(now)
            for _ in range(30):
                now += 1
                s.tick(now)
            assert s.phase == RESULT
            assert render(frame, s, now, art).shape == (H, W, 3)
