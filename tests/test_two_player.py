"""Two players passing the camera: the match rules, with made-up clock times."""
import pytest

from game.cards import CardType
from game.session import DRAFT, HANDOVER, RESULT, REVEAL, SOLO, TWO, WAITING, MatchSession


def draft_five(s, now):
    """Pick offer[0] five times. Returns (the five cards, the new time)."""
    cards = []
    for _ in range(5):
        assert s.select(0)
        cards.append(s.offer[0])
        now += 1.0
        assert s.lock(now)
    return cards, now


def play_two_players(s, now=0.0):
    """Both players draft and the reveal runs out. Returns ([player 1 cards, player 2 cards], time)."""
    assert s.start(now)
    by_player = [None, None]
    by_player[s.drafter], now = draft_five(s, now)
    now += s.handover_seconds
    assert s.start(now)
    by_player[s.drafter], now = draft_five(s, now)
    for _ in range(20):
        now += s.reveal_seconds
        s.tick(now)
    assert s.phase == RESULT
    return by_player, now


def seed_where_first_is(first):
    for seed in range(200):
        s = MatchSession(seed=seed, mode=TWO)
        s.start(0.0)
        if s.drafter == first:
            return seed
    raise AssertionError("no seed found")


def test_solo_is_the_default_and_names_follow_the_mode():
    s = MatchSession(seed=1)
    assert s.mode == SOLO and s.names == ("You", "Spirit")
    assert MatchSession(seed=1, mode=TWO).names == ("Player 1", "Player 2")


def test_the_mode_can_only_change_between_matches():
    s = MatchSession(seed=1)
    assert s.set_mode(TWO) and s.names == ("Player 1", "Player 2")
    assert not s.set_mode("three")
    s.start(0.0)
    assert not s.set_mode(SOLO) and s.mode == TWO
    with pytest.raises(ValueError):
        MatchSession(mode="three")


def test_changing_the_mode_on_the_result_screen_keeps_the_finished_match_labelled_correctly():
    s = MatchSession(seed=2, mode=TWO, reveal_seconds=0.1)
    play_two_players(s)
    assert s.set_mode(SOLO)
    assert s.names == ("Player 1", "Player 2")        # still the match just played
    assert s.start(100.0)
    assert s.names == ("You", "Spirit") and s.phase == DRAFT


def test_the_first_player_drafts_alone_then_the_camera_is_handed_over():
    s = MatchSession(seed=3, mode=TWO)
    s.start(0.0)
    first = s.drafter
    assert s.phase == DRAFT and len(s.offer) == 3 and s.turn == 1
    _, now = draft_five(s, 0.0)
    assert s.phase == HANDOVER and s.drafter == first
    assert s.next_drafter_name == s.names[1 - first]


def test_a_handover_shows_nothing_about_the_first_players_draft():
    s = MatchSession(seed=3, mode=TWO)
    s.start(0.0)
    draft_five(s, 0.0)
    assert s.phase == HANDOVER
    assert s.offer == [] and s.picks == [] and s.selected is None
    assert s.result is None and s.shown_slots == [] and s.winner is None
    assert s.aura == (100, 100)
    assert not s.select(0) and not s.lock(50.0)


def test_nothing_runs_out_during_a_handover():
    s = MatchSession(seed=3, mode=TWO)
    s.start(0.0)
    _, now = draft_five(s, 0.0)
    assert s.time_left(now + 5) == 0.0
    s.tick(now + 100000.0)
    assert s.phase == HANDOVER and s.picks == []


def test_the_second_player_cannot_start_until_the_camera_has_changed_hands():
    s = MatchSession(seed=3, mode=TWO, handover_seconds=2.0)
    s.start(0.0)
    _, now = draft_five(s, 0.0)
    assert s.handover_wait(now) == 2.0
    assert not s.start(now + 1.0) and s.phase == HANDOVER
    assert s.start(now + 2.0) and s.phase == DRAFT


def test_the_second_player_starts_with_their_own_offer_empty_slots_and_a_fresh_timer():
    s = MatchSession(seed=3, mode=TWO, pick_seconds=25.0)
    s.start(0.0)
    first = s.drafter
    _, now = draft_five(s, 0.0)
    assert s.start(now + 60.0)                       # they take their time stepping up: the timer starts now
    assert s.drafter == 1 - first and s.drafter_name == s.names[1 - first]
    assert len(s.offer) == 3 and s.picks == [] and s.turn == 1
    assert s.time_left(now + 60.0) == 25.0


def test_each_players_timer_runs_out_into_a_fizzle():
    s = MatchSession(seed=3, mode=TWO, pick_seconds=5.0)
    s.start(0.0)
    s.tick(5.0)
    assert [c.type for c in s.picks] == [CardType.FIZZLE]
    for i in range(2, 6):
        s.tick(5.0 * i)
    assert s.phase == HANDOVER
    assert s.start(100.0)
    s.tick(105.0)
    assert [c.type for c in s.picks] == [CardType.FIZZLE]


def test_after_the_second_draft_both_sets_are_revealed_slot_by_slot():
    s = MatchSession(seed=4, mode=TWO, reveal_seconds=2.0)
    s.start(0.0)
    _, now = draft_five(s, 0.0)
    s.start(now + 2.0)
    _, now = draft_five(s, now + 2.0)
    assert s.phase == REVEAL and s.shown_slots == [] and s.aura == (100, 100)
    for i in range(1, len(s.result.slots) + 1):
        now += 2.0
        s.tick(now)
        assert len(s.shown_slots) == i
    s.tick(now + 2.0)
    assert s.phase == RESULT and s.winner == s.result.winner


