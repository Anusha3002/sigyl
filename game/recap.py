"""A plain-language recap of a finished match. Standard library only: no camera, no screen.

Every sentence is built from the cards that were played and the aura changes the rules actually
produced (the numbers come from the match result, never recomputed here).
"""
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from .cards import CardType
from .match import CHARM_STEAL, DEFENSE_BLOCK, MatchResult, SlotResult


@dataclass(frozen=True)
class Recap:
    headline: str                 # "Player 2 won by 20 aura"
    summary: List[str]            # a few short lines about the whole match
    slots: List[str]              # one sentence per slot, in order
    lost: Tuple[int, int]         # total aura each player lost over the match
    gained: Tuple[int, int]       # total aura each player gained (heals, steals)


def _poss(name: str) -> str:
    """Ana -> Ana's, but You -> your (in a one-player match the player is called You)."""
    return "your" if name == "You" else f"{name}'s"


def _block_text() -> str:
    return "half" if DEFENSE_BLOCK == 0.5 else f"{round(DEFENSE_BLOCK * 100)}%"


def _clause(i: int, slot: SlotResult, names: Sequence[str]) -> str:
    """What player i's card did, or "" when the other player's clause already tells it."""
    card, other_card = slot.cards[i], slot.cards[1 - i]
    me, other = names[i], names[1 - i]
    t, ot = card.type, other_card.type
    if t == CardType.ATTACK:
        if ot == CardType.MIRROR:
            return f"{_poss(other)} {other_card.label} reflected {_poss(me)} {card.label} back"
        if ot == CardType.DEFENSE:
            return f"{_poss(other)} {other_card.label} blocked {_block_text()} of {_poss(me)} {card.label}"
        if ot == CardType.ATTACK:
            return ""
        return f"{_poss(me)} {card.label} landed"
    if t == CardType.DEFENSE:
        return "" if ot == CardType.ATTACK else f"{_poss(me)} {card.label} had nothing to block"
    if t == CardType.MIRROR:
        return "" if ot == CardType.ATTACK else f"{_poss(me)} {card.label} had nothing to reflect"
    if t == CardType.HEAL:
        return f"{me} healed with {card.label}"
    if t == CardType.CHARM:
        return f"{me} stole {CHARM_STEAL} aura with {card.label}"
    if t == CardType.SURGE:
        return f"{_poss(me)} {card.label} boosts {'your' if me == 'You' else 'their'} next attack"
    return f"{me} ran out of time"          # a Fizzle


def describe_slot(slot: SlotResult, names: Sequence[str]) -> str:
    a, b = slot.cards
    types = (a.type, b.type)
    if CardType.VANISH in types:
        played = [(n, c) for n, c in zip(names, slot.cards) if c.type == CardType.VANISH]
        text = (f"{played[0][0]} played {played[0][1].label}: both cards cancelled" if len(played) == 1
                else "Both players played Vanish: both cards cancelled")
        return text + "."
    if types == (CardType.FIZZLE, CardType.FIZZLE):
        return "Neither player played a card: both ran out of time."
    parts = []
    if types == (CardType.ATTACK, CardType.ATTACK):
        parts.append(f"{_poss(names[0])} {a.label} and {_poss(names[1])} {b.label} both landed")
    parts += [c for c in (_clause(0, slot, names), _clause(1, slot, names)) if c]
    text = "; ".join(parts) + "."
    text = text[0].upper() + text[1:]
    if "surge boost" in slot.note:
        text += " A Surge boosted an attack."
    return text


def make_recap(result: MatchResult, names: Sequence[str]) -> Recap:
    final = result.aura
    n = len(result.slots)
    lost = tuple(-sum(min(0, s.delta[i]) for s in result.slots) for i in (0, 1))
    gained = tuple(sum(max(0, s.delta[i]) for s in result.slots) for i in (0, 1))

    if result.winner is None:
        headline = ("Draw: both players were knocked out" if final == (0, 0)
                    else f"Draw: both finished on {final[0]} aura")
    else:
        winner, loser = names[result.winner], 1 - result.winner
        if final[loser] == 0:
            headline = f"{winner} won by knockout in slot {n}"
        else:
            headline = f"{winner} won by {abs(final[0] - final[1])} aura"

    summary = [f"{names[i]}: lost {lost[i]}, gained {gained[i]}" for i in (0, 1)]
    quiet = sum(1 for s in result.slots if s.delta == (0, 0))
    if quiet:
        summary.append(f"Nothing changed in {quiet} slot{'s' if quiet != 1 else ''}")
    biggest = max(result.slots, key=lambda s: abs(s.delta[0]) + abs(s.delta[1]))
    if abs(biggest.delta[0]) + abs(biggest.delta[1]) > 0:
        summary.append(f"Biggest slot: {biggest.slot} ({biggest.cards[0].label} vs {biggest.cards[1].label})")
    return Recap(headline, summary, [describe_slot(s, names) for s in result.slots], lost, gained)
