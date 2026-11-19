"""Turns a transcribed sentence + the live game state into game actions.

Numbers spoken by the player are 1-based and count left to right ("card three" = third card in hand).
Everything here is pure (no audio, no network), so it is unit-tested in tests/test_parser.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz, process

from .textnorm import clean, normalize_name, strip_wake, to_number, tokenize

Action = dict[str, Any]

# Result kinds
ACTION = "action"      # run `actions` in order
INFO = "info"          # just speak `speech`
CONFIRM = "confirm"    # ask `speech`; run `actions` if the player says yes
CLARIFY = "clarify"    # ask `speech`; feed the next utterance to `followup`
META = "meta"          # `meta` is one of: cancel, combat_on, combat_off, sleep, repeat, yes, no, take_all_rewards
NONE = "none"          # not understood (ignored silently in hands-free mode)


@dataclass
class Result:
    kind: str
    actions: list[Action] = field(default_factory=list)
    speech: str = ""
    meta: str = ""
    followup: dict[str, Any] | None = None  # pending clarification, see resolve_followup()
    confidence: float = 1.0


@dataclass
class ParserConfig:
    ally_nicknames: dict[str, str] = field(default_factory=dict)  # spoken nickname -> in-game player name
    name_cutoff: float = 62.0


ALL_COPIES = 99
SELF_WORDS = {"me", "myself", "self", "yourself", "mine"}
ALLY_WORDS = {"player", "players", "ally", "allies", "friend", "friends", "teammate", "teammates", "partner",
              "buddy", "guy", "person"}
ENEMY_WORDS = {"enemy", "enemies", "monster", "monsters", "target", "foe", "guy", "one", "mob", "baddie"}
CARD_WORDS = {"card", "cards", "number", "my", "one", "from", "hand", "in", "of"}
TARGET_FILLER = {"the", "my", "number", "our", "that", "this", "of", "them", "from", "in", "on", "at"}
POSITION_WORDS = {"left": 0, "leftmost": 0, "far left": 0, "last": -1, "right": -1, "rightmost": -1,
                  "far right": -1, "middle": "mid", "center": "mid", "centre": "mid", "front": 0, "back": -1}
PLAY_VERBS = {"play", "use", "cast", "throw", "do", "hit", "attack", "target", "smack", "put", "apply",
              "place", "played", "plays", "plate", "playing", "lay", "pay"}
PICK_VERBS = {"pick", "take", "choose", "select", "grab", "get", "claim", "discard", "exhaust",
              "keep", "upgrade", "remove", "transform", "smith", "want", "option"}
YES_WORDS = {"yes", "yeah", "yep", "yup", "confirm", "sure", "affirmative", "correct", "ok", "okay", "do it"}
NO_WORDS = {"no", "nope", "nah", "cancel", "negative", "stop", "wait"}
PROCEED_WORDS = {"proceed", "continue", "next", "leave", "done", "finish", "exit", "move on", "go on"}


# ---------------------------------------------------------------------------- helpers

def _available(state: dict) -> set[str]:
    return {c.get("type") for c in state.get("available_commands") or [] if isinstance(c, dict)}


def _phrase(tokens: list[str]) -> str:
    return " ".join(tokens)


def _has(tokens: list[str], *words: str) -> bool:
    text = f" {_phrase(tokens)} "
    return any(f" {w} " in text for w in words)


def _fuzzy_index(query: str, names: list[str], cutoff: float) -> tuple[int | None, float]:
    if not query or not names:
        return None, 0.0
    choices = {i: normalize_name(n) for i, n in enumerate(names)}
    best = process.extractOne(normalize_name(query), choices, scorer=fuzz.WRatio, score_cutoff=cutoff)
    if best is None:
        return None, 0.0
    return best[2], best[1]


def _leading_number(tokens: list[str]) -> int | None:
    """'3', 'card 3', 'number three', 'the third one' -> 3."""
    t = [x for x in tokens if x not in CARD_WORDS and x != "the"]
    if len(t) == 1:
        return to_number(t[0])
    if not t and tokens and tokens[-1] == "one" and len(tokens) <= 2:  # "card one", "one"
        return 1
    return None


def _split_on_target(tokens: list[str]) -> tuple[list[str], list[str] | None]:
    """'bash on jaw worm' -> (['bash'], ['jaw','worm']). Uses the last 'on/at/onto/targeting'."""
    for i in range(len(tokens) - 1, 0, -1):
        if tokens[i] in {"on", "at", "onto", "targeting", "against", "into"}:
            return tokens[:i], tokens[i + 1:]
    return tokens, None


def _pick_index(tokens: list[str], names: list[str], cfg: ParserConfig) -> tuple[int | None, float]:
    """Resolve '2' / 'card two' / a fuzzy name to a 0-based index into names."""
    n = _leading_number(tokens)
    if n is not None:
        return (n - 1, 100.0) if 1 <= n <= len(names) else (None, 0.0)
    return _fuzzy_index(_phrase(tokens), names, cfg.name_cutoff)


# ---------------------------------------------------------------------------- targets

@dataclass
class Target:
    kind: str  # "enemy" | "ally" | "self"
    index: int = 0


def _position(words: list[str], count: int) -> int | None:
    """'second' / '2' / 'last' / 'middle' / 'left' -> 0-based index, or None."""
    p = _phrase(words)
    if p in POSITION_WORDS and count:
        v = POSITION_WORDS[p]
        return count // 2 if v == "mid" else (v % count)
    if len(words) == 1 and (n := to_number(words[0])) is not None:
        return n - 1 if 1 <= n <= count else None
    return None


def _resolve_target(tokens: list[str], combat: dict, cfg: ParserConfig) -> Target | None:
    enemies = combat.get("enemies") or []
    allies = combat.get("allies") or []
    tokens = [t for t in tokens if t not in TARGET_FILLER]
    if not tokens:
        return None
    if all(t in SELF_WORDS for t in tokens):
        return Target("self")
    if len(tokens) == 1 and (n := to_number(tokens[0])) is not None:  # "on one", "on 3"
        return Target("enemy", n - 1) if 1 <= n <= len(enemies) else None

    # "second enemy", "enemy two", "the last monster", "my second teammate", "player 2", "the middle one"
    is_ally = any(t in ALLY_WORDS - ENEMY_WORDS for t in tokens)
    is_enemy = any(t in ENEMY_WORDS - ALLY_WORDS for t in tokens)
    rest = [t for t in tokens if t not in ALLY_WORDS and t not in ENEMY_WORDS]
    if rest and (is_ally or is_enemy or len(rest) == len(tokens) or set(tokens) - set(rest) <= {"one", "guy"}):
        group = allies if is_ally and not is_enemy else enemies
        pos = _position(rest, len(group))
        if pos is not None and (is_ally or is_enemy or len(rest) == 1 or _phrase(rest) in POSITION_WORDS):
            return Target("ally" if group is allies and is_ally else "enemy", pos)
    if not rest:
        return None

    # Names: enemies, players, and configured nicknames. An optional trailing number picks among duplicates
    # ("louse two").
    tokens = rest
    trailing = to_number(tokens[-1], allow_homophones=False) if len(tokens) > 1 else None
    leading = to_number(tokens[0], allow_homophones=False) if len(tokens) > 1 and trailing is None else None
    trailing = trailing or leading  # "louse two" or "second louse"
    name_tokens = tokens[:-1] if trailing and not leading else tokens[1:] if leading else tokens
    query = _phrase(name_tokens)
    for nick, real in cfg.ally_nicknames.items():
        if fuzz.WRatio(normalize_name(nick), normalize_name(query)) >= 85:
            query = real
            break
    cands: list[tuple[str, Target]] = [(e.get("name", ""), Target("enemy", i)) for i, e in enumerate(enemies)]
    cands += [(a.get("name", ""), Target("ally", i)) for i, a in enumerate(allies)]
    idx, _ = _fuzzy_index(query, [c[0] for c in cands], cfg.name_cutoff)
    if idx is None:
        return None
    chosen_name = normalize_name(cands[idx][0])
    same = [c[1] for c in cands if normalize_name(c[0]) == chosen_name]
    if trailing and 1 <= trailing <= len(same):
        return same[trailing - 1]
    return cands[idx][1]


def _apply_target(action: Action, target_type: str, target: Target | None, combat: dict,
                  what: str) -> Result | None:
    """Fills targetIndex/allyIndex/self on action. Returns a Result if we must ask or refuse instead."""
    enemies = combat.get("enemies") or []
    allies = combat.get("allies") or []
    if target_type in ("AnyEnemy", "TargetedNoCreature"):
        if target is None or target.kind != "enemy":
            if len(enemies) <= 1:
                action["targetIndex"] = 0
                return None
            return Result(CLARIFY, speech=f"{what} on which enemy?",
                          followup={"expect": "enemy", "action": action, "target_type": target_type, "what": what})
        action["targetIndex"] = target.index
    elif target_type in ("AnyAlly", "AnyPlayer"):
        if target is not None and target.kind == "self":
            if target_type == "AnyAlly":
                return Result(INFO, speech=f"{what} can only target a teammate.")
            action["self"] = True
        elif target is not None and target.kind == "ally":
            action["allyIndex"] = target.index
        elif target_type == "AnyPlayer":
            action["self"] = True
        elif len(allies) == 1:
            action["allyIndex"] = 0
        elif not allies:
            return Result(INFO, speech="There's no teammate to target.")
        else:
            return Result(CLARIFY, speech=f"{what} on which player?",
                          followup={"expect": "ally", "action": action, "target_type": target_type, "what": what})
    return None


def _describe_target(action: Action, combat: dict) -> str:
    if "targetIndex" in action and len(combat.get("enemies") or []) > 1:
        e = combat["enemies"][action["targetIndex"]]
        return f" on {e.get('name')} {action['targetIndex'] + 1}"
    if "allyIndex" in action:
        return f" on {combat['allies'][action['allyIndex']].get('name')}"
    if action.get("self") and combat.get("allies"):
        return " on yourself"
    return ""


# ---------------------------------------------------------------------------- info

def _cost(c: dict) -> str:
    cost = c.get("cost")
    return "" if cost is None else f", {cost}"


def describe_hand(state: dict) -> str:
    combat = state.get("combat") or {}
    hand = combat.get("hand") or []
    if not hand:
        return "Your hand is empty."
    parts = [f"{i + 1} {c.get('name')}{_cost(c)}" + ("" if c.get("playable", True) else ", unplayable")
             for i, c in enumerate(hand)]
    return f"{combat.get('energy', '?')} energy. " + ". ".join(parts) + "."


def describe_enemies(state: dict) -> str:
    combat = state.get("combat") or {}
    out = []
    for i, e in enumerate(combat.get("enemies") or []):
        intents = []
        for it in e.get("intents") or []:
            if it.get("damage") is not None:
                hits = it.get("hits")
                intents.append(f"attack {it['damage']}" + (f" times {hits}" if hits and hits > 1 else ""))
            else:
                intents.append(str(it.get("type", "")).lower())
        block = f", {e['block']} block" if e.get("block") else ""
        out.append(f"{i + 1} {e.get('name')}, {e.get('hp')} HP{block}, " + (" and ".join(intents) or "unknown"))
    allies = combat.get("allies") or []
    if allies:
        out.append("Teammates: " + ", ".join(f"{a.get('name')} {a.get('hp')} HP" for a in allies))
    return ". ".join(out) + "." if out else "No enemies."


def describe_options(state: dict) -> str:
    overlay = state.get("overlay") or {}
    ctx = state.get("context")
    if overlay.get("type") in ("card_selection", "hand_select"):
        cards = overlay.get("cards") or []
        prompt = overlay.get("prompt", "Choose a card")
        return prompt + ". " + ". ".join(f"{i + 1} {c.get('name')}" for i, c in enumerate(cards)) + "."
    if overlay.get("type") == "rewards":
        return "Rewards: " + ". ".join(f"{i + 1} {r.get('description') or r.get('type')}"
                                       for i, r in enumerate(overlay.get("rewards") or [])) + "."
    if ctx == "combat":
        return describe_hand(state)
    if ctx == "map":
        nodes = _map_nodes_left_to_right(state)
        return "Paths: " + ". ".join(f"{i + 1} {n.get('type')}" for i, (_, n) in enumerate(nodes)) + "."
    if ctx == "event":
        ev = state.get("event") or {}
        opts = [f"{i + 1} {o.get('label')}" + (" locked" if o.get("locked") else "")
                for i, o in enumerate(ev.get("options") or [])]
        return f"{ev.get('title', 'Event')}. " + ". ".join(opts) + "."
    if ctx == "rest":
        return "Options: " + ", ".join(o.get("name", "") for o in (state.get("rest") or {}).get("options") or []
                                       if o.get("enabled", True)) + "."
    if ctx == "shop":
        shop = state.get("shop") or {}
        items = [f"{i + 1} {it.get('name')} {it.get('cost')} gold" + ("" if it.get("affordable", True) else ", too expensive")
                 for i, it in enumerate(shop.get("items") or [])]
        return f"You have {shop.get('gold', '?')} gold. " + ". ".join(items) + "."
    types = sorted(_available(state))
    return "You can: " + ", ".join(t.replace("_", " ") for t in types) + "." if types else "Nothing to do right now."


def _info(tokens: list[str], state: dict) -> Result | None:
    p = f" {_phrase(tokens)} "
    player = state.get("player") or {}
    combat = state.get("combat") or {}
    if any(w in p for w in (" hand ", " my cards ", " what cards ")):
        return Result(INFO, speech=describe_hand(state))
    if any(w in p for w in (" enemies ", " enemy ", " intent", " monsters ", " monster ")) and \
            any(w in p for w in (" what ", " read ", " tell ", " check ", " status ", " intent", " doing ")):
        return Result(INFO, speech=describe_enemies(state))
    if " energy " in p and any(w in p for w in (" how ", " what ", " much ", " check ")):
        return Result(INFO, speech=f"{combat.get('energy', '?')} energy.")
    if any(w in p for w in (" health ", " hp ", " hit points ")):
        return Result(INFO, speech=f"{player.get('hp', '?')} of {player.get('maxHp', '?')} HP"
                                   + (f", {combat['playerBlock']} block." if combat.get("playerBlock") else "."))
    if " gold " in p and any(w in p for w in (" how ", " what ", " much ")):
        return Result(INFO, speech=f"{player.get('gold', '?')} gold.")
    if (" potions " in p or " potion " in p) and any(w in p for w in (" what ", " read ", " list ", " which ", " my ")):
        pots = [f"{q.get('slot', i) + 1} {q.get('name')}" for i, q in enumerate(player.get("potions") or []) if q]
        return Result(INFO, speech=("Potions: " + ". ".join(pots) + ".") if pots else "No potions.")
    if any(w in p for w in (" options ", " choices ", " what can i do ", " read ", " where am i ", " what's here ",
                            " whats here ", " list ")):
        return Result(INFO, speech=describe_options(state))
    return None


# ---------------------------------------------------------------------------- meta

def _meta(tokens: list[str]) -> Result | None:
    p = _phrase(tokens)
    if p in {"cancel", "never mind", "nevermind", "forget it", "stop"}:
        return Result(META, meta="cancel")
    if ("always" in tokens and any(w in tokens for w in ("listen", "listening", "on", "off", "mode"))) or             "everywhere" in tokens or "listen all the time" in p or "always on" in p:
        off = any(w in tokens for w in ("off", "stop", "end", "disable", "exit", "no"))
        return Result(META, meta="always_off" if off else "always_on")
    if "combat mode" in p or "hands free" in p or "free mode" in p or (
            len(tokens) <= 3 and tokens[-1] in {"mode", "mod", "moat", "mold"} and tokens[0] != "game") or (
            len(tokens) >= 2 and tokens[-2] in {"mode", "mod"} and tokens[-1] in {"on", "off"}):
        off = any(w in tokens for w in ("off", "stop", "end", "disable", "exit"))
        return Result(META, meta="combat_off" if off else "combat_on")
    if p in {"stop listening", "go to sleep", "sleep", "pause listening"}:
        return Result(META, meta="sleep")
    if p in {"repeat", "say again", "repeat that", "what", "pardon"}:
        return Result(META, meta="repeat")
    return None


def yes_no(text: str) -> str | None:
    tokens, _ = strip_wake(tokenize(text))
    p = _phrase(tokens)
    if not p:
        return None
    if p in YES_WORDS or tokens[0] in {"yes", "yeah", "yep", "yup", "confirm", "sure"}:
        return "yes"
    if p in NO_WORDS or tokens[0] in {"no", "nope", "nah", "cancel"}:
        return "no"
    return None


# ---------------------------------------------------------------------------- contexts

def _proceed(state: dict) -> Result:
    avail = _available(state)
    for t in ("proceed", "continue", "shop_leave", "confirm_selection", "skip"):
        if t in avail:
            return Result(ACTION, [{"type": t}], speech=t.replace("_", " "))
    return Result(INFO, speech="There's nothing to continue right now.")


def _is_proceed(tokens: list[str]) -> bool:
    p = _phrase(tokens)
    return p in PROCEED_WORDS or p in {"go", "proceed on", "keep going", "lets go", "let's go", "move on", "leave shop",
                                       "leave the shop", "close", "back to map"}


def _combat(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    combat = state.get("combat") or {}
    hand = combat.get("hand") or []
    avail = _available(state)
    p = _phrase(tokens)

    if p in END_TURN_PHRASES:
        if "end_turn" not in avail:
            return Result(INFO, speech="You can't end the turn right now.")
        return Result(ACTION, [{"type": "end_turn"}], speech="End turn")

    # Potions: "potion 1 on enemy 2", "drink fire potion", "use potion two"
    if "potion" in tokens or (tokens and tokens[0] in {"drink", "throw"}):
        potions = (state.get("player") or {}).get("potions") or []
        body, tgt_tokens = _split_on_target([t for t in tokens if t not in {"drink", "throw", "use"}])
        pot_tokens = [t for t in body if t != "potion"] or body
        names = [q.get("name", "") if q else "" for q in potions]
        n = _leading_number(pot_tokens)
        slot_pos = None
        if n is not None and 1 <= n <= len(potions):
            slot_pos = n - 1
        elif pot_tokens:
            slot_pos, _ = _fuzzy_index(_phrase(body), names, cfg.name_cutoff)
        elif sum(1 for q in potions if q) == 1:
            slot_pos = next(i for i, q in enumerate(potions) if q)
        if slot_pos is None or not potions[slot_pos]:
            return Result(INFO, speech="Which potion? Say potion and its number.")
        pot = potions[slot_pos]
        action: Action = {"type": "use_potion", "slot": pot.get("slot", slot_pos)}
        what = pot.get("name", "potion")
        tgt = _resolve_target(tgt_tokens, combat, cfg) if tgt_tokens else None
        ask = _apply_target(action, pot.get("targetType", "AnyEnemy" if tgt and tgt.kind == "enemy" else ""), tgt,
                            combat, what)
        if ask:
            return ask
        if "use_potion" not in avail:
            return Result(INFO, speech="You can't use a potion right now.")
        return Result(ACTION, [action], speech=what + _describe_target(action, combat))

    # Card play: "play bash on jaw worm", "3 on 2", "card two", "defend", "shrug it off on alex"
    body = tokens[1:] if tokens and tokens[0] in PLAY_VERBS else tokens
    if not body:
        return Result(NONE)
    if (r := _play_all(body, hand, combat, avail, cfg)) is not None:
        return r
    names = [c.get("name", "") for c in hand]
    count, body = _parse_count(body)
    if count is not None:
        return _play_several(count, body, hand, names, combat, avail, cfg)
    found = _find_card_and_target(body, names, combat, cfg)
    if found is None:
        return Result(NONE, speech=f"I don't see {p} in your hand.", confidence=0.0)
    idx, score, tgt_tokens, tgt = found
    if tgt_tokens and tgt is None:
        return Result(INFO, speech=f"I didn't catch the target {_phrase(tgt_tokens)}.")
    # Prefer a playable copy when several cards share the name.
    same = [i for i, c in enumerate(hand) if normalize_name(c.get("name", "")) == normalize_name(names[idx])]
    if not hand[idx].get("playable", True):
        idx = next((i for i in same if hand[i].get("playable", True)), idx)
    card = hand[idx]
    if not card.get("playable", True):
        return Result(INFO, speech=f"You can't play {card.get('name')} right now.")
    if "play_card" not in avail:
        return Result(INFO, speech="You can't play cards right now.")
    action = {"type": "play_card", "cardIndex": idx}
    ask =_apply_target(action, card.get("targetType", ""), tgt, combat, card.get("name", "card"))
    if ask:
        return ask
    return Result(ACTION, [action], speech=card.get("name", "card") + _describe_target(action, combat),
                  confidence=score / 100.0)


END_TURN_PHRASES = {"end turn", "end my turn", "end the turn", "pass", "pass turn", "done", "finish turn",
                    "turn over", "end", "and turn", "in turn", "end turn now"}
HAND_WORDS = {"my", "the", "cards", "card", "of", "whole", "entire", "hand", "in", "your", "these", "them"}
TARGET_SEPS = {"on", "at", "onto", "targeting", "against", "into"}


def _play_all(body: list[str], hand: list[dict], combat: dict, avail: set[str], cfg: ParserConfig) -> Result | None:
    """'play all cards', 'play everything', 'play my hand', 'play all on the jaw worm'.
    Returns None if this isn't a play-all command ('play all strikes' is a repeat, handled elsewhere)."""
    cut = next((i for i, t in enumerate(body) if t in TARGET_SEPS and i > 0), None)
    words, tgt_tokens = (body[:cut], body[cut + 1:]) if cut is not None else (body, None)
    rest = [t for t in words if t not in HAND_WORDS]
    if not (rest in (["all"], ["everything"], ["every"]) or (not rest and "hand" in words)):
        return None
    if "play_card" not in avail:
        return Result(INFO, speech="You can't play cards right now.")
    playable = [c for c in hand if c.get("playable", True)]
    if not playable:
        return Result(INFO, speech="You can't play any of your cards right now.")
    action: Action = {"type": "play_all"}
    tgt = _resolve_target(tgt_tokens, combat, cfg) if tgt_tokens else None
    if tgt_tokens and tgt is None:
        return Result(INFO, speech=f"I didn't catch the target {_phrase(tgt_tokens)}.")
    if tgt is not None and tgt.kind == "ally":
        action["allyIndex"] = tgt.index
    needs_enemy = any(c.get("targetType") in ("AnyEnemy", "TargetedNoCreature") for c in playable)
    if needs_enemy or (tgt is not None and tgt.kind == "enemy"):
        ask = _apply_target(action, "AnyEnemy", tgt if tgt is None or tgt.kind == "enemy" else None, combat,
                            "All cards")
        if ask:
            return ask
    return Result(ACTION, [action], speech="All cards" + _describe_target(action, combat))


