"""The plain-language recap of a finished match."""
import itertools

import pytest

from game.bot import HeuristicBot
from game.cards import Card, CardType
from game.draft import Draft
from game.match import resolve_match, resolve_slot
from game.recap import describe_slot, make_recap

NAMES = ("Ana", "Bo")
START = (100, 100)


def card(kind, value=0, title=None):
    return Card(kind, value, title or kind.value.capitalize())


def slot_of(a, b, surge=(0, 0)):
    return resolve_slot(1, a, b, START, surge)


EXAMPLES = {
    CardType.ATTACK: card(CardType.ATTACK, 40, "Rake"),
    CardType.DEFENSE: card(CardType.DEFENSE, 40, "Ring"),
    CardType.HEAL: card(CardType.HEAL, 30, "Mend"),
    CardType.MIRROR: card(CardType.MIRROR, 0, "Hourglass"),
    CardType.VANISH: card(CardType.VANISH, 0, "Fade"),
    CardType.CHARM: card(CardType.CHARM, 0, "Heart"),
    CardType.SURGE: card(CardType.SURGE, 0, "Rise"),
    CardType.FIZZLE: card(CardType.FIZZLE),
}


def test_a_defense_blocking_an_attack_says_who_blocked_what():
    text = describe_slot(slot_of(EXAMPLES[CardType.DEFENSE], EXAMPLES[CardType.ATTACK]), NAMES)
    assert text == "Ana's Ring blocked half of Bo's Rake."


def test_two_attacks_both_land():
    a, b = card(CardType.ATTACK, 30, "Slash"), card(CardType.ATTACK, 20, "Fang")
    assert describe_slot(slot_of(a, b), NAMES) == "Ana's Slash and Bo's Fang both landed."


def test_a_mirror_reflects_the_attack_back():
    text = describe_slot(slot_of(EXAMPLES[CardType.ATTACK], EXAMPLES[CardType.MIRROR]), NAMES)
    assert text == "Bo's Hourglass reflected Ana's Rake back."


def test_vanish_cancels_both_cards_whoever_played_it():
    text = describe_slot(slot_of(EXAMPLES[CardType.ATTACK], EXAMPLES[CardType.VANISH]), NAMES)
    assert text == "Bo played Fade: both cards cancelled."
    both = describe_slot(slot_of(EXAMPLES[CardType.VANISH], EXAMPLES[CardType.VANISH]), NAMES)
    assert both == "Both players played Vanish: both cards cancelled."


def test_heal_charm_surge_and_a_timeout_are_described():
    text = describe_slot(slot_of(EXAMPLES[CardType.HEAL], EXAMPLES[CardType.CHARM]), NAMES)
    assert text == "Ana healed with Mend; Bo stole 20 aura with Heart."
    text = describe_slot(slot_of(EXAMPLES[CardType.SURGE], EXAMPLES[CardType.FIZZLE]), NAMES)
    assert text == "Ana's Rise boosts their next attack; Bo ran out of time."
    both = describe_slot(slot_of(EXAMPLES[CardType.FIZZLE], EXAMPLES[CardType.FIZZLE]), NAMES)
    assert both.startswith("Neither player")


def test_a_surge_boost_is_mentioned():
    text = describe_slot(slot_of(EXAMPLES[CardType.ATTACK], EXAMPLES[CardType.DEFENSE], surge=(20, 0)), NAMES)
    assert text.endswith("A Surge boosted an attack.")


def test_every_pair_of_card_types_gets_a_sentence_naming_the_cards_that_did_something():
    for ta, tb in itertools.product(EXAMPLES, repeat=2):
        a, b = EXAMPLES[ta], EXAMPLES[tb]
        text = describe_slot(slot_of(a, b), NAMES)
        assert text.endswith(".") and "None" not in text, (ta, tb, text)
        if CardType.VANISH not in (ta, tb) and CardType.ATTACK in (ta, tb):
            attack = a if ta == CardType.ATTACK else b
            assert attack.label in text, (ta, tb, text)


