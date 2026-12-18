"""Limitador de fps por ciclo de trabalho: congela e descongela o cgroup do jogo (cgroup.freeze) em periodos curtos.
Com duty=0.35 o jogo roda ~35% do tempo, entao o fps cai a ~35% do nativo, mesmo quando ele esta limitado pela GPU
(onde CPUQuota nao ajuda). So e usado em Away, sem stream. Tudo e descongelado ao sair, ao parar e (pelo estado em disco) apos queda."""
import json, os, threading, time

class Limiter:
    PERIOD = 0.1
    def __init__(self, log=print, state_file=None):
        self.log, self.state_file = log, state_file
        self.paths, self.duty = [], 1.0
        self._lock, self._stop, self._t = threading.Lock(), threading.Event(), None

    def _write(self, p, v):
        try:
            with open(p, "w") as f: f.write(v)
            return True
        except OSError: return False

    def _save(self):
        if not self.state_file: return
        try:
            if self.paths: json.dump(self.paths, open(self.state_file, "w"))
            elif os.path.exists(self.state_file): os.remove(self.state_file)
        except OSError: pass

    def thaw_leftover(self):
        """Apos queda do daemon: descongela o que ficou registrado em disco."""
        try: paths = json.load(open(self.state_file)) if self.state_file else []
        except (OSError, ValueError): paths = []
        for p in paths if isinstance(paths, list) else []: self._write(str(p), "0")
        if paths:
            self.log(f"descongelando {len(paths)} jogo(s) deixado(s) congelado(s) por uma queda")
            try: os.remove(self.state_file)
            except OSError: pass

    def set(self, paths, duty):
        paths = sorted(paths)
        with self._lock:
            changed = paths != self.paths or duty != self.duty
            self.paths, self.duty = paths, duty
        if changed: self._save()
        if paths and (self._t is None or not self._t.is_alive()):
            self._stop.clear(); self._t = threading.Thread(target=self._loop, daemon=True); self._t.start()
        if not paths: self.clear()

    def clear(self):
        with self._lock: old, self.paths = self.paths, []
        self._stop.set()
        if self._t and self._t.is_alive() and self._t is not threading.current_thread(): self._t.join(1)
        for p in old: self._write(p, "0")
        self._save()

    def _loop(self):
        while not self._stop.is_set():
            with self._lock: paths, duty = list(self.paths), self.duty
            if not paths or duty >= 1: self._stop.wait(0.2); continue
            for p in paths: self._write(p, "0")
            if self._stop.wait(self.PERIOD * duty): break
            dead = [p for p in paths if not self._write(p, "1")]       # cgroup sumiu (jogo fechou): esquece
            if dead:
                with self._lock: self.paths = [p for p in self.paths if p not in dead]
            if self._stop.wait(self.PERIOD * (1 - duty)): break
        for p in self.paths: self._write(p, "0")
