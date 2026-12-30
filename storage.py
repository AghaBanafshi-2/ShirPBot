# -*- coding: utf-8 -*-
"""Reliable local + GitHub JSON persistence for ShirPBot."""
import base64, json, os, threading, time
from pathlib import Path
import requests

class GitHubJSONStore:
    def __init__(self, path="shir_padeshah.json", legacy_remote_path=None, debounce=0.5):
        self.path=Path(path); self.debounce=debounce
        self.token=os.getenv("GITHUB_TOKEN",""); self.repo=os.getenv("GITHUB_REPOSITORY","")
        self.branch=os.getenv("GITHUB_REF_NAME","main")
        self.api_url=f"https://api.github.com/repos/{self.repo}/contents/{self.path.as_posix()}"
        self.session=requests.Session()
        self.session.headers.update({"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"})
        if self.token: self.session.headers["Authorization"]="Bearer "+self.token
        self._lock=threading.RLock(); self._changed=threading.Event(); self._stop=threading.Event()
        self._dirty=False; self._committing=False; self._sha=None; self._last_error=None; self._worker=None

    def _atomic_write(self, raw):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix(self.path.suffix+".tmp")
        with tmp.open("wb") as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,self.path)

    def load_remote(self, default=None):
        """Always read the latest committed DB from GitHub before polling starts."""
        fallback=default if default is not None else {"users":{},"groups":{},"last_offset":None}
        if not (self.token and self.repo):
            if self.path.exists():
                with self.path.open("r",encoding="utf-8") as f: return json.load(f)
            return fallback
        response=self.session.get(self.api_url,params={"ref":self.branch},timeout=25)
        if response.status_code==404:
            data=fallback; self._sha=None
            self._atomic_write(json.dumps(data,ensure_ascii=False,separators=(",",":")).encode())
            return data
        response.raise_for_status()
        item=response.json()
        raw=base64.b64decode(item.get("content","").replace("\n",""))
        data=json.loads(raw.decode("utf-8"))
        if not isinstance(data,dict): raise ValueError("Remote database must be a JSON object")
        data.setdefault("users",{}); data.setdefault("groups",{}); data.setdefault("last_offset",None)
        self._sha=item.get("sha")
        self._atomic_write(json.dumps(data,ensure_ascii=False,separators=(",",":")).encode())
        return data

    def schedule_commit(self):
        if not (self.token and self.repo): return
        if not self._worker or not self._worker.is_alive(): self.start()
        with self._lock:
            self._dirty=True; self._changed.set()

    def save(self,data):
        raw=json.dumps(data,ensure_ascii=False,separators=(",",":")).encode()
        with self._lock:
            self._atomic_write(raw); self._dirty=True; self._changed.set()
        if self.token and self.repo and (not self._worker or not self._worker.is_alive()): self.start()

    def start(self):
        if not self.token or not self.repo: raise RuntimeError("GITHUB_TOKEN and GITHUB_REPOSITORY are required")
        if self._worker and self._worker.is_alive(): return
        self._worker=threading.Thread(target=self._commit_loop,name="github-db-committer",daemon=True)
        self._worker.start()

    def _read_remote_sha(self):
        r=self.session.get(self.api_url,params={"ref":self.branch},timeout=25)
        if r.status_code==404: return None
        r.raise_for_status(); return r.json().get("sha")

    def _commit_snapshot(self,raw):
        for attempt in range(6):
            if self._sha is None: self._sha=self._read_remote_sha()
            payload={"message":"chore: persist ShirPBot database","content":base64.b64encode(raw).decode("ascii"),"branch":self.branch}
            if self._sha: payload["sha"]=self._sha
            r=self.session.put(self.api_url,json=payload,timeout=35)
            if r.status_code in (409,422):
                self._sha=self._read_remote_sha(); time.sleep(0.5*(attempt+1)); continue
            r.raise_for_status(); self._sha=r.json()["content"]["sha"]; return
        raise RuntimeError("GitHub database commit failed after repeated conflicts")

    def _commit_loop(self):
        while not self._stop.is_set():
            self._changed.wait(timeout=1)
            if self._stop.is_set(): break
            if not self._changed.is_set(): continue
            time.sleep(self.debounce); self._changed.clear()
            with self._lock:
                if not self._dirty: continue
                raw=self.path.read_bytes(); self._dirty=False; self._committing=True
            try:
                self._commit_snapshot(raw); self._last_error=None
            except Exception as exc:
                self._last_error=str(exc)
                with self._lock: self._dirty=True
                time.sleep(1); self._changed.set()
            finally:
                with self._lock: self._committing=False

    def flush(self,timeout=60):
        deadline=time.time()+timeout
        while time.time()<deadline:
            with self._lock: pending=self._dirty or self._committing
            if not pending and not self._changed.is_set(): return self._last_error is None
            if self._dirty: self._changed.set()
            time.sleep(0.2)
        return False

    def close(self):
        ok=self.flush(60); self._stop.set(); self._changed.set()
        if self._worker: self._worker.join(timeout=5)
        self.session.close(); return ok
