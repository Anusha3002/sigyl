# Sigyl: game rules and engine spec (v1)

`game/` is pure Python (standard library only) and never imports camera, OpenCV, MediaPipe or numpy, so the same engine runs on a laptop and a Raspberry Pi 5. All randomness comes from a seeded `random.Random`, so games are reproducible.

## Flow
1. **Start:** the player makes the zoom gesture (thumb and index finger spreading apart, like zooming on a phone). Once per game.
2. **Draft:** 5 picks. Each pick, 3 cards are offered. The player draws the sigil for one of them; holding a fist for about half a second locks it in. Drawing again before the fist replaces the selection.
3. **Lock-in:** after pick 5, one more fist locks all 5 moves and starts the match.
4. **Match:** both sequences are revealed and resolved slot by slot (1 vs 1 ... 5 vs 5).
5. **Result:** an Aura of 0 ends the game at once. Otherwise, after slot 5 the higher Aura wins.

## Aura
Both players start at 100. Aura is clamped to 0..100.

## Cards
Attack, defense and heal values are multiples of 10, capped at 50.

| Type | What it does |
|---|---|
| Attack (10-50) | Deals its value to the opponent |
| Defense (10-50) | Blocks up to its value of an incoming attack |
| Heal (30 or 50) | Restores that much Aura |
| Mirror | Sends the opponent's attack back at them at the same value; you take 0 from it |
| Vanish | Cancels the slot: neither card does anything |
| Charm | Steals 20 Aura: the opponent loses 20, you gain 20 |
| Surge | The attack in your next slot deals 20 more |
| Fizzle (blank) | Does nothing. Locked in when the timer runs out with nothing selected |

Heal, Mirror, Vanish, Charm and Surge are the **special cards**.

## Slot resolution (both cards are revealed at once)
1. **Vanish** (either player): both cards do nothing this slot. A pending Surge is used up.
2. A pending **Surge** from the previous slot adds 20 to that player's attack in this slot, and is used up whether or not they play an attack. Surge in slot 5 does nothing.
3. Attack vs Attack: only the difference counts. The lower attacker loses (higher - lower). Equal attacks cancel.
4. Attack vs Defense: defender loses max(0, attack - defense).
5. Attack vs Mirror: the attacker takes the attack value (including any Surge bonus); the mirror player takes 0.
6. Attack vs anything else (heal, charm, surge, fizzle): the attack lands in full.
7. Heal: restores its value, applied together with any damage in the same slot (net change, then clamped to 0..100).
8. Charm: 20 moves from the opponent to the Charm player. Defense does not block it and Mirror does not reflect it. Charm vs Charm nets zero.
9. Defense and Mirror do nothing against cards that are not attacks.
10. After each slot: if either Aura is 0, stop. If both are 0 (possible with Charm vs Attack) it is a draw.
11. After slot 5: higher Aura wins; equal Aura is a draw.

## Draft
- Each player has their own shuffled copy of the deck. Picked cards leave only that player's deck.
- The offer is 3 cards. After a pick, the chosen card leaves and one new card refills the offer; unpicked cards stay.
- **Picks 1 and 2 offer only attack and defense cards.** After the second selection (pick or fizzle) the whole offer is redrawn from the full pile, so special cards can appear from pick 3. Offered-but-unpicked cards go back into the pile. Picked cards never return.
- The player sees their own picks, never the opponent's. 5 bulbs show progress.
- 25-second timer per pick. On timeout: lock in the highlighted card if there is one, otherwise a blank Fizzle.

## Placeholder deck (26 cards, to be redesigned by Anusha)
| Type | Count | Values |
|---|---|---|
| Attack | 10 | 10 x3, 20 x3, 30 x2, 40 x1, 50 x1 |
| Defense | 7 | 10 x1, 20 x2, 30 x2, 40 x1, 50 x1 |
| Heal | 2 | 30, 50 |
| Mirror | 2 | |
| Vanish | 2 | |
| Surge | 2 | |
| Charm | 1 | |

## Sigils
Only the 3 offered cards need distinct sigils, so a sigil means "which of the three" (slot A, B or C). Placeholder strokes for now: circle, line, V. Final designs and hand poses come later.

## Bots
`HeuristicBot` drafts by card value with a bit of seeded noise and caps on how many defense, heal or special cards it takes. `RandomBot` picks uniformly. Either can be given a `fizzle_prob` to simulate recognizer errors.

