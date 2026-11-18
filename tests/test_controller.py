from jarvis.config import Config
from jarvis.main import Controller
from test_parser import COMBAT, MAP


class FakeBackend:
    def __init__(self, state):
        self.s = state
        self.actions = []

    def state(self):
        return self.s

    def act(self, action):
        self.actions.append(action)
        return True, "ok"


def make(state, **cfg):
    backend = FakeBackend(state)
    said = []
    ctl = Controller(Config(**cfg), backend, say=said.append, beep=lambda k: None)
    return ctl, backend, said


def test_always_listen_toggles_by_voice():
    ctl, _, _ = make(MAP)
    ctl.handle("Jarvis always listen", handsfree=False)
    assert ctl.always_listen
    ctl.handle("Jarvis stop listening", handsfree=False)
    assert not ctl.always_listen and not ctl.combat_mode


def test_handsfree_runs_clear_commands():
    ctl, backend, _ = make(MAP)
    ctl.handle("go left", handsfree=True)
    assert backend.actions == [{"type": "select_map_node", "index": 1}]


def test_handsfree_ignores_chatter():
    ctl, backend, said = make(COMBAT)
    for text in ["what are we having for dinner", "lol that was so funny",
                 "okay so I think we should go left and then maybe play strike on the jaw worm next turn"]:
        ctl.handle(text, handsfree=True)
    assert backend.actions == [] and said == []


def test_long_command_still_works_with_wake_word():
    ctl, backend, _ = make(COMBAT)
    ctl.handle("Jarvis okay so please go ahead and play the third card in my hand on the second enemy",
               handsfree=False)
    assert backend.actions == [{"type": "play_card", "cardIndex": 2, "targetIndex": 1}]


def test_always_listen_default_from_config():
    ctl, _, _ = make(MAP, always_listen_default=True)
    assert ctl.always_listen
