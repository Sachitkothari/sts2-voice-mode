"""Talks to the in-game bridge mod over localhost HTTP."""
from __future__ import annotations

import requests


class GameUnavailable(Exception):
    pass


class ApiBackend:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.http = requests.Session()
        self.last_state: dict | None = None  # game state returned by the last successful action

    def state(self) -> dict:
        try:
            r = self.http.get(f"{self.base}/state", timeout=3)
            return r.json()
        except (requests.RequestException, ValueError) as e:
            raise GameUnavailable(str(e)) from e

    def act(self, action: dict) -> tuple[bool, str]:
        """Returns (ok, message)."""
        try:
            r = self.http.post(f"{self.base}/action", json=action, timeout=15)
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            raise GameUnavailable(str(e)) from e
        if "error" in data:
            self.last_state = None
            return False, str(data["error"])
        self.last_state = data.get("state")
        return True, str(data.get("message", "ok"))
