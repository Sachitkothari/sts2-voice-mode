import copy

import pytest

from jarvis.parser import (ACTION, CLARIFY, CONFIRM, INFO, META, NONE, ParserConfig, parse,
                           resolve_followup, yes_no)


def cmds(*types):
    return [{"type": t} for t in types]


COMBAT = {
    "context": "combat",
    "player": {"hp": 60, "maxHp": 80, "gold": 99,
               "potions": [{"slot": 0, "name": "Fire Potion", "targetType": "AnyEnemy"},
                           {"slot": 1, "name": "Block Potion", "targetType": "Self"}]},
    "available_commands": cmds("play_card", "end_turn", "use_potion"),
    "combat": {
        "energy": 3,
        "hand": [
            {"index": 0, "name": "Strike", "targetType": "AnyEnemy", "cost": 1, "playable": True},
            {"index": 1, "name": "Defend", "targetType": "Self", "cost": 1, "playable": True},
            {"index": 2, "name": "Bash+", "targetType": "AnyEnemy", "cost": 2, "playable": True},
            {"index": 3, "name": "Shrug It Off", "targetType": "Self", "cost": 1, "playable": True},
            {"index": 4, "name": "Strike", "targetType": "AnyEnemy", "cost": 1, "playable": True},
        ],
        "enemies": [
            {"index": 0, "name": "Louse", "hp": 10, "intents": [{"type": "Attack", "damage": 5}]},
            {"index": 1, "name": "Jaw Worm", "hp": 40, "intents": [{"type": "Attack", "damage": 11}]},
            {"index": 2, "name": "Louse", "hp": 12, "intents": [{"type": "Buff"}]},
        ],
        "allies": [],
    },
}

COOP = copy.deepcopy(COMBAT)
COOP["combat"]["hand"].append({"index": 5, "name": "Rally", "targetType": "AnyAlly", "cost": 1, "playable": True})
COOP["combat"]["hand"].append({"index": 6, "name": "Patch Up", "targetType": "AnyPlayer", "cost": 1, "playable": True})
COOP["combat"]["allies"] = [{"index": 0, "name": "AlexTheGreat", "hp": 50}, {"index": 1, "name": "Sam", "hp": 30}]


def one(text, state=COMBAT, cfg=None):
    r = parse(text, state, cfg)
    assert r.kind == ACTION, (r.kind, r.speech)
    assert len(r.actions) == 1
    return r.actions[0]


@pytest.mark.parametrize("text,expected", [
    ("Jarvis, play bash on the jaw worm", {"type": "play_card", "cardIndex": 2, "targetIndex": 1}),
    ("hey jarvis bash on jaw worm", {"type": "play_card", "cardIndex": 2, "targetIndex": 1}),
    ("play card three on enemy two", {"type": "play_card", "cardIndex": 2, "targetIndex": 1}),
    ("3 on 2", {"type": "play_card", "cardIndex": 2, "targetIndex": 1}),
    ("play strike on louse two", {"type": "play_card", "cardIndex": 0, "targetIndex": 2}),
    ("strike on louse", {"type": "play_card", "cardIndex": 0, "targetIndex": 0}),
    ("play defend", {"type": "play_card", "cardIndex": 1}),
    ("shrug it off", {"type": "play_card", "cardIndex": 3}),
    ("Jarvis play shrug", {"type": "play_card", "cardIndex": 3}),
    ("play to", {"type": "play_card", "cardIndex": 1}),
    ("potion one on enemy two", {"type": "use_potion", "slot": 0, "targetIndex": 1}),
    ("drink block potion", {"type": "use_potion", "slot": 1}),
])
def test_combat_actions(text, expected):
    assert one(text) == expected


@pytest.mark.parametrize("text,card,target", [
    ("play the third card on the second enemy", 2, 1),
    ("use my third card on the second enemy", 2, 1),
    ("play card number 3 on enemy number 2", 2, 1),
    ("play the 3rd card at the second monster", 2, 1),
    ("play the third one on the second one", 2, 1),
    ("hit the jaw worm with bash", 2, 1),
    ("bash the jaw worm", 2, 1),
    ("play bash on the middle enemy", 2, 1),
    ("play bash on the last enemy", 2, 2),
    ("play strike on the left enemy", 0, 0),
    ("strike the second louse", 0, 2),
    ("attack the jaw worm with strike", 0, 1),
])
def test_natural_phrasing(text, card, target):
    assert one(text) == {"type": "play_card", "cardIndex": card, "targetIndex": target}