## Known issue (parked)
In simulation (5000 bot games) about 23% of games end tied and under 1% end in a knockout. Options to fix: chip damage, a lower starting Aura, a tiebreak, sudden death. Decide after the real cards exist.

## Update, Nov 15: named cards, one sigil per card, game screen

- Every card now has its own name and sigil (26 in total, same types and values as before). The list is `CATALOG` in `game/cards.py`; the shapes are in `recognition/sigils.py`; the card pictures are in `assets/cards/`.
- You pick a card by drawing its sigil. The upright shape matters; where you start and which direction you draw do not. The recognizer only chooses among the three cards on offer.
- A pick stays selected until you draw a different sigil. A fist locks it in. A fist with nothing selected does nothing.
- 25 seconds per pick. When time runs out the selected card is taken; with nothing selected the slot gets a Fizzle.
- After five picks the slots are revealed one at a time against the bot (the smarter bot), then the result; a zoom starts a new match.
- Run it with `python -m ui.play`. Keys for testing: s start, 1 2 3 pick, space lock, r restart, q quit.

## Update, Nov 15 (later): rules changed to make matches less flat

Real matches ended 100-100 or 100-80: in bot simulations 57% of slots changed nothing and 23% of matches were draws. Changed, by decision after play-testing:

- **Start at 60 Aura** (cap stays 100), so heals matter from the first slot.
- **Attack vs attack: both land in full.** They no longer cancel down to the difference.
- **Defense blocks half its value** (Buckler 50 blocks 25), so strong attacks still get through.

Effect in 4,000 bot-vs-bot matches (smarter bot on both sides): draws about 15%, knockouts about 59%, dead slots about 30%. Knockouts are now common; if that is too deadly, the levers are `START_AURA` in `game/cards.py` and `DEFENSE_BLOCK` in `game/match.py`.
The older rule text above (difference rule, full block, start at 100) is superseded by this section.

## Update, Nov 15 (evening): back to 100 starting Aura

Starting at 60 ended real matches in two or three slots. Start is 100 again (cap 100). The other two changes stay: both attacks land, defense blocks half. In 4,000 bot matches: 92% reach slot 5, knockouts about 14%, draws about 9%, dead slots about 34%.

Ideas kept for later, not built: show the type of the bot's pick as a hint; a comeback bonus for the player who is behind; best of three; raising the cap to 150 so early heals count.

## Update, Nov 25: two players (pass and play)

Decided with Anusha. One machine and one camera, so the second player cannot have their own screen. A split screen with two hands in one frame was considered and rejected: it shows both players' offers, highlighted picks and glowing trails to each other, and the whole game depends on committing without knowing the other's pick.

- **Start screen:** press 1 for one player (duel the Spirit, the computer opponent) or 2 for two players.
- **Two players take turns:** one drafts all five picks (25 seconds each) while the other looks away. The screen then hides everything (five face-down slots) and asks for a hand-over. The other player zooms to begin; they get a fresh timer and their own three offers. Then both sets are revealed slot by slot as before.
- **Who goes first:** a coin flip in the first match, then it alternates each rematch. It does not change the result, since the two drafts are independent; it only decides who stands at the camera first.
- **Camera hand-over:** the zoom is ignored for the first two seconds of a hand-over, so a hand still raised from the previous turn cannot start the next one.
- **Known leak:** the waiting player could still watch the other's hand while it draws. Offers are random per player, so they would have to guess from the shape alone. A fully hidden version needs two screens (two machines over a network), kept as an idea for later.

## Update, Nov 25 (later): names and the results recap

- **Names:** choosing two players asks each player to type a name (up to 12 characters; Enter confirms, Esc keeps the current names; a blank name keeps "Player 1" or "Player 2"; two equal names get a "2" added to the second). The names are used on the aura bars, the hand-over screen and the results. `N` retypes them between matches. One-player matches still say "You" and "Spirit".
- **Who drafts first:** unchanged, a coin flip in the first match and alternating after that. Player 1 and Player 2 are only labels; the first name typed is not automatically first to draft.
- **Results screen:** the winner and the margin (or the knockout slot), then one column per slot with both cards, the aura change of each player and the aura after the slot. The side panel gives totals (aura lost and gained by each player, slots where nothing changed, the biggest slot) and one plain sentence per slot, for example "Anusha's Ring blocked half of Anjali's Rake." These sentences are built in `game/recap.py` from the cards and the aura changes the rules produced.
