"""Several commands in one sentence ('strike, defend and bash') and 'play all cards', against a simulated fight."""
import copy

import pytest

from jarvis.config import Config
from jarvis.main import Controller
from jarvis.parser import ACTION, CLARIFY, INFO, NONE, parse
from test_parser import COMBAT
from test_repeat import SimFight


class Sim(SimFight):
    def act(self, a):
        if a["type"] == "end_turn":
            self.sent.append(a)
            return True, "Turn ended"
        return super().act(a)


def run(text, state=COMBAT, followup=None):
    sim = Sim(state)
    said = []
    ctl = Controller(Config(), sim, say=said.append, beep=lambda k: None)
    ctl.handle(text, handsfree=False)
    if followup:
        ctl.handle(followup, handsfree=False)
    return sim, said


def names_played(sim, state=COMBAT):
    """Replays sim.sent against a fresh copy to recover which card names were played."""
    hand = [c["name"] for c in copy.deepcopy(state)["combat"]["hand"]]
    out = []
    for a in sim.sent:
        if a["type"] == "end_turn":
            out.append("END")
        else:
            out.append(hand.pop(a["cardIndex"]))
    return out


# ------------------------------------------------------------------------------------------- parsing

@pytest.mark.parametrize("text", [
    "play defend, shrug it off",
    "play defend and shrug it off",
    "Jarvis, play defend then shrug it off.",
    "defend and then shrug it off",
    "play, defend, shrug it off",
])
def test_queue_parsing(text):
    r = parse(text, COMBAT)
    assert r.kind == ACTION, (r.kind, r.speech)
    q = r.actions[0]
    assert q["type"] == "play_queue"
    assert [it["name"] for it in q["items"]] == ["defend", "shrug it off"]


def test_single_commands_with_commas_still_work():
    for text in ("Okay, play defend.", "Play bash, on the jaw worm.", "Jarvis, end turn."):
        r = parse(text, COMBAT)
        assert r.kind == ACTION and r.actions[0]["type"] != "play_queue", text


def test_queue_with_end_turn_last():
    q = parse("defend and shrug it off and end turn", COMBAT).actions[0]
    assert q["end_turn"] is True and len(q["items"]) == 2
    assert parse("end turn and defend", COMBAT).kind == INFO


def test_untargeted_card_borrows_target_from_same_sentence():
    q = parse("bash on the jaw worm then strike", COMBAT).actions[0]
    assert q["targetIndex"] == 1 and q["items"][1].get("needs_enemy")


def test_queue_without_any_target_asks_once():
    r = parse("strike, defend, and bash", COMBAT)
    assert r.kind == CLARIFY and "which enemy" in r.speech.lower()


def test_and_inside_a_card_name_is_not_a_separator():
    s = copy.deepcopy(COMBAT)
    s["combat"]["hand"].append({"index": 5, "name": "Sword and Board", "targetType": "Self", "cost": 1,
                                "playable": True})
    assert parse("play sword and board", s).actions == [{"type": "play_card", "cardIndex": 5}]
    q = parse("defend and sword and board", s).actions[0]
    assert [it["name"] for it in q["items"]] == ["defend", "sword and board"]


def test_unknown_card_in_queue_fails_whole_command():
    r = parse("play defend and whirlwind", COMBAT)
    assert r.kind == NONE


# ------------------------------------------------------------------------------------------- running

def test_queue_plays_in_order_as_hand_shifts():
    sim, said = run("play strike, defend, and bash on the jaw worm")
    # Strike, Defend = 2 energy; Bash costs 2 but only 1 is left -> skipped and reported.
    assert names_played(sim) == ["Strike", "Defend"]
    assert sim.sent[0]["targetId"] == 101  # borrowed the jaw worm from "bash on the jaw worm"
    assert said == ["Played Strike and Defend. Bash+: not enough energy."]


def test_queue_skips_unaffordable_and_keeps_going():
    sim, said = run("bash on the jaw worm, then shrug it off, then strike")
    assert names_played(sim) == ["Bash+", "Shrug It Off", "END"]
    assert said == ["Played Bash+ and Shrug It Off. Strike: not enough energy.", "Out of energy. Turn ended."]


def test_queue_clarify_then_runs():
    sim, said = run("strike, defend and strike", followup="jaw worm")
    assert names_played(sim) == ["Strike", "Defend", "Strike", "END"]
    assert [a.get("targetId") for a in sim.sent] == [101, None, 101, None]
    assert said == ["Strike, Defend, Strike on which enemy?", "Out of energy. Turn ended."]


def test_queue_then_end_turn():
    sim, said = run("defend and shrug it off and end turn")
    assert names_played(sim) == ["Defend", "Shrug It Off", "END"]
    assert said == []


# ------------------------------------------------------------------------------------------- play all

@pytest.mark.parametrize("text", ["play all cards", "play everything", "play my hand", "play all my cards",
                                  "play all"])
def test_play_all_parsing_asks_target_with_several_enemies(text):
    r = parse(text, COMBAT)
    assert r.kind == CLARIFY and r.followup["action"]["type"] == "play_all", text


def test_play_all_strikes_is_still_a_repeat():
    r = parse("play all strikes on the jaw worm", COMBAT)
    assert r.actions[0]["type"] == "play_card_repeat"


def test_play_all_until_out_of_energy():
    sim, said = run("play all cards on the jaw worm")
    # Left to right: Strike (1), Defend (1), Bash+ (2, unaffordable -> skipped), Shrug It Off (1). 3 energy.
    assert names_played(sim) == ["Strike", "Defend", "Shrug It Off", "END"]
    assert sim.sent[0]["targetId"] == 101


def test_play_all_with_one_enemy_needs_no_target():
    s = copy.deepcopy(COMBAT)
    s["combat"]["enemies"] = s["combat"]["enemies"][1:2]
    s["combat"]["energy"] = 10
    sim, said = run("play all cards", s)
    assert names_played(sim, s) == ["Strike", "Defend", "Bash+", "Shrug It Off", "Strike"]


def test_play_all_after_clarify():
    sim, said = run("play everything", followup="the second louse")
    assert names_played(sim) == ["Strike", "Defend", "Shrug It Off", "END"]
    assert sim.sent[0]["targetId"] == 102


# ------------------------------------------------------------------------------------------- auto end turn

def test_single_play_to_zero_energy_ends_turn():
    s = copy.deepcopy(COMBAT)
    s["combat"]["energy"] = 1
    sim, said = run("play defend", s)
    assert names_played(sim, s) == ["Defend", "END"]
    assert said == ["Out of energy. Turn ended."]


def test_energy_left_does_not_end_turn():
    sim, said = run("play defend")
    assert names_played(sim) == ["Defend"]


def test_zero_cost_card_in_hand_keeps_turn():
    s = copy.deepcopy(COMBAT)
    s["combat"]["energy"] = 1
    s["combat"]["hand"].append({"index": 5, "name": "Anger", "targetType": "AnyEnemy", "cost": 0, "playable": True})
    sim, said = run("play defend", s)
    assert names_played(sim, s) == ["Defend"]
    assert said == []


def test_auto_end_turn_can_be_turned_off():
    s = copy.deepcopy(COMBAT)
    s["combat"]["energy"] = 1
    sim = Sim(s)
    ctl = Controller(Config(auto_end_turn=False), sim, say=lambda t: None, beep=lambda k: None)
    ctl.handle("play defend", handsfree=False)
    assert all(a["type"] != "end_turn" for a in sim.sent)
