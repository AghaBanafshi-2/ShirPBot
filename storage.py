"""Atomic local JSON storage with debounced GitHub commits.

The bot must call store.save(db) instead of the old save_db(db), and call
store.start() once during startup. GitHub credentials are read from env.
"""
import base64
import json
import os
import threading
import time
from pathlib import Path

import requests


class GitHubJSONStore:
    def __init__(self, path="shir_padeshah.json", legacy_remote_path=None, debounce=0.7):
        self.path = Path(path)
        self.debounce = debounce
        self.token = os.getenv("GITHUB_TOKEN", "")
        self.repo = os.getenv("GITHUB_REPOSITORY", "")
        self.branch = os.getenv("GITHUB_REF_NAME", "main")
        self.api_url = f"https://api.github.com/repos/{self.repo}/contents/{self.path.as_posix()}"
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        if self.token:
            self.session.headers["Authorization"] = f"Bearer {self.token}"
        self._lock = threading.RLock()
        self._changed = threading.Event()
        self._stop = threading.Event()
        self._dirty = False
        self._sha = None
        self._last_error = None
        self._worker = None

    def schedule_commit(self):
        if not self._worker or not self._worker.is_alive():
            self.start()
        with self._lock:
            self._dirty = True
            self._changed.set()

    def load(self, default=None):
        if not self.path.exists():
            return default if default is not None else {
                "users": {}, "groups": {}, "last_offset": None
            }
        with self.path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            with tmp.open("w", encoding="utf-8") as f:
                f.write(encoded)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self._dirty = True
            self._changed.set()

    def start(self):
        if not self.token or not self.repo:
            raise RuntimeError("GITHUB_TOKEN and GITHUB_REPOSITORY are required")
        if self._worker and self._worker.is_alive():
            return
        self._worker = threading.Thread(
            target=self._commit_loop, name="github-db-committer", daemon=True
        )
        self._worker.start()

    def _read_remote_sha(self):
        response = self.session.get(
            self.api_url, params={"ref": self.branch}, timeout=20
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json().get("sha")

    def _commit_snapshot(self, raw):
        for attempt in range(5):
            if self._sha is None:
                self._sha = self._read_remote_sha()
            payload = {
                "message": "chore: persist ShirPBot database",
                "content": base64.b64encode(raw).decode("ascii"),
                "branch": self.branch,
            }
            if self._sha:
                payload["sha"] = self._sha
            response = self.session.put(self.api_url, json=payload, timeout=30)
            if response.status_code in (409, 422):
                self._sha = self._read_remote_sha()
                time.sleep(0.5 * (attempt + 1))
                continue
            response.raise_for_status()
            self._sha = response.json()["content"]["sha"]
            return
        raise RuntimeError("Could not commit database after repeated conflicts")

    def _commit_loop(self):
        while not self._stop.is_set():
            self._changed.wait(timeout=1)
            if self._stop.is_set():
                break
            if not self._changed.is_set():
                continue
            time.sleep(self.debounce)
            self._changed.clear()
            with self._lock:
                if not self._dirty:
                    continue
                raw = self.path.read_bytes()
                self._dirty = False
            try:
                self._commit_snapshot(raw)
                self._last_error = None
            except Exception as exc:
                self._last_error = str(exc)
                with self._lock:
                    self._dirty = True
                time.sleep(2)
                self._changed.set()

    def flush(self, timeout=25):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                dirty = self._dirty
            if not dirty and not self._changed.is_set():
                return self._last_error is None
            self._changed.set()
            time.sleep(0.2)
        return False

    def close(self):
        self.flush(timeout=25)
        self._stop.set()
        self._changed.set()
        if self._worker:
            self._worker.join(timeout=3)
        self.session.close()