@pytest.mark.parametrize("text,expected", [
    ("rally the second player", {"type": "play_card", "cardIndex": 5, "allyIndex": 1}),
    ("play rally on my second teammate", {"type": "play_card", "cardIndex": 5, "allyIndex": 1}),
    ("patch up myself", {"type": "play_card", "cardIndex": 6, "self": True}),
])
def test_natural_phrasing_coop(text, expected):
    assert one(text, COOP) == expected


def test_targeted_card_without_target_asks_then_resolves():
    r = parse("play bash", COMBAT)
    assert r.kind == CLARIFY and "which enemy" in r.speech.lower()
    r2 = resolve_followup("the jaw worm", COMBAT, r.followup)
    assert r2.kind == ACTION and r2.actions == [{"type": "play_card", "cardIndex": 2, "targetIndex": 1}]
    r3 = resolve_followup("three", COMBAT, r.followup)
    assert r3.actions == [{"type": "play_card", "cardIndex": 2, "targetIndex": 2}]


def test_single_enemy_needs_no_target():
    s = copy.deepcopy(COMBAT)
    s["combat"]["enemies"] = s["combat"]["enemies"][1:2]
    assert one("play bash", s) == {"type": "play_card", "cardIndex": 2, "targetIndex": 0}


def test_end_turn_confirms_when_energy_left():
    r = parse("Jarvis end turn", COMBAT)
    assert r.kind == CONFIRM and r.actions == [{"type": "end_turn"}]
    assert yes_no("yes") == "yes" and yes_no("no") == "no" and yes_no("play strike") is None


def test_end_turn_without_energy_is_immediate():
    s = copy.deepcopy(COMBAT)
    s["combat"]["energy"] = 0
    assert one("end my turn", s) == {"type": "end_turn"}
    assert one("end turn", COMBAT, ParserConfig(confirm_end_turn_with_energy=False)) == {"type": "end_turn"}


def test_unplayable_and_unknown_cards():
    s = copy.deepcopy(COMBAT)
    s["combat"]["hand"][1]["playable"] = False
    assert parse("play defend", s).kind == INFO
    assert parse("play whirlwind", COMBAT).kind == NONE
    assert parse("what are we doing for dinner", COMBAT).kind == NONE


def test_prefers_playable_duplicate():
    s = copy.deepcopy(COMBAT)
    s["combat"]["hand"][0]["playable"] = False
    assert one("strike on jaw worm", s)["cardIndex"] == 4


# ------------------------------------------------------------------- co-op

def test_coop_targets():
    cfg = ParserConfig(ally_nicknames={"alex": "AlexTheGreat"})
    assert one("play rally on alex", COOP, cfg) == {"type": "play_card", "cardIndex": 5, "allyIndex": 0}
    assert one("rally on sam", COOP) == {"type": "play_card", "cardIndex": 5, "allyIndex": 1}
    assert one("rally on player two", COOP) == {"type": "play_card", "cardIndex": 5, "allyIndex": 1}
    assert one("patch up on me", COOP) == {"type": "play_card", "cardIndex": 6, "self": True}
    assert one("patch up", COOP) == {"type": "play_card", "cardIndex": 6, "self": True}
    assert one("patch up on sam", COOP) == {"type": "play_card", "cardIndex": 6, "allyIndex": 1}


def test_coop_ally_card_without_target_asks():
    r = parse("play rally", COOP)
    assert r.kind == CLARIFY
    assert resolve_followup("two", COOP, r.followup).actions == [
        {"type": "play_card", "cardIndex": 5, "allyIndex": 1}]


def test_info_queries():
    assert "Strike" in parse("Jarvis read my hand", COMBAT).speech
    assert "Jaw Worm" in parse("what are the enemies doing", COOP).speech
    assert "AlexTheGreat" in parse("what are the enemies doing", COOP).speech
    assert "60" in parse("how much health do I have", COMBAT).speech


def test_meta():
    assert parse("Jarvis combat mode", COMBAT).meta == "combat_on"
    assert parse("combat mode off", COMBAT).meta == "combat_off"
    assert parse("cancel", COMBAT).kind == META


# ------------------------------------------------------------------- other screens

REWARDS = {"context": "combat", "available_commands": cmds("select_reward", "proceed"),
           "overlay": {"type": "rewards", "canProceed": True, "rewards": [
               {"index": 0, "type": "gold", "description": "25 Gold"},
               {"index": 1, "type": "potion", "description": "Fire Potion"},
               {"index": 2, "type": "card", "description": "Card Reward"}]}}