# ---------------------------------------------------------------------------- queued commands

QUEUE_SEPS = {"then", "and", "also", "plus"}


def _split_segments(tokens: list[str], names: list[str] = ()) -> list[list[str]]:
    """'strike then defend and bash' -> [['strike'], ['defend'], ['bash']]. Commas were turned into 'then'.
    An 'and' inside a card name from `names` ('sword and board') doesn't split."""
    keep: set[int] = set()
    for name in names:
        nt = tokenize(name)
        if "and" in nt:
            for s in range(len(tokens) - len(nt) + 1):
                if tokens[s:s + len(nt)] == nt:
                    keep.update(s + j for j, w in enumerate(nt) if w == "and")
    segs, cur, i = [], [], 0
    while i < len(tokens):
        t = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if i in keep:
            cur.append(t)
            i += 1
            continue
        if t in QUEUE_SEPS or (t == "after" and nxt == "that") or (t == "followed" and nxt == "by"):
            if cur:
                segs.append(cur)
            cur = []
            i += 2 if t in ("after", "followed") else 1
            continue
        cur.append(t)
        i += 1
    if cur:
        segs.append(cur)
    return segs


def _queue_item(action: Action, hand: list[dict]) -> Action | None:
    t = action.get("type")
    targets = {k: action[k] for k in ("targetIndex", "allyIndex", "self") if k in action}
    if t == "play_card":
        card = hand[action["cardIndex"]]
        return {"name": normalize_name(card.get("name", "")), "display": card.get("name", "card"), "count": 1,
                **targets}
    if t == "play_card_repeat":
        return {"name": action["name"], "display": action.get("display", action["name"]), "count": action["count"],
                **targets}
    if t == "use_potion":
        return {"potion": action, "display": "potion"}
    return None


