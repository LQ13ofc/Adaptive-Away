"""Aplicacao de perfis: perfil de energia (usuario), quota de CPU de jogo (usuario) e ajustes de root via sudo (away-tune)."""
import os, subprocess, time
from aaway.limiter import Limiter

CGROOT = os.environ.get("AWAY_CGROOT", "/sys/fs/cgroup")

TUNE = os.environ.get("AWAY_TUNE", "/usr/local/lib/adaptive-away/away-tune")   # testes apontam para um falso: nunca tocam no sistema real

def sh(*a, timeout=15):
    try: return subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e: return subprocess.CompletedProcess(a, 1, "", str(e))

class Actions:
    def __init__(self, log=print, runner=sh, tune=TUNE, freeze_state=None):
        self.log, self.run, self.tune = log, runner, tune
        self.limiter, self._cg, self._adopted = Limiter(log, freeze_state), {}, set()
        self._root_ok, self._root_t, self._ppd_chk = False, 0.0, 0.0
        self.applied = {}        # ultimo valor aplicado por chave (evita repetir/spam)
        self.throttled = set()
        self.gs_limited = set()  # displays do gamescope com fps limitado por nos
        self._gs = {}            # unidade -> display do gamescope ('' = fora dele); cache enquanto a unidade estiver na lista

    @property
    def have_root(self):
        """Regra sudo instalada? Reavalia a cada 60 s enquanto falsa: instalar o away-root nao exige reiniciar o daemon."""
        if not self._root_ok and time.time() - self._root_t > 60:
            self._root_t = time.time(); self._root_ok = self.run("sudo", "-n", "-l", self.tune, "apply").returncode == 0
        return self._root_ok

    def ppd_get(self): return self.run("powerprofilesctl", "get").stdout.strip()
    def ppd_set(self, v):
        # outro programa pode ter trocado o perfil por baixo de nos: reconfere a cada 30 s em vez de confiar no cache
        if self.applied.get("ppd") == v and time.time() - self._ppd_chk < 30: return True
        self._ppd_chk = time.time()
        if self.applied.get("ppd") == v and self.ppd_get() == v: return True
        ok = self.run("powerprofilesctl", "set", v).returncode == 0
        if ok: self.applied["ppd"] = v
        else: self.log(f"FALHOU powerprofilesctl set {v}")
        return ok

    def root(self, *args):
        if not self.have_root: return False     # sem regra sudo: so a parte de usuario; nada e marcado como aplicado
        r = self.run("sudo", "-n", self.tune, *args)
        if r.returncode != 0: self.log(f"FALHOU away-tune {' '.join(args)} {r.stderr.strip()[:80]}")
        return r.returncode == 0

    def _root_once(self, key, *args):
        if self.applied.get(key) == args: return
        if self.root(*args): self.applied[key] = args

    def apply_profile(self, pid, p, units=()):
        """Aplica um perfil. units = unidades de jogo a limitar (so se o perfil tiver cpu_quota)."""
        self.ppd_set(p["ppd"])
        if p.get("turbo") is not None: self._root_once("turbo", "set-turbo", "1" if p["turbo"] else "0")
        if p.get("max_perf") is not None: self._root_once("maxperf", "set-maxperf", str(int(p["max_perf"])))
        if p.get("gpu") in ("low", "auto"): self._root_once("gpu", "gpu-low" if p["gpu"] == "low" else "gpu-auto")
        units = [x for x in (self.adopt(u) for u in units) if x]
        if p.get("cpu_quota"):
            for u in list(self.throttled - set(units)): self.unthrottle(u)      # jogo que saiu deixa de ser limitado
            for u in units: self.throttle(u, p["cpu_quota"])
        else: self.unthrottle()
        duty = p.get("duty")
        if duty and 0 < duty < 1 and units:
            # jogo dentro do gamescope: limita o fps nele (sem travadas, menos joules por quadro); resto: congelamento ciclico
            self._gs = {u: self._gs[u] if u in self._gs else self.gamescope_display(u) for u in units}
            gs = self._gs; want = {d for d in gs.values() if d}
            for d in self.gs_limited - want: self.gs_fps(d, 0)
            for d in want - self.gs_limited: self.gs_fps(d, max(5, round(60 * duty / 1.4)))     # duty 0.35 -> 15 fps
            # gamescopectl falhou (versao antiga, socket errado): esse jogo cai no congelamento, nunca fica sem limite
            self.limiter.set([x for x in (self.cgfreeze(u) for u in units if not gs[u] or gs[u] not in self.gs_limited) if x], duty)
        else: self.limiter.clear(); self.gs_clear(); self._gs = {}

    def adopt(self, unit):
        """'pid:N' (jogo dentro do cgroup do Sunshine) vira uma unidade so dele (away-game-N.scope): o limite pega o jogo, nao o Sunshine.
        O systemd move o processo (com as threads); a unidade some sozinha quando o jogo fecha. Outras unidades passam direto."""
        if not unit.startswith("pid:"): return unit
        pid = unit[4:]; scope = f"away-game-{pid}.scope"
        if pid not in self._adopted:
            r = self.run("busctl", "--user", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
                         "StartTransientUnit", "ssa(sv)a(sa(sv))", scope, "fail", "2", "PIDs", "au", "1", pid, "Description", "s", "Adaptive Away: jogo", "0")
            if r.returncode != 0: return None        # processo sumiu ou systemd recusou: tenta de novo no proximo tick
            self._adopted.add(pid); self.log(f"jogo (pid {pid}) separado do cgroup do Sunshine em {scope}")
        return scope

    def gamescope_display(self, unit):
        """Nome do socket do gamescope (GAMESCOPE_WAYLAND_DISPLAY) se algum processo da unidade roda dentro dele; '' se nao."""
        f = self.cgfreeze(unit)
        if not f: return ""
        try: pids = open(os.path.join(os.path.dirname(f), "cgroup.procs")).read().split()
        except OSError: return ""
        for pid in pids:
            try:
                for kv in open(f"/proc/{pid}/environ", "rb").read().split(b"\0"):
                    if kv.startswith(b"GAMESCOPE_WAYLAND_DISPLAY="): return kv.split(b"=", 1)[1].decode(errors="ignore")
            except OSError: pass
        return ""
    # shortcut: ao sair manda 0 (livre); um limite proprio do usuario no gamescope se perde, gamescopectl nao informa o valor atual
    def gs_fps(self, display, fps):
        r = self.run("env", f"GAMESCOPE_WAYLAND_DISPLAY={display}", "gamescopectl", "debug_set_fps_limit", str(fps))
        if r.returncode == 0:
            (self.gs_limited.add if fps else self.gs_limited.discard)(display); self.log(f"gamescope {display}: fps {'limitado a ' + str(fps) if fps else 'livre'}")
        elif fps == 0: self.gs_limited.discard(display)      # gamescope ja fechou: nada a restaurar
    def gs_clear(self):
        for d in list(self.gs_limited): self.gs_fps(d, 0)

    def cgfreeze(self, unit):
        """Caminho do cgroup.freeze da unidade (cache); None se a unidade nao existe."""
        if unit not in self._cg:
            r = self.run("systemctl", "--user", "show", "-p", "ControlGroup", "--value", unit)
            cg = r.stdout.strip() if r.returncode == 0 else ""
            if not cg.startswith("/"): return None          # falha momentanea nao pode desligar o limitador desta unidade para sempre
            self._cg[unit] = f"{CGROOT}{cg}/cgroup.freeze"
        return self._cg[unit]

    def throttle(self, unit, quota):
        if unit in self.throttled: return
        if self.run("systemctl", "--user", "set-property", "--runtime", unit, f"CPUQuota={quota}", "CPUWeight=20").returncode == 0:
            self.throttled.add(unit); self.log(f"jogo ({unit}): CPU limitada a {quota} (100% = 1 nucleo)")
    def unthrottle(self, only=None):
        for u in ([only] if only else list(self.throttled)):
            if self.run("systemctl", "--user", "set-property", "--runtime", u, "CPUQuota=", "CPUWeight=").returncode == 0:
                self.throttled.discard(u)          # falhou: continua na lista para nova tentativa

    def restore(self, ppd):
        """Desfaz tudo: quota, ajustes de root e perfil de energia."""
        self.limiter.clear(); self.gs_clear(); self.unthrottle(); self.root("rollback")
        for k in ("turbo", "maxperf", "gpu"): self.applied.pop(k, None)
        self.applied.pop("ppd", None); self.ppd_set(ppd)