@pytest.mark.parametrize("first", [0, 1])
def test_each_player_gets_their_own_cards_whoever_drafted_first(first):
    s = MatchSession(seed=seed_where_first_is(first), mode=TWO, reveal_seconds=0.1)
    by_player, _ = play_two_players(s)
    assert s.names == ("Player 1", "Player 2")
    for i, slot in enumerate(s.result.slots):
        assert slot.cards[0] == by_player[0][i] and slot.cards[1] == by_player[1][i]


def test_the_first_drafter_is_a_coin_flip_the_first_time_then_alternates():
    firsts = set()
    for seed in range(40):
        s = MatchSession(seed=seed, mode=TWO)
        s.start(0.0)
        firsts.add(s.drafter)
    assert firsts == {0, 1}
    s = MatchSession(seed=5, mode=TWO, reveal_seconds=0.1)
    s.start(0.0)
    order = [s.drafter]
    now = 0.0
    for _ in range(3):
        _, now = draft_five(s, now)
        now += s.handover_seconds
        s.start(now)
        _, now = draft_five(s, now)
        for _ in range(20):
            now += 1.0
            s.tick(now)
        assert s.start(now)
        order.append(s.drafter)
    assert order[1] == 1 - order[0] and order[2] == order[0] and order[3] == order[1]


def test_the_same_seed_gives_the_same_two_player_match():
    a, b = MatchSession(seed=9, mode=TWO, reveal_seconds=0.1), MatchSession(seed=9, mode=TWO, reveal_seconds=0.1)
    pa, _ = play_two_players(a)
    pb, _ = play_two_players(b)
    assert pa == pb and a.result.aura == b.result.aura


def test_solo_still_has_no_handover_after_a_two_player_match():
    s = MatchSession(seed=6, mode=TWO, reveal_seconds=0.1)
    _, now = play_two_players(s)
    s.set_mode(SOLO)
    s.start(now)
    assert s.drafter == 0 and s.phase == DRAFT
    draft_five(s, now)
    assert s.phase == REVEAL                           # straight to the reveal against the Spirit
    assert all(slot.cards[1].type != CardType.FIZZLE for slot in s.result.slots)


# ---- typed names and the recap ----------------------------------------------------------------

def test_names_are_trimmed_collapsed_and_cut_to_twelve_letters():
    s = MatchSession(seed=1, mode=TWO)
    assert s.set_names("   Anusha   ", "  Anjali   Paliyam-Long  ")
    assert s.player_names == ("Anusha", "Anjali Paliy")
    assert all(len(n) <= 12 for n in s.player_names)


def test_a_blank_name_falls_back_to_the_default_and_a_duplicate_gets_a_number():
    s = MatchSession(seed=1, mode=TWO)
    s.set_names("", "   ")
    assert s.player_names == ("Player 1", "Player 2")
    s.set_names("Ana", "ana")
    assert s.player_names == ("Ana", "ana 2")
    s.set_names("Maximilian-ab", "maximilian-ab")        # long duplicate: the result still fits
    assert len(s.player_names[1]) <= 12 and s.player_names[0].lower() != s.player_names[1].lower()


def test_names_show_up_everywhere_the_session_names_a_player():
    s = MatchSession(seed=3, mode=TWO)
    s.set_names("Ana", "Bo")
    assert s.names == ("Ana", "Bo")
    s.start(0.0)
    assert s.drafter_name == s.names[s.drafter]
    draft_five(s, 0.0)
    assert s.next_drafter_name == s.names[1 - s.drafter]


def test_names_cannot_change_during_a_match_and_do_not_relabel_a_finished_one():
    s = MatchSession(seed=3, mode=TWO, reveal_seconds=0.1)
    s.set_names("Ana", "Bo")
    s.start(0.0)
    assert not s.set_names("Cy", "Di") and s.names == ("Ana", "Bo")
    draft_five(s, 0.0)
    assert not s.set_names("Cy", "Di")
    assert s.start(100.0)
    draft_five(s, 100.0)
    for i in range(20):
        s.tick(200.0 + i)
    assert s.phase == RESULT and s.set_names("Cy", "Di")
    assert s.names == ("Ana", "Bo") and s.recap.summary[0].startswith("Ana:")
    s.start(500.0)
    assert s.names == ("Cy", "Di")


def test_solo_always_calls_the_players_you_and_the_spirit():
    s = MatchSession(seed=3)
    s.set_names("Ana", "Bo")
    s.start(0.0)
    assert s.names == ("You", "Spirit")


def test_the_recap_appears_with_the_result_and_uses_the_typed_names():
    s = MatchSession(seed=4, mode=TWO, reveal_seconds=0.1)
    s.set_names("Ana", "Bo")
    assert s.recap is None
    play_two_players(s)
    assert s.phase == RESULT and s.recap is not None
    assert len(s.recap.slots) == len(s.result.slots)
    w = s.result.winner
    expected = "Draw" if w is None else f"{s.names[w]} won by"
    assert s.recap.headline.startswith(expected)
    s.start(500.0)
    assert s.recap is None