def _result_card_name(r: Result, hand: list[dict]) -> str:
    a = r.actions[0] if r.actions else (r.followup or {}).get("action") or {}
    if "cardIndex" in a and a["cardIndex"] < len(hand):
        return normalize_name(hand[a["cardIndex"]].get("name", ""))
    return a.get("name", "")


def _combat_queue(text: str, state: dict, cfg: ParserConfig) -> Result | None:
    """Several commands in one sentence: 'play strike, defend, and bludgeon', 'bash on jaw worm then strike and
    end turn'. Returns None when the sentence holds only one command."""
    raw = re.sub(r"[,;.!?]", " then ", text)
    tokens, _ = strip_wake(tokenize(raw))
    combat = state.get("combat") or {}
    hand = combat.get("hand") or []
    segs = _split_segments(tokens, [c.get("name", "") for c in hand])
    if len(segs) < 2:
        return None

    parsed: list[tuple[list[str], Result]] = []
    carry: list[str] = []
    for seg in segs:
        seg = carry + seg
        carry = []
        if not clean(seg):  # "okay, play strike" -> drop the "okay"
            continue
        if clean(seg) == ["turn"]:  # "strike and end turn" -> "...and" + "turn" when 'end' is misheard
            seg = ["end", "turn"]
        if len(clean(seg)) == 1 and clean(seg)[0] in PLAY_VERBS:  # "play, strike, defend"
            carry = seg
            continue
        r = _combat(clean(seg), state, cfg)
        if r.kind in (NONE, INFO) and parsed:
            # Maybe the split was wrong: a comma before the target ("bash, on the jaw worm"), or 'and' inside a
            # card's name. Only then join it to the previous piece; otherwise "defend and whirlwind" would
            # quietly become just "defend".
            joined = parsed[-1][0] + ["and"] + seg
            r2 = _combat(clean(joined), state, cfg)
            if r2.kind not in (NONE, INFO) and (
                    seg[0] in TARGET_SEPS | {"with", "using"} or " and " in f" {_result_card_name(r2, hand)} "):
                parsed[-1] = (joined, r2)
                continue
        parsed.append((seg, r))
    if len(parsed) < 2:
        return None  # really one command (e.g. "okay, play strike"): parse it the normal way

    items: list[Action] = []
    end_turn = False
    confidence = 1.0
    for n, (seg, r) in enumerate(parsed):
        confidence = min(confidence, r.confidence)
        if r.kind == ACTION and r.actions and r.actions[0].get("type") == "end_turn":
            if n != len(parsed) - 1:
                return Result(INFO, speech="Say end turn last.")
            end_turn = True
            continue
        if r.kind == ACTION and r.actions and (item := _queue_item(r.actions[0], hand)):
            if item.get("potion"):
                item["display"] = _phrase(clean(seg))
            items.append(item)
            continue
        if r.kind == CLARIFY and (r.followup or {}).get("expect") == "enemy":
            item = _queue_item(r.followup["action"], hand)
            if item:
                item["needs_enemy"] = True
                items.append(item)
                continue
        if r.kind == CLARIFY:
            return Result(INFO, speech=r.speech.rstrip("?") + "? Say the card with its target.")
        if r.kind == NONE:
            return Result(NONE, speech=r.speech or f"I didn't understand {_phrase(seg)}.", confidence=0.0)
        return r  # an INFO refusal, e.g. "You can't play Defend right now."
    if not items:
        return Result(ACTION, [{"type": "end_turn"}], speech="End turn") if end_turn else None

    displays = [(f"{it['count']} " if it.get("count", 1) > 1 else "") + it["display"] for it in items]
    speech = ", ".join(displays) + (", end turn" if end_turn else "")
    queue: Action = {"type": "play_queue", "items": items, "end_turn": end_turn}
    # A targeted card with no target said uses the enemy named for another card in the same sentence.
    explicit = [it["targetIndex"] for it in items if "targetIndex" in it and not it.get("needs_enemy")]
    if any(it.get("needs_enemy") for it in items):
        if explicit:
            queue["targetIndex"] = explicit[0]
        else:
            return Result(CLARIFY, speech=f"{', '.join(displays)} on which enemy?",
                          followup={"expect": "enemy", "action": queue, "target_type": "AnyEnemy",
                                    "what": speech})
    return Result(ACTION, [queue], speech=speech, confidence=confidence)


