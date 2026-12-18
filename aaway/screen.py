"""Controle do monitor: apagar/acender. Metodos: dpms (padrao) ou disable-output (so com monitor virtual)."""
import json, os, subprocess

def run(*a, timeout=15):
    try: return subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e: return subprocess.CompletedProcess(a, 1, "", str(e))

class Screen:
    def __init__(self, drm="/sys/class/drm", runner=run, log=print, state_file=None):
        self.drm, self.run, self.log, self.state_file = drm, runner, log, state_file
        self.saved = None   # estado do monitor fisico antes de desabilitar (tambem em disco: sobrevive a queda do daemon)
        try:
            if state_file:
                s = json.load(open(state_file))
                if isinstance(s, list) and s and all(isinstance(o, dict) and {"name", "x", "y"} <= o.keys() for o in s): self.saved = s
        except (OSError, ValueError): pass        # estado ilegivel: ignora (dpms on no leave cobre o caso comum)

    def connectors(self):
        out = []
        for d in sorted(os.listdir(self.drm)) if os.path.isdir(self.drm) else []:
            if "-" not in d or d.endswith("Writeback-1") or "Writeback" in d: continue
            def r(n):
                try: return open(f"{self.drm}/{d}/{n}").read().strip()
                except OSError: return ""
            if r("status") == "connected":
                out.append({"name": d.split("-", 1)[1], "dpms": r("dpms"), "enabled": r("enabled")})
        return out
    def all_off(self):
        c = self.connectors()
        return bool(c) and all(x["dpms"] == "Off" or x["enabled"] == "disabled" for x in c)
    def any_on(self, ignore=None):
        """Algum monitor aceso? `ignore` = conector virtual (fica aceso de proposito no modo disable-output)."""
        return any(x["dpms"] == "On" and x["enabled"] != "disabled" and x["name"] != ignore for x in self.connectors())

    def _kscreen(self):
        r = self.run("kscreen-doctor", "-j")
        try: return json.loads(r.stdout)["outputs"]
        except (ValueError, KeyError): return []

    def virtual_ready(self, name):
        """True se o conector virtual existe (forcado no kernel) e o KDE o conhece."""
        return any(o.get("name") == name for o in self._kscreen())

    def hide_virtual(self, name):
        """Fora do Away o monitor virtual nao pode ficar ligado: o KDE o trata como segunda tela (janelas e mouse somem la) e o Sunshine
        capturaria ele em vez da tela de verdade. So desabilita se ha um monitor fisico ligado (nunca fica sem saida)."""
        outs = self._kscreen()
        if any(o.get("name") == name and o.get("enabled") for o in outs) and any(o.get("enabled") and o.get("name") != name for o in outs):
            self.log(f"monitor virtual {name} desligado fora do Away"); self.run("kscreen-doctor", f"output.{name}.disable")

    def off(self, method, virtual=None, mode="1920x1080@60"):
        if method == "disable-output" and virtual and self.virtual_ready(virtual):
            outs = self._kscreen()
            phys = [o for o in outs if o.get("enabled") and o.get("name") != virtual]
            if not phys: return self._dpms("off")
            self.saved = [{"name": o["name"], "mode": o.get("currentModeId"), "x": o["pos"]["x"], "y": o["pos"]["y"],
                           "scale": o.get("scale", 1), "priority": o.get("priority")} for o in phys]
            if self.state_file: json.dump(self.saved, open(self.state_file, "w"))
            w = max((o["pos"]["x"] + o["size"]["width"] for o in phys if "size" in o), default=1920)
            # 1) acende o virtual (nunca ficar sem saida), 2) so entao desabilita os fisicos
            r = self.run("kscreen-doctor", f"output.{virtual}.enable", f"output.{virtual}.mode.{mode}", f"output.{virtual}.position.{w},0")
            if r.returncode != 0 or not self.virtual_ready(virtual):
                self.log("virtual nao subiu; usando dpms"); self._forget(); return self._dpms("off")
            self.run("kscreen-doctor", *[f"output.{o['name']}.disable" for o in self.saved]); return True
        return self._dpms("off")

    def on(self, method, virtual=None):
        if self.saved:
            args = []
            for o in self.saved:
                args += [f"output.{o['name']}.enable"]
                if o["mode"]: args += [f"output.{o['name']}.mode.{o['mode']}"]
                args += [f"output.{o['name']}.position.{o['x']},{o['y']}", f"output.{o['name']}.scale.{o['scale']}"]
                if o["priority"] == 1: args += [f"output.{o['name']}.primary"]
            if self.run("kscreen-doctor", *args).returncode != 0:
                known = {o.get("name") for o in self._kscreen()}
                alive = [o for o in self.saved if o["name"] in known]
                if known and len(alive) < len(self.saved):      # conector sumiu (monitor desplugado/outra porta): so os que existem
                    self.saved = alive; self.log("conector salvo sumiu; acendendo so os existentes")
                    if alive and self.on(method, virtual): return True
                    if virtual: self.run("kscreen-doctor", f"output.{virtual}.disable")
                    self._forget(); return self._dpms("on")
                self.log("FALHOU acender monitor fisico; mantendo estado para nova tentativa"); self._dpms("on"); return False
            if virtual: self.run("kscreen-doctor", f"output.{virtual}.disable")
            self._forget()
        return self._dpms("on")
    def _forget(self):
        self.saved = None
        if self.state_file:
            try: os.remove(self.state_file)
            except OSError: pass
    def _dpms(self, v):
        return self.run("kscreen-doctor", "--dpms", v).returncode == 0
