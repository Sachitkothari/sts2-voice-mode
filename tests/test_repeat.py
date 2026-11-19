"""'Play two strikes' etc. against a simulated fight: hand positions shift, energy runs out, enemies die."""
import copy

import pytest

from jarvis.config import Config
from jarvis.main import Controller
from jarvis.parser import ACTION, parse
from test_parser import COMBAT, one


class SimFight:
    """Minimal fake of the mod: removes played cards, spends energy, deals Strike damage, enforces targetId."""

    def __init__(self, state):
        self.s = copy.deepcopy(state)
        for i, e in enumerate(self.s["combat"]["enemies"]):
            e["id"] = 100 + i
        self.sent = []

    def state(self):
        return copy.deepcopy(self.s)

    @property
    def last_state(self):
        return self.state()

    def act(self, a):
        self.sent.append(a)
        if a["type"] == "end_turn":
            return True, "Turn ended"
        c = self.s["combat"]
        card = c["hand"][a["cardIndex"]]
        if card["cost"] > c["energy"]:
            return False, "Card cannot be played"
        if "targetId" in a:
            tgt = next((e for e in c["enemies"] if e["id"] == a["targetId"]), None)
            if tgt is None:
                return False, "Target is gone"
            tgt["hp"] -= 6
            c["enemies"] = [e for e in c["enemies"] if e["hp"] > 0]
        c["energy"] -= card["cost"]
        c["hand"].pop(a["cardIndex"])
        for i, h in enumerate(c["hand"]):
            h["index"] = i
            h["playable"] = h["cost"] <= c["energy"]
        return True, "Card played"


def run(text, state=COMBAT, followup=None):
    sim = SimFight(state)
    said = []
    ctl = Controller(Config(), sim, say=said.append, beep=lambda k: None)
    ctl.handle(text, handsfree=False)
    if followup:
        ctl.handle(followup, handsfree=False)
    return sim, said


def test_two_strikes_follow_the_same_enemy_as_hand_shifts():
    sim, said = run("Jarvis play two strikes on the jaw worm")
    # Strike is at hand slots 0 and 4; after the first play the second one has moved to slot 3.
    assert sim.sent == [{"type": "play_card", "cardIndex": 0, "targetId": 101},
                        {"type": "play_card", "cardIndex": 3, "targetId": 101}]
    assert said == []


def test_stops_when_out_of_energy():
    s = copy.deepcopy(COMBAT)
    s["combat"]["energy"] = 1
    sim, said = run("two strikes on jaw worm", s)
    assert sim.sent[1:] == [{"type": "end_turn"}]  # 0 energy, no 0-cost card -> turn ends
    assert said == ["Out of energy. Turn ended."]


def test_stops_when_target_dies():
    s = copy.deepcopy(COMBAT)
    s["combat"]["enemies"][1]["hp"] = 6
    sim, said = run("strike twice on the jaw worm", s)
    assert len(sim.sent) == 2 and said == ["Played 1 Strike. The target is dead."]
    assert all(a.get("targetId") == 101 for a in sim.sent)  # never switched to a different enemy


def test_asked_for_more_than_in_hand():
    sim, said = run("play three defends")
    assert len(sim.sent) == 1 and said == ["Played 1 Defend. You only had 1."]


def test_all_strikes_asks_for_target_once():
    sim, said = run("play all strikes", followup="the jaw worm")
    assert [a["targetId"] for a in sim.sent] == [101, 101] and len(sim.sent) == 2


@pytest.mark.parametrize("text,count,target", [
    ("play two strikes on the jaw worm", 2, 1),
    ("both strikes on the second enemy", 2, 1),
    ("strike twice on louse two", 2, 2),
    ("play to strikes on jaw worm", 2, 1),
    ("play all my strikes on the jaw worm", 2, 1),
])
def test_count_parsing(text, count, target):
    a = one(text)
    assert a["type"] == "play_card_repeat" and a["name"] == "strike" and a["count"] == count
    assert a["targetIndex"] == target


@pytest.mark.parametrize("text,expected", [
    ("three on one", {"type": "play_card", "cardIndex": 2, "targetIndex": 0}),
    ("two on one", {"type": "play_card", "cardIndex": 1}),  # card 2 is Defend: no target needed
    ("play two", {"type": "play_card", "cardIndex": 1}),
    ("play the second card", {"type": "play_card", "cardIndex": 1}),
])
def test_numbers_are_still_card_positions(text, expected):
    assert one(text) == expected


def test_defend_plurals():
    for text in ("play two defends", "play two defense", "defend 3 times"):
        r = parse(text, COMBAT)
        assert r.kind == ACTION and r.actions[0]["name"] == "defend", text