def _find_card_and_target(body: list[str], names: list[str], combat: dict, cfg: ParserConfig):
    """Finds which words name the card and which name the target, in any word order:
    'third card on the second enemy', 'bash the jaw worm', 'hit the jaw worm with bash', 'rally the second player'.
    Returns (card_index, score, target_tokens, target) or None. target is None if target_tokens didn't resolve."""
    # 1. Explicit "<target> with <card>"  /  "<card> on <target>"
    for sep in ("with", "using"):
        if sep in body[1:]:
            w = body.index(sep)
            idx, score = _pick_index(body[w + 1:], names, cfg)
            if idx is not None:
                tgt_tokens = body[:w]
                return idx, score, tgt_tokens or None, _resolve_target(tgt_tokens, combat, cfg) if tgt_tokens else None
    card_tokens, tgt_tokens = _split_on_target(body)
    if tgt_tokens is not None:
        idx, score = _pick_index(card_tokens, names, cfg)
        if idx is not None:
            tgt = _resolve_target(tgt_tokens, combat, cfg)
            if tgt is not None or _pick_index(body, names, cfg)[0] is None:
                return idx, score, tgt_tokens, tgt
        # maybe the card's own name contains "on" / "at"

    # 2. No separator word: try every split "<card words> <target words>", and the whole thing as a card.
    whole_idx, whole_score = _pick_index(body, names, cfg)
    best = (whole_idx, whole_score, None, None) if whole_idx is not None else None
    for i in range(1, len(body)):
        idx, score = _pick_index(body[:i], names, cfg)
        if idx is None:
            continue
        tgt = _resolve_target(body[i:], combat, cfg)
        if tgt is None:
            continue
        # A clean card match plus a real target beats a fuzzy whole-phrase match.
        if best is None or best[2] is None and score >= best[1] - 5 or best[2] is not None and score > best[1]:
            best = (idx, score, body[i:], tgt)
    return best