CARD_PICK = {"context": "combat", "available_commands": cmds("select_card", "skip"),
             "overlay": {"type": "card_selection", "canSkip": True, "cards": [
                 {"index": 0, "name": "Uppercut"}, {"index": 1, "name": "Pommel Strike"},
                 {"index": 2, "name": "Inflame"}]}}

HAND_SELECT = {"context": "combat", "available_commands": cmds("choose_hand_cards", "confirm_selection"),
               "overlay": {"type": "hand_select", "prompt": "Choose 2 cards to discard", "cards": [
                   {"index": 0, "name": "Strike"}, {"index": 1, "name": "Defend"}, {"index": 2, "name": "Wound"}]}}

MAP = {"context": "map", "available_commands": cmds("select_map_node"),
       "map": {"availableNodes": [
           {"coord": {"row": 3, "col": 5}, "type": "Elite"},
           {"coord": {"row": 3, "col": 1}, "type": "Monster"},
           {"coord": {"row": 3, "col": 3}, "type": "RestSite"}]}}

SHOP = {"context": "shop", "available_commands": cmds("shop_buy", "shop_leave"),
        "shop": {"isOpen": True, "gold": 200, "items": [
            {"index": 0, "type": "card", "name": "Uppercut", "cost": 75, "affordable": True},
            {"index": 1, "type": "relic", "name": "Vajra", "cost": 250, "affordable": False},
            {"index": 2, "type": "card_removal", "name": "Remove Card", "cost": 75, "affordable": True}]}}

EVENT = {"context": "event", "available_commands": cmds("select_event_option"),
         "event": {"title": "Big Fish", "options": [
             {"index": 0, "label": "Banana", "locked": False}, {"index": 1, "label": "Donut", "locked": False}]}}

REST = {"context": "rest", "available_commands": cmds("rest_option"),
        "rest": {"options": [{"index": 0, "id": "rest", "name": "Rest", "enabled": True},
                             {"index": 1, "id": "smith", "name": "Smith", "enabled": True}]}}


def test_rewards():
    assert one("take gold", REWARDS) == {"type": "select_reward", "rewardIndex": 0}
    assert one("take the card", REWARDS) == {"type": "select_reward", "rewardIndex": 2}
    assert one("reward two", REWARDS) == {"type": "select_reward", "rewardIndex": 1}
    assert one("take two", REWARDS) == {"type": "select_reward", "rewardIndex": 1}
    assert one("proceed", REWARDS) == {"type": "proceed"}
    assert parse("take everything", REWARDS).meta == "take_all_rewards"


def test_card_pick():
    assert one("pick pommel strike", CARD_PICK) == {"type": "select_card", "cardIndex": 1}
    assert one("take card three", CARD_PICK) == {"type": "select_card", "cardIndex": 2}
    assert one("skip", CARD_PICK) == {"type": "skip"}


def test_hand_select_multi():
    r = parse("one and three", HAND_SELECT)
    assert r.actions == [{"type": "choose_hand_cards", "cardIndex": 0}, {"type": "choose_hand_cards", "cardIndex": 2}]
    assert one("discard wound", HAND_SELECT) == {"type": "choose_hand_cards", "cardIndex": 2}
    assert one("confirm", HAND_SELECT) == {"type": "confirm_selection"}


def test_map():
    # left to right is: Monster(col1, orig 1), RestSite(col3, orig 2), Elite(col5, orig 0)
    assert one("go left", MAP) == {"type": "select_map_node", "index": 1}
    assert one("right", MAP) == {"type": "select_map_node", "index": 0}
    assert one("node two", MAP) == {"type": "select_map_node", "index": 2}
    assert one("go to the elite", MAP) == {"type": "select_map_node", "index": 0}
    assert one("campfire", MAP) == {"type": "select_map_node", "index": 2}


def test_shop():
    assert one("buy uppercut", SHOP) == {"type": "shop_buy", "itemIndex": 0}
    assert parse("buy vajra", SHOP).kind == INFO
    assert one("remove a card", SHOP) == {"type": "shop_buy", "itemIndex": 2}
    assert one("leave", SHOP) == {"type": "shop_leave"}


def test_event_and_rest():
    assert one("donut", EVENT) == {"type": "select_event_option", "optionIndex": 1}
    assert one("option one", EVENT) == {"type": "select_event_option", "optionIndex": 0}
    assert one("upgrade", REST) == {"type": "rest_option", "option": "smith"}
    assert one("rest", REST) == {"type": "rest_option", "option": "rest"}
