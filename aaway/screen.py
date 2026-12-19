"""Controle do monitor: apagar/acender por DPMS (kscreen-doctor) e leitura do estado pelo sysfs DRM."""
import os, subprocess

def session_env(show=None):
    """Garante WAYLAND_DISPLAY valido. O daemon pode subir no boot antes do Plasma exportar a variavel (ou o KWin reinicia
    e troca wayland-0 por wayland-1); sem ela o kscreen-doctor cai no X11 e morre, e a tela nao apaga."""
    rt = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    ok = lambda w: bool(w) and os.path.exists(os.path.join(rt, w))
    if ok(os.environ.get("WAYLAND_DISPLAY")): return
    try: out = show() if show else subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired): out = ""
    env = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    w = env.get("WAYLAND_DISPLAY")
    if not ok(w):        # sem gerenciador: o socket mais novo
        socks = sorted((f for f in os.listdir(rt) if f.startswith("wayland-") and not f.endswith(".lock")), key=lambda f: os.path.getmtime(os.path.join(rt, f)), reverse=True) if os.path.isdir(rt) else []
        w = socks[0] if socks else None
    if ok(w): os.environ["WAYLAND_DISPLAY"] = w
    if env.get("DISPLAY") and not os.environ.get("DISPLAY"): os.environ["DISPLAY"] = env["DISPLAY"]

def run(*a, timeout=15):
    if a and a[0] == "kscreen-doctor": session_env()
    try: return subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e: return subprocess.CompletedProcess(a, 1, "", str(e))

class Screen:
    def __init__(self, drm="/sys/class/drm", runner=run, log=print):
        self.drm, self.run, self.log = drm, runner, log

    def connectors(self):
        out = []
        for d in sorted(os.listdir(self.drm)) if os.path.isdir(self.drm) else []:
            if "-" not in d or "Writeback" in d: continue
            def r(n):
                try: return open(f"{self.drm}/{d}/{n}").read().strip()
                except OSError: return ""
            if r("status") == "connected":
                out.append({"name": d.split("-", 1)[1], "dpms": r("dpms"), "enabled": r("enabled")})
        return out
    def all_off(self):
        c = self.connectors()
        return bool(c) and all(x["dpms"] == "Off" or x["enabled"] == "disabled" for x in c)
    def any_on(self):
        return any(x["dpms"] == "On" and x["enabled"] != "disabled" for x in self.connectors())
    def off(self): return self._dpms("off")
    def on(self): return self._dpms("on")
    def _dpms(self, v):
        return self.run("kscreen-doctor", "--dpms", v).returncode == 0