COUNT_WORDS = {"two": 2, "to": 2, "too": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
               "nine": 9, "ten": 10, "both": 2, "all": ALL_COPIES, "every": ALL_COPIES, "each": ALL_COPIES}


def _parse_count(body: list[str]) -> tuple[int | None, list[str]]:
    """'two strikes on jaw worm' / 'all defends' / 'strike twice' / 'defend 3 times' -> (count, remaining words).
    Count is None when no repeat was asked for ('two on one' is card 2 on enemy 1, not a count)."""
    b = list(body)
    for i, t in enumerate(b):
        if t in ("twice", "thrice"):
            return (2 if t == "twice" else 3), _singular(b[:i] + b[i + 1:])
        if t in ("times", "time") and i > 0 and (n := to_number(b[i - 1])) and n >= 2:
            return n, _singular(b[:i - 1] + b[i + 1:])
    if len(b) >= 2 and (b[0] in COUNT_WORDS or (b[0].isdigit() and 2 <= int(b[0]) <= 10)):
        rest = b[1:]
        while rest and rest[0] in ("of", "my", "the", "your", "copies", "copy"):
            rest = rest[1:]
        if rest and to_number(rest[0], allow_homophones=False) is None and rest[0] not in (
                "on", "at", "card", "cards", "one", "number", "enemy", "player"):
            count = COUNT_WORDS.get(b[0]) or int(b[0])
            return count, _singular(rest)
    return None, body


