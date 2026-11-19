"""Jarvis: voice control for Slay the Spire 2.

Run:   .venv\\Scripts\\python -m jarvis.main            (voice)
       .venv\\Scripts\\python -m jarvis.main --text     (type commands instead; for testing)
       .venv\\Scripts\\python -m jarvis.main --mics     (list microphones)
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from . import config as config_mod
from .backend import ApiBackend, GameUnavailable
from .parser import (ACTION, CLARIFY, CONFIRM, INFO, META, NONE, ParserConfig, Result, parse,
                     resolve_followup, speech_hints, yes_no)

LOG_PATH = Path(__file__).resolve().parent.parent / "jarvis.log"
log = logging.getLogger("jarvis")


class Controller:
    """Decides what to do with each sentence. Audio-free so it can be driven by typed text too."""

    def __init__(self, cfg: config_mod.Config, backend: ApiBackend, say, beep, last_spoken=lambda: ""):
        self.cfg = cfg
        self.last_spoken = last_spoken
        self.backend = backend
        self.say = say
        self.beep = beep
        self.pcfg = ParserConfig(ally_nicknames=cfg.ally_nicknames)
        self.pending: dict | None = None      # {"confirm": [actions]} or {"followup": {...}}
        self.combat_mode = cfg.combat_mode_default
        self.always_listen = cfg.always_listen_default
        self._last_unreachable = 0.0

    # Returns True if Jarvis should keep listening without the wake word (it asked a question).
    def handle(self, text: str, handsfree: bool) -> bool:
        try:
            state = self.backend.state()
        except GameUnavailable:
            if time.monotonic() - self._last_unreachable > 20:
                self.say("I can't reach the game. Is it running with the mod enabled?")
                self._last_unreachable = time.monotonic()
            return False

        pending, self.pending = self.pending, None
        if pending and "confirm" in pending:
            yn = yes_no(text)
            if yn == "yes":
                self.run_actions(pending["confirm"], "", state)
                return False
            if yn == "no":
                self.say("Okay.")
                return False
        if pending and "followup" in pending:
            result = resolve_followup(text, state, pending["followup"], self.pcfg)
        else:
            result = parse(text, state, self.pcfg)
        log.info("heard=%r context=%s overlay=%s -> %s %s %s", text, state.get("context"),
                 (state.get("overlay") or {}).get("type"), result.kind, result.actions, result.meta)

        if handsfree and not pending:
            # No wake word was said: only act on clear commands, never on chatter.
            if len(text.split()) > self.cfg.handsfree_max_words:
                return False
            if result.kind == NONE or (result.kind == ACTION and result.confidence < self.cfg.handsfree_min_confidence):
                return False
        return self.apply(result, state)

    def apply(self, r: Result, state: dict) -> bool:
        if r.kind == ACTION:
            self.run_actions(r.actions, r.speech, state)
        elif r.kind == INFO:
            self.say(r.speech)
        elif r.kind == CONFIRM:
            self.pending = {"confirm": r.actions}
            self.beep("ask")
            self.say(r.speech)
            return True
        elif r.kind == CLARIFY:
            self.pending = {"followup": r.followup}
            self.beep("ask")
            self.say(r.speech)
            return True
        elif r.kind == META:
            self.meta(r)
        else:
            self.beep("error")
            if r.speech:
                self.say(r.speech)
        return False

    def run_actions(self, actions: list[dict], speech: str, state: dict):
        if len(actions) == 1 and actions[0].get("type") == "play_card_repeat":
            self.play_repeat(actions[0], speech, state)
            return
        if len(actions) == 1 and actions[0].get("type") == "play_queue":
            self.play_queue(actions[0], speech, state)
            return
        if len(actions) == 1 and actions[0].get("type") == "play_all":
            self.play_all(actions[0], speech, state)
            return
        for i, action in enumerate(actions):
            try:
                ok, msg = self.backend.act(action)
            except GameUnavailable:
                self.say("Lost connection to the game.")
                return
            log.info("action %s -> %s %s", action, ok, msg)
            if not ok:
                self.beep("error")
                if self.cfg.speak_errors:
                    self.say(_friendly_error(msg))
                return
            if i < len(actions) - 1:
                time.sleep(0.35)
        self.beep("ok")
        if self.cfg.speak_actions and speech:
            self.say(speech)
        if any(a.get("type") == "play_card" for a in actions):
            self.auto_end_turn()

    def play_repeat(self, rep: dict, speech: str, state: dict):
        """Plays several copies of one card ("two strikes on jaw worm"). The hand and enemy positions shift
        after every play, so each copy is looked up again in the fresh state, and the enemy is followed by its
        stable id."""
        from .textnorm import normalize_name

        target = {k: rep[k] for k in ("allyIndex", "self") if k in rep}
        enemies = (state.get("combat") or {}).get("enemies") or []
        if "targetIndex" in rep:
            ti = rep["targetIndex"]
            enemy_id = enemies[ti].get("id") if ti < len(enemies) else None
            target["targetId" if enemy_id is not None else "targetIndex"] = enemy_id if enemy_id is not None else ti
        name, display, want = rep["name"], rep.get("display", rep["name"]), rep["count"]
        plural = display if display.endswith("s") else display + "s"

        played, reason, st = 0, "", state
        for _ in range(want):
            combat = st.get("combat") or {}
            if st.get("context") != "combat" or (st.get("overlay") or {}).get("type"):
                reason = "" if st.get("context") != "combat" else "The game is asking you to choose something."
                break
            hand = combat.get("hand") or []
            copies = [i for i, c in enumerate(hand) if normalize_name(c.get("name", "")) == name]
            playable = [i for i in copies if hand[i].get("playable", True)]
            if not playable:
                reason = "Out of energy." if copies else f"No more {plural} in your hand."
                break
            try:
                ok, msg = self.backend.act({"type": "play_card", "cardIndex": playable[0], **target})
            except GameUnavailable:
                self.say("Lost connection to the game.")
                return
            log.info("repeat %s #%d -> %s %s", name, played + 1, ok, msg)
            if not ok:
                reason = "The target is dead." if "gone" in msg.lower() else _friendly_error(msg)
                break
            played += 1
            if played < want:
                time.sleep(0.15)
                st = getattr(self.backend, "last_state", None) or self.backend.state()

        if played == want and want == rep.get("requested", want):
            self.beep("ok")
            if self.cfg.speak_actions and speech:
                self.say(speech)
        else:
            self.beep("ok" if played else "error")
            if played == want:  # asked for more copies than were in hand
                reason = f"You only had {want}."
            if not (played and reason == "Out of energy."):  # auto end turn will say it
                self.say(f"Played {played} {display if played == 1 else plural}. {reason}".strip())
        if played:
            self.auto_end_turn()

    # ------------------------------------------------------------------ several cards in one command
    # Hand positions shift after every play, so each card is looked up again by name in the fresh state, and
    # enemies are followed by their stable id.

    def _fresh_state(self) -> dict:
        return getattr(self.backend, "last_state", None) or self.backend.state()

    @staticmethod
    def _freeze_enemy(spec: dict, state: dict) -> dict:
        """{'targetIndex': 1} -> {'targetId': <that enemy's id>} so it survives enemies dying or moving."""
        out = {k: spec[k] for k in ("allyIndex", "self") if k in spec}
        if "targetIndex" in spec:
            enemies = (state.get("combat") or {}).get("enemies") or []
            ti = spec["targetIndex"]
            eid = enemies[ti].get("id") if ti < len(enemies) else None
            out["targetId" if eid is not None else "targetIndex"] = eid if eid is not None else ti
        return out

    @staticmethod
    def _live_enemy(spec: dict, state: dict) -> dict | None:
        """The enemy target to send now, or None if the chosen enemy is dead and it's unclear who to hit instead.
        If only one enemy is left, it is used."""
        enemies = (state.get("combat") or {}).get("enemies") or []
        if "targetId" in spec and any(e.get("id") == spec["targetId"] for e in enemies):
            return {"targetId": spec["targetId"]}
        if "targetIndex" in spec and "targetId" not in spec and spec["targetIndex"] < len(enemies):
            return {"targetIndex": spec["targetIndex"]}
        if len(enemies) == 1:
            eid = enemies[0].get("id")
            return {"targetId": eid} if eid is not None else {"targetIndex": 0}
        return None

    @staticmethod
    def _blocked(st: dict) -> str | None:
        """Why we must stop playing cards, or None if we can keep going."""
        if st.get("context") != "combat":
            return ""
        if (st.get("overlay") or {}).get("type"):
            return "The game is asking you to choose something."
        return None

    def auto_end_turn(self) -> bool:
        """After a card play: if energy is 0 and no playable 0-cost card is left, end the turn.
        Returns True if the turn was ended."""
        if not self.cfg.auto_end_turn:
            return False
        try:
            st = self._fresh_state()
        except GameUnavailable:
            return False
        if self._blocked(st) is not None:
            return False
        combat = st.get("combat") or {}
        if combat.get("energy") != 0:
            return False
        if any(c.get("cost") == 0 and c.get("playable", True) for c in combat.get("hand") or []):
            return False
        try:
            ok, msg = self.backend.act({"type": "end_turn"})
        except GameUnavailable:
            return False
        log.info("auto end_turn -> %s %s", ok, msg)
        if ok:
            self.say("Out of energy. Turn ended.")
        return ok

    def play_queue(self, q: dict, speech: str, state: dict):
        """'Play strike, defend, and bludgeon': plays each in order. A card that can't be played (no energy, not
        in hand, target dead) is skipped and the rest still play."""
        from .textnorm import normalize_name

        default = self._freeze_enemy(q, state)
        played: list[str] = []
        skipped: list[str] = []
        stop = None
        st = state
        for item in q["items"]:
            if stop is not None:
                break
            if "potion" in item:
                try:
                    ok, msg = self.backend.act(item["potion"])
                except GameUnavailable:
                    self.say("Lost connection to the game.")
                    return
                log.info("queue potion %s -> %s %s", item["potion"], ok, msg)
                (played if ok else skipped).append(item["display"] if ok else f"{item['display']}: {_friendly_error(msg)}")
                if ok:
                    time.sleep(0.15)
                    st = self._fresh_state()
                continue
            spec = default if item.get("needs_enemy") else self._freeze_enemy(item, state)
            display = item["display"]
            for _ in range(item.get("count", 1)):
                if (stop := self._blocked(st)) is not None:
                    break
                hand = (st.get("combat") or {}).get("hand") or []
                copies = [i for i, c in enumerate(hand) if normalize_name(c.get("name", "")) == item["name"]]
                playable = [i for i in copies if hand[i].get("playable", True)]
                if not playable:
                    skipped.append(f"{display}: {'not enough energy' if copies else 'not in your hand'}")
                    break
                card = hand[playable[0]]
                target = {k: spec[k] for k in ("allyIndex", "self") if k in spec}
                if card.get("targetType") in ("AnyEnemy", "TargetedNoCreature"):
                    enemy = self._live_enemy(spec, st)
                    if enemy is None:
                        skipped.append(f"{display}: the target is dead")
                        break
                    target.update(enemy)
                try:
                    ok, msg = self.backend.act({"type": "play_card", "cardIndex": playable[0], **target})
                except GameUnavailable:
                    self.say("Lost connection to the game.")
                    return
                log.info("queue %s -> %s %s", display, ok, msg)
                if not ok:
                    skipped.append(f"{display}: {_friendly_error(msg)}")
                    break
                played.append(display)
                time.sleep(0.15)
                st = self._fresh_state()

        ended = False
        if q.get("end_turn") and stop is None:
            try:
                ok, msg = self.backend.act({"type": "end_turn"})
            except GameUnavailable:
                self.say("Lost connection to the game.")
                return
            log.info("queue end_turn -> %s %s", ok, msg)
            ended = ok
            if not ok:
                skipped.append(f"end turn: {_friendly_error(msg)}")

        if not skipped and not stop:
            self.beep("ok")
            if self.cfg.speak_actions and speech:
                self.say(speech)
            if played and not ended:
                self.auto_end_turn()
            return
        self.beep("ok" if played or ended else "error")
        parts = [f"Played {_join(played)}." if played else "Played nothing."]
        parts += [s[0].upper() + s[1:] + "." for s in skipped]
        if stop:
            parts.append(stop)
        if ended:
            parts.append("Turn ended.")
        self.say(" ".join(parts))
        if played and not ended and not stop:
            self.auto_end_turn()

    def play_all(self, a: dict, speech: str, state: dict):
        """'Play all cards': plays every card you can, left to right, until nothing playable is left.
        X-cost cards go last so they get whatever energy remains."""
        from .textnorm import normalize_name

        spec = self._freeze_enemy(a, state)
        played: list[str] = []
        given_up: set[str] = set()  # card names the game refused or that have no valid target
        stop = None
        st = state
        for _ in range(40):
            if (stop := self._blocked(st)) is not None:
                break
            combat = st.get("combat") or {}
            hand = combat.get("hand") or []
            allies = combat.get("allies") or []
            order = sorted(range(len(hand)), key=lambda i: (hand[i].get("cost") == "X", i))
            choice = None
            for i in order:
                card = hand[i]
                name = normalize_name(card.get("name", ""))
                if not card.get("playable", True) or name in given_up:
                    continue
                tt = card.get("targetType")
                if tt in ("AnyEnemy", "TargetedNoCreature"):
                    target = self._live_enemy(spec, st)
                elif tt == "AnyAlly":
                    target = ({"allyIndex": spec["allyIndex"]} if "allyIndex" in spec
                              else {"allyIndex": 0} if len(allies) == 1 else None)
                elif tt == "AnyPlayer":
                    target = {"allyIndex": spec["allyIndex"]} if "allyIndex" in spec else {"self": True}
                else:
                    target = {}
                if target is None:
                    given_up.add(name)
                    continue
                choice = (i, card, target)
                break
            if choice is None:
                break
            i, card, target = choice
            try:
                ok, msg = self.backend.act({"type": "play_card", "cardIndex": i, **target})
            except GameUnavailable:
                self.say("Lost connection to the game.")
                return
            log.info("play all %s -> %s %s", card.get("name"), ok, msg)
            if not ok:
                given_up.add(normalize_name(card.get("name", "")))
                continue
            played.append(card.get("name", "card"))
            time.sleep(0.15)
            st = self._fresh_state()

        self.beep("ok" if played else "error")
        if not played:
            self.say(stop or "Nothing could be played.")
        elif stop:
            self.say(f"Played {len(played)} cards. {stop}")
        elif self.cfg.speak_actions:
            self.say(f"Played {len(played)} cards.")
        if played and not stop:
            self.auto_end_turn()

    def meta(self, r: Result):
        if r.meta == "cancel":
            self.say("Cancelled.")
        elif r.meta == "combat_on":
            self.combat_mode = True
            self.say("Combat mode on. No wake word needed during fights. Say stop listening to end.")
        elif r.meta == "combat_off":
            self.combat_mode = False
            self.say("Combat mode off.")
        elif r.meta == "always_on":
            self.always_listen = True
            self.say("Always listening. No wake word needed on any screen. Say stop listening to end.")
        elif r.meta == "always_off":
            self.always_listen = False
            self.say("Always listening off." + (" Combat mode is still on." if self.combat_mode else ""))
        elif r.meta == "sleep":
            self.combat_mode = False
            self.always_listen = False
            self.say("Okay. Say Jarvis when you need me.")
        elif r.meta == "repeat":
            self.say(self.last_spoken() or "Nothing to repeat.")
        elif r.meta == "take_all_rewards":
            self.take_all_rewards()

    def take_all_rewards(self):
        taken = 0
        for _ in range(10):
            state = self.backend.state()
            rewards = (state.get("overlay") or {}).get("rewards") or []
            idx = next((i for i, rw in enumerate(rewards) if rw.get("type") in ("gold", "potion", "relic")), None)
            if idx is None:
                break
            ok, msg = self.backend.act({"type": "select_reward", "rewardIndex": idx})
            if not ok:
                self.say(_friendly_error(msg))
                break
            taken += 1
            time.sleep(0.5)
        state = self.backend.state()
        left = (state.get("overlay") or {}).get("rewards") or []
        self.beep("ok")
        if any(rw.get("type") == "card" for rw in left):
            self.say(f"Took {taken}. A card reward is left. Say take card, or proceed.")

    def in_combat(self) -> bool:
        try:
            return self.backend.state().get("context") == "combat"
        except GameUnavailable:
            return False


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _friendly_error(msg: str) -> str:
    m = msg.lower()
    if "not in play phase" in m:
        return "Wait for your turn."
    if "cannot be played" in m or "rejected" in m:
        return "The game won't let you play that."
    if "not enough gold" in m:
        return "Not enough gold."
    if "out of range" in m:
        return "That number doesn't exist."
    return msg[:120]


# ------------------------------------------------------------------------------------------------ runners

def run_text(cfg):
    backend = ApiBackend(cfg.api_url)
    ctl = Controller(cfg, backend, say=lambda s: print(f"JARVIS: {s}"), beep=lambda k: print(f"  [{k}]"))
    print("Type commands as you would say them (e.g. 'play bash on jaw worm'). Ctrl+C to quit.")
    for line in sys.stdin:
        if line.strip():
            ctl.handle(line.strip(), handsfree=False)


def calibrate(cfg, mic, fb, stt, wake) -> None:
    """Measures how loud the player's mic is and sets a digital boost so speech and 'Jarvis' are heard."""
    import numpy as np

    from .audio import FRAME, SPEECH_TARGET_RMS, gain_for, record

    for attempt in range(3):
        fb.say("Microphone setup. After the beep, say: Jarvis, play strike on the jaw worm.")
        fb.beep("wake")
        fb.wait()
        print("  Recording 5 seconds... say: 'Jarvis, play strike on the jaw worm'")
        audio = record(5.0, cfg.mic_device)
        gain, noise, speech = gain_for(audio)
        print(f"  background level {noise:.0f}, speech level {speech:.0f} -> boost x{gain:.1f}")
        if gain > 0:
            break
        fb.say("I couldn't hear you. Let's try again, a little louder.")
    else:
        fb.say("I still couldn't hear you. Check that the right microphone is the Windows default. Using maximum boost.")
        gain, noise = 40.0, 10.0

    boosted = np.clip(audio.astype(np.float32) * gain, -32768, 32767).astype(np.int16)
    cfg.mic_gain = round(gain, 2)
    cfg.min_speech_rms = round(max(250.0, min(SPEECH_TARGET_RMS * 0.25, noise * gain * 4)), 0)
    if wake is not None:
        wake.model.reset()
        score = max(max(wake.model.predict(boosted[k:k + FRAME]).values(), default=0)
                    for k in range(0, len(boosted) - FRAME, FRAME))
        wake.model.reset()
        print(f"  'Jarvis' score: {score:.2f} (needs {cfg.wake_threshold})")
        if 0.15 <= score < cfg.wake_threshold:
            cfg.wake_threshold = round(max(0.2, score * 0.7), 2)
            wake.threshold = cfg.wake_threshold
            print(f"  lowered wake threshold to {cfg.wake_threshold}")
    heard = stt.transcribe(boosted)
    print(f"  heard: {heard}")
    config_mod.save(cfg)
    fb.say(f"Done. I heard: {heard}" if heard else "Done.")
    fb.wait()


def run_voice(cfg, force_calibrate=False):
    from .audio import Mic, Segmenter
    from .speech import Feedback, Transcriber, WakeWord
    from .textnorm import strip_wake, tokenize

    mic = Mic(cfg.mic_device)
    fb = Feedback(mic, cfg.voice_rate, cfg.beeps)
    backend = ApiBackend(cfg.api_url)
    ctl = Controller(cfg, backend, say=fb.say, beep=fb.beep, last_spoken=lambda: fb.last_spoken)

    print(f"Loading speech model {cfg.whisper_model} (first run downloads it) ...")
    stt = Transcriber(cfg.whisper_model, cfg.whisper_device)
    wake = WakeWord(cfg.wake_threshold) if cfg.wake_engine == "openwakeword" else None
    if force_calibrate or cfg.mic_gain <= 0:
        calibrate(cfg, mic, fb, stt, wake)
    mic.gain = cfg.mic_gain
    print(f"Mic boost x{mic.gain}, speech threshold {cfg.min_speech_rms}, wake threshold {cfg.wake_threshold}")
    seg = Segmenter(cfg.min_speech_rms, cfg.end_silence_sec)
    mic.start()
    print(f"Ready. Say 'Jarvis', then a command. Ctrl+C to quit.")
    fb.say("Jarvis ready.")

    listening_until = 0.0   # while in the future, speech counts as a command without the wake word
    combat_check_at = 0.0
    combat_active = False

    for frame in mic.frames():
        now = time.monotonic()
        if ctl.combat_mode and now >= combat_check_at:
            combat_active = ctl.in_combat()
            combat_check_at = now + 1.0
        handsfree = ctl.always_listen or (ctl.combat_mode and combat_active)

        if wake is not None and now >= listening_until:
            if wake.detect(frame):
                fb.beep("wake")
                listening_until = now + cfg.listen_window_sec
                seg.reset()
                continue
            if not handsfree:
                continue  # waiting for "Jarvis"; don't transcribe anything else

        audio = seg.feed(frame)
        if audio is None or len(audio) < 16000 * 0.3:
            continue
        started = now - len(audio) / 16000
        in_window = started < listening_until

        try:
            hints = speech_hints(backend.state())
        except GameUnavailable:
            hints = ""
        text = stt.transcribe(audio, hints)
        tokens, had_wake = strip_wake(tokenize(text))
        if not text:
            continue
        print(f"  heard: {text}")

        if not (in_window or had_wake or handsfree):
            continue  # chatter, not meant for Jarvis
        if had_wake and not tokens:
            fb.beep("wake")  # just "Jarvis" -- listen for the command
            listening_until = time.monotonic() + cfg.listen_window_sec
            continue

        keep_listening = ctl.handle(text, handsfree=not (in_window or had_wake))
        fb.wait()
        mic.drain()
        seg.reset()
        listening_until = time.monotonic() + cfg.listen_window_sec if keep_listening else 0.0


def main():
    ap = argparse.ArgumentParser(description="Voice control for Slay the Spire 2")
    ap.add_argument("--text", action="store_true", help="type commands instead of speaking")
    ap.add_argument("--mics", action="store_true", help="list audio devices and exit")
    ap.add_argument("--calibrate", action="store_true", help="redo the microphone setup")
    args = ap.parse_args()

    logging.basicConfig(filename=LOG_PATH, level=logging.INFO, format="%(asctime)s %(message)s", encoding="utf-8")
    cfg = config_mod.load()
    if args.mics:
        from .audio import list_devices
        print(list_devices())
        return
    try:
        run_text(cfg) if args.text else run_voice(cfg, args.calibrate)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