def test_a_name_that_starts_lowercase_still_gives_a_capital_at_the_start():
    text = describe_slot(slot_of(EXAMPLES[CardType.HEAL], EXAMPLES[CardType.FIZZLE]), ("ana", "bo"))
    assert text[0] == "A"


def test_headline_for_a_win_a_draw_and_a_knockout():
    atk = card(CardType.ATTACK, 50, "Spear")
    hit = card(CardType.ATTACK, 50, "Spear")
    wall = card(CardType.DEFENSE, 10, "Wall")
    r = resolve_match([hit] * 2, [wall] * 2)
    assert make_recap(r, NAMES).headline == "Ana won by 90 aura"
    drawn = resolve_match([wall] * 5, [wall] * 5)
    assert make_recap(drawn, NAMES).headline == "Draw: both finished on 100 aura"
    ko = resolve_match([atk, atk, atk, atk], [card(CardType.FIZZLE)] * 4)
    assert make_recap(ko, NAMES).headline == f"Ana won by knockout in slot {len(ko.slots)}"


def test_both_knocked_out_is_a_draw():
    boom = card(CardType.ATTACK, 50, "Spear")
    r = resolve_match([boom, boom, boom], [boom, boom, boom])
    assert r.winner is None and r.aura == (0, 0)
    assert make_recap(r, NAMES).headline == "Draw: both players were knocked out"


@pytest.mark.parametrize("seed", range(40))
def test_the_totals_always_add_up_to_the_final_aura(seed):
    bot = HeuristicBot(seed, noise=30.0)
    seqs = [bot.play_draft(Draft(seed * 2 + i)) for i in (0, 1)]
    result = resolve_match(*seqs)
    recap = make_recap(result, NAMES)
    for i in (0, 1):
        assert 100 - recap.lost[i] + recap.gained[i] == result.aura[i]
    assert len(recap.slots) == len(result.slots)
    assert recap.summary[0].startswith("Ana: lost")


def test_the_summary_points_at_the_biggest_slot_and_counts_quiet_slots():
    quiet_a, quiet_b = card(CardType.DEFENSE, 10, "Wall"), card(CardType.DEFENSE, 20, "Shield")
    big = card(CardType.ATTACK, 50, "Spear")
    r = resolve_match([quiet_a, big, quiet_a], [quiet_b, quiet_b, quiet_b])
    summary = make_recap(r, NAMES).summary
    assert "Nothing changed in 2 slots" in summary
    assert "Biggest slot: 2 (Spear vs Shield)" in summary


def test_in_a_one_player_match_the_player_is_called_your_not_yous():
    you = ("You", "Spirit")
    text = describe_slot(slot_of(EXAMPLES[CardType.DEFENSE], EXAMPLES[CardType.ATTACK]), you)
    assert text == "Your Ring blocked half of Spirit's Rake."
    text = describe_slot(slot_of(EXAMPLES[CardType.ATTACK], EXAMPLES[CardType.DEFENSE]), you)
    assert text == "Spirit's Ring blocked half of your Rake."
    both = describe_slot(slot_of(card(CardType.ATTACK, 30, "Slash"), card(CardType.ATTACK, 20, "Fang")), you)
    assert both == "Your Slash and Spirit's Fang both landed."
    for ta, tb in itertools.product(EXAMPLES, repeat=2):
        assert "You's" not in describe_slot(slot_of(EXAMPLES[ta], EXAMPLES[tb]), you)


def test_the_surge_sentence_also_says_your_next_attack_for_you():
    you = ("You", "Spirit")
    text = describe_slot(slot_of(EXAMPLES[CardType.SURGE], EXAMPLES[CardType.FIZZLE]), you)
    assert text == "Your Rise boosts your next attack; Spirit ran out of time."