def _singular(tokens: list[str]) -> list[str]:
    """'strikes' -> 'strike', 'defends' -> 'defend' (only the word before any target)."""
    out, seen_target = [], False
    for t in tokens:
        if t in ("on", "at", "onto", "with", "against"):
            seen_target = True
        if not seen_target and len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        out.append(t)
    return out


def _play_several(count: int, body: list[str], hand: list[dict], names: list[str], combat: dict,
                  avail: set[str], cfg: ParserConfig) -> Result:
    found = _find_card_and_target(body, names, combat, cfg)
    if found is None:
        return Result(NONE, speech=f"I don't see {_phrase(body)} in your hand.", confidence=0.0)
    idx, score, tgt_tokens, tgt = found
    if tgt_tokens and tgt is None:
        return Result(INFO, speech=f"I didn't catch the target {_phrase(tgt_tokens)}.")
    name = normalize_name(names[idx])
    copies = [c for c in hand if normalize_name(c.get("name", "")) == name]
    display = copies[0].get("name", name).rstrip("+")
    if not any(c.get("playable", True) for c in copies):
        return Result(INFO, speech=f"You can't play {display} right now.")
    if "play_card" not in avail:
        return Result(INFO, speech="You can't play cards right now.")
    n = min(count, len(copies))
    action: Action = {"type": "play_card_repeat", "name": name, "display": display, "count": n,
                      "requested": count if count != ALL_COPIES else n}
    ask = _apply_target(action, copies[0].get("targetType", ""), tgt, combat, f"{n} {display}")
    if ask:
        return ask
    return Result(ACTION, [action], speech=f"{n} {display}" + _describe_target(action, combat),
                  confidence=score / 100.0)


def _numbers_list(tokens: list[str]) -> list[int] | None:
    """'one and three' / '1 3' / 'two, four' -> [1, 3]. None if anything isn't a number."""
    nums = []
    for t in tokens:
        if t in {"and", "card", "cards", "number", "numbers", "also", "plus"}:
            continue
        n = to_number(t)
        if n is None:
            return None
        nums.append(n)
    return nums or None


def _select_cards(tokens: list[str], cards: list[dict], action_type: str, index_key: str,
                  cfg: ParserConfig) -> Result:
    body = tokens[1:] if tokens and tokens[0] in PICK_VERBS else tokens
    if not body:
        return Result(NONE)
    nums = _numbers_list(body)
    names = [c.get("name", "") for c in cards]
    if nums and len(nums) > 1:
        bad = [n for n in nums if not 1 <= n <= len(cards)]
        if bad:
            return Result(INFO, speech=f"There's no card {bad[0]}.")
        return Result(ACTION, [{"type": action_type, index_key: n - 1} for n in nums],
                      speech=", ".join(names[n - 1] for n in nums))
    idx, score = _pick_index(body, names, cfg)
    if idx is None:
        return Result(NONE, speech=f"I don't see {_phrase(body)}.", confidence=0.0)
    return Result(ACTION, [{"type": action_type, index_key: idx}], speech=names[idx], confidence=score / 100.0)


def _hand_select(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    if _phrase(tokens) in {"confirm", "done", "ok", "okay", "that's it", "thats it", "finish", "accept", "yes"}:
        return Result(ACTION, [{"type": "confirm_selection"}], speech="Confirm")
    cards = (state.get("overlay") or {}).get("cards") or []
    return _select_cards(tokens, cards, "choose_hand_cards", "cardIndex", cfg)


def _card_selection(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    overlay = state.get("overlay") or {}
    if _phrase(tokens) in {"skip", "skip it", "skip card", "skip reward", "none", "no thanks", "pass", "nothing"}:
        if "skip" in _available(state):
            return Result(ACTION, [{"type": "skip"}], speech="Skip")
        return Result(INFO, speech="You can't skip this.")
    if _phrase(tokens) in {"confirm", "done", "finish"} and "confirm_selection" in _available(state):
        return Result(ACTION, [{"type": "confirm_selection"}], speech="Confirm")
    return _select_cards(tokens, overlay.get("cards") or [], "select_card", "cardIndex", cfg)


REWARD_TYPES = {"gold": "gold", "money": "gold", "coins": "gold", "card": "card", "cards": "card",
                "potion": "potion", "relic": "relic", "removal": "card_removal"}


def _rewards(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    rewards = (state.get("overlay") or {}).get("rewards") or []
    p = _phrase(tokens)
    if _is_proceed(tokens) or p in {"skip", "skip rewards", "skip all"}:
        return _proceed(state)
    if any(w in tokens for w in ("all", "everything")):
        return Result(META, meta="take_all_rewards", speech="Taking everything")
    body = tokens[1:] if tokens and tokens[0] in PICK_VERBS else tokens
    body = [t for t in body if t not in {"reward", "rewards"}]
    for word, rtype in REWARD_TYPES.items():
        if word in body:
            idx = next((i for i, r in enumerate(rewards) if r.get("type") == rtype), None)
            if idx is None:
                return Result(INFO, speech=f"There's no {word} reward.")
            return Result(ACTION, [{"type": "select_reward", "rewardIndex": idx}],
                          speech=rewards[idx].get("description") or word)
    idx, score = _pick_index(body, [r.get("description") or r.get("type", "") for r in rewards], cfg)
    if idx is None:
        return Result(NONE)
    return Result(ACTION, [{"type": "select_reward", "rewardIndex": idx}],
                  speech=rewards[idx].get("description") or rewards[idx].get("type", ""), confidence=score / 100)


NODE_SYNONYMS = {
    "monster": ["monster", "fight", "enemy", "combat", "battle", "normal"],
    "elite": ["elite"],
    "rest": ["rest", "campfire", "fire", "camp", "bonfire", "restsite"],
    "shop": ["shop", "merchant", "store", "merchantroom"],
    "treasure": ["treasure", "chest"],
    "unknown": ["unknown", "question", "mystery", "event", "question mark"],
    "boss": ["boss"],
}


def _map_nodes_left_to_right(state: dict) -> list[tuple[int, dict]]:
    nodes = (state.get("map") or {}).get("availableNodes") or []
    return sorted(enumerate(nodes), key=lambda p: ((p[1].get("coord") or {}).get("col", 0), p[0]))


def _map(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    ordered = _map_nodes_left_to_right(state)
    if not ordered:
        return Result(INFO, speech="No paths available.")
    body = [t for t in tokens if t not in {"go", "to", "node", "path", "take", "pick", "choose", "head", "towards",
                                           "toward", "room", "one", "way", "option"} or to_number(t, False)]
    if not body and "one" in tokens:
        body = ["1"]

    def choose(pos: int) -> Result:
        orig, node = ordered[pos]
        return Result(ACTION, [{"type": "select_map_node", "index": orig}], speech=str(node.get("type", "node")))

    if len(ordered) == 1 and (not body or _is_proceed(tokens)):
        return choose(0)
    p = _phrase(body)
    if p in {"left", "leftmost", "far left"}:
        return choose(0)
    if p in {"right", "rightmost", "far right"}:
        return choose(len(ordered) - 1)
    if p in {"middle", "center", "centre", "straight", "up", "forward"}:
        return choose(len(ordered) // 2)
    if len(body) == 1 and (n := to_number(body[0])) is not None:
        return choose(n - 1) if 1 <= n <= len(ordered) else Result(INFO, speech=f"There are only {len(ordered)} paths.")
    # By room type: "go to the elite", "shop on the right"
    side = "left" if "left" in body else "right" if "right" in body else None
    for canonical, words in NODE_SYNONYMS.items():
        if any(w in p for w in words):
            matches = [i for i, (_, n) in enumerate(ordered) if canonical in str(n.get("type", "")).lower()
                       or any(w in str(n.get("type", "")).lower() for w in words)]
            if not matches:
                return Result(INFO, speech=f"There's no {canonical} path.")
            if len(matches) > 1 and side is None:
                return Result(CLARIFY, speech=f"There are {len(matches)} {canonical} paths. Left or right?",
                              followup={"expect": "map_side", "matches": matches})
            return choose(matches[0] if side != "right" else matches[-1])
    return Result(NONE)


def _event(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    if _is_proceed(tokens) and "proceed" in _available(state):
        return _proceed(state)
    options = (state.get("event") or {}).get("options") or []
    body = tokens[1:] if tokens and tokens[0] in PICK_VERBS | {"option"} else tokens
    if body and body[0] == "option":
        body = body[1:]
    idx, score = _pick_index(body, [o.get("label", "") for o in options], cfg)
    if idx is None:
        return _proceed(state) if _is_proceed(tokens) else Result(NONE)
    if options[idx].get("locked"):
        return Result(INFO, speech=f"{options[idx].get('label')} is locked.")
    return Result(ACTION, [{"type": "select_event_option", "optionIndex": options[idx].get("index", idx)}],
                  speech=options[idx].get("label", ""), confidence=score / 100)


REST_SYNONYMS = {"rest": ["rest", "sleep", "heal"], "smith": ["smith", "upgrade", "forge"],
                 "recall": ["recall"], "lift": ["lift", "toke", "dig"]}


def _rest(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    if _is_proceed(tokens) and "proceed" in _available(state):
        return _proceed(state)
    options = [o for o in (state.get("rest") or {}).get("options") or [] if o.get("enabled", True)]
    p = _phrase(tokens)
    for o in options:
        oid = str(o.get("id", "")).lower()
        if any(w in tokens for w in REST_SYNONYMS.get(oid, [oid])) or oid in tokens:
            return Result(ACTION, [{"type": "rest_option", "option": o.get("id")}], speech=o.get("name", oid))
    idx, score = _pick_index(tokens, [o.get("name", "") for o in options], cfg)
    if idx is None:
        return _proceed(state) if _is_proceed(tokens) else Result(NONE)
    return Result(ACTION, [{"type": "rest_option", "option": options[idx].get("id")}],
                  speech=options[idx].get("name", p), confidence=score / 100)


def _shop(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    avail = _available(state)
    p = _phrase(tokens)
    shop = state.get("shop") or {}
    items = shop.get("items") or []
    if "shop_open" in avail and (p in {"open", "open shop", "shop", "browse", "look", "open it", "talk", "merchant",
                                       "open merchant", "see items"} or "open" in tokens):
        return Result(ACTION, [{"type": "shop_open"}], speech="Opening shop")
    if _is_proceed(tokens) or p in {"leave shop", "exit shop", "close shop"}:
        return Result(ACTION, [{"type": "shop_leave"}], speech="Leaving shop")
    body = tokens[1:] if tokens and tokens[0] in {"buy", "purchase", "get", "take"} else None
    if body is None:
        if any(w in tokens for w in ("remove", "removal")):
            body = ["remove", "card"]
        else:
            return Result(NONE)
    if any(w in body for w in ("remove", "removal")):
        idx = next((i for i, it in enumerate(items) if it.get("type") == "card_removal"), None)
    else:
        idx, _ = _pick_index(body, [it.get("name", "") for it in items], cfg)
    if idx is None:
        return Result(INFO, speech=f"I don't see {_phrase(body)} in the shop.")
    it = items[idx]
    if not it.get("affordable", True):
        return Result(INFO, speech=f"{it.get('name')} costs {it.get('cost')}. You have {shop.get('gold', '?')} gold.")
    return Result(ACTION, [{"type": "shop_buy", "itemIndex": it.get("index", idx)}],
                  speech=f"Buying {it.get('name')}")


def _main_menu(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    avail = _available(state)
    p = _phrase(tokens)
    if "abandon" in tokens and "abandon_run" in avail:
        return Result(CONFIRM, [{"type": "abandon_run"}], speech="Abandon your saved run? This can't be undone.")
    if "continue_run" in avail and (_is_proceed(tokens) or "continue" in tokens or "resume" in tokens):
        return Result(ACTION, [{"type": "continue_run"}], speech="Continuing run")
    if "start_run" in avail and any(w in tokens for w in ("start", "new", "play", "begin", "singleplayer")):
        return Result(ACTION, [{"type": "start_run"}], speech="Starting a run")
    return Result(NONE, speech="" if p else "")


def _character_select(tokens: list[str], state: dict, cfg: ParserConfig) -> Result:
    cs = state.get("character_select") or {}
    if any(w in tokens for w in ("embark", "start", "begin", "go", "ready", "confirm")) and len(tokens) <= 3:
        return Result(ACTION, [{"type": "embark"}], speech="Embark")
    chars = [c for c in cs.get("characters") or [] if not c.get("locked")]
    body = tokens[1:] if tokens and tokens[0] in PICK_VERBS | {"play", "as"} else tokens
    idx, _ = _pick_index(body, [c.get("name", "") for c in chars], cfg)
    if idx is None:
        return Result(NONE)
    return Result(ACTION, [{"type": "select_character", "index": chars[idx].get("index", idx)}],
                  speech=str(chars[idx].get("name")))


# ---------------------------------------------------------------------------- entry points

def parse(text: str, state: dict, cfg: ParserConfig | None = None) -> Result:
    cfg = cfg or ParserConfig()
    tokens, _ = strip_wake(tokenize(text))
    tokens = clean(tokens)
    if not tokens:
        return Result(NONE)

    if (r := _meta(tokens)) is not None:
        return r
    overlay = (state.get("overlay") or {}).get("type")
    ctx = state.get("context")

    # Context handlers first, so e.g. "take potion" on the reward screen isn't read as an info question.
    handler = {
        "hand_select": _hand_select, "card_selection": _card_selection, "rewards": _rewards,
    }.get(overlay) or {
        "combat": _combat, "map": _map, "event": _event, "rest": _rest, "shop": _shop, "treasure": None,
        "main_menu": _main_menu, "character_select": _character_select, "game_over": None,
    }.get(ctx)

    looks_like_question = tokens[0] in {"what", "what's", "whats", "read", "tell", "how", "which", "list", "check",
                                        "who", "where", "say", "describe"} or ("hand" in tokens and tokens[0] not in PLAY_VERBS)
    if looks_like_question and (r := _info(tokens, state)) is not None:
        return r
    if handler is _combat and (r := _combat_queue(text, state, cfg)) is not None:
        return r
    if handler is not None:
        r = handler(tokens, state, cfg)
        if r.kind != NONE:
            return r
    if _is_proceed(tokens) or _phrase(tokens) in {"open", "open chest", "take relic", "skip"}:
        return _proceed(state)
    if (r := _info(tokens, state)) is not None:
        return r
    return Result(NONE)


def resolve_followup(text: str, state: dict, pending: dict, cfg: ParserConfig | None = None) -> Result:
    """Handles the answer to a CLARIFY question (e.g. 'Bash on which enemy?' -> 'two')."""
    cfg = cfg or ParserConfig()
    tokens = clean(strip_wake(tokenize(text))[0])
    if not tokens:
        return Result(NONE)
    if _phrase(tokens) in NO_WORDS or _phrase(tokens) in {"never mind", "nevermind"}:
        return Result(META, meta="cancel")
    expect = pending.get("expect")
    if expect in ("enemy", "ally"):
        combat = state.get("combat") or {}
        if tokens[0] in {"on", "at"}:
            tokens = tokens[1:]
        tgt = _resolve_target(tokens, combat, cfg)
        if expect == "ally" and tgt is not None and tgt.kind == "enemy" and len(tokens) == 1:
            tgt = Target("ally", tgt.index)  # "two" means player two here
        if tgt is None:
            return parse(text, state, cfg)  # maybe they said a whole new command instead
        action = dict(pending["action"])
        ask = _apply_target(action, pending["target_type"], tgt, combat, pending.get("what", ""))
        if ask:
            return ask
        return Result(ACTION, [action], speech=pending.get("what", "") + _describe_target(action, combat))
    if expect == "map_side":
        matches = pending["matches"]
        ordered = _map_nodes_left_to_right(state)
        pos = matches[0] if "left" in tokens else matches[-1] if "right" in tokens else None
        if pos is None:
            return parse(text, state, cfg)
        orig, node = ordered[pos]
        return Result(ACTION, [{"type": "select_map_node", "index": orig}], speech=str(node.get("type")))
    return parse(text, state, cfg)


def speech_hints(state: dict) -> str:
    """Names currently on screen, given to speech-to-text so unusual names are spelled right."""
    names: list[str] = []
    combat = state.get("combat") or {}
    names += [c.get("name", "") for c in combat.get("hand") or []]
    names += [e.get("name", "") for e in combat.get("enemies") or []]
    names += [a.get("name", "") for a in combat.get("allies") or []]
    overlay = state.get("overlay") or {}
    names += [c.get("name", "") for c in overlay.get("cards") or []]
    names += [o.get("label", "") for o in (state.get("event") or {}).get("options") or []]
    names += [i.get("name", "") for i in (state.get("shop") or {}).get("items") or []]
    names += [q.get("name", "") for q in (state.get("player") or {}).get("potions") or [] if q]
    seen: list[str] = []
    for n in names:
        if n and n not in seen:
            seen.append(n)
    return "Jarvis, play card on enemy, end turn. " + ", ".join(seen[:40])
