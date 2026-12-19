"""Sinais do sistema: CPU, GPU, rede, disco e deteccao de jogo / computacao na GPU. Tudo leitura, sem root."""
import os, re, time

def _read(p, default=""):
    try:
        with open(p) as f: return f.read()
    except OSError: return default

class Sampler:
    def __init__(self, proc="/proc", drm="/sys/class/drm"):
        self.proc, self.drm = proc, drm
        self.t = time.monotonic(); self.cpu = self._cpu(); self.net = self._net(); self.disk = self._disk()

    def _cpu(self):
        out = {}
        for ln in _read(f"{self.proc}/stat").splitlines():
            if re.match(r"cpu\d", ln):
                try: v = list(map(int, ln.split()[1:9])); out[ln.split()[0]] = (sum(v), v[3] + v[4])
                except (ValueError, IndexError): continue
        return out
    def _net(self):
        tot = 0
        for ln in _read(f"{self.proc}/net/dev").splitlines()[2:]:
            n, sep, rest = ln.partition(":"); n = n.strip()
            if not sep or n == "lo" or re.match(r"(veth|docker|virbr|br-|br\d|bond|tun|tap)", n): continue    # bridge/bond contam em dobro
            try: f = rest.split(); tot += int(f[0]) + int(f[8])
            except (ValueError, IndexError): continue
        return tot
    def _disk(self):
        tot = 0
        for ln in _read(f"{self.proc}/diskstats").splitlines():
            f = ln.split()
            if len(f) > 9 and re.fullmatch(r"(sd[a-z]+|nvme\d+n\d+|vd[a-z]+)", f[2]): tot += int(f[5]) + int(f[9])
        return tot * 512
    def gpu_busy(self):
        m = 0
        for d in os.listdir(self.drm) if os.path.isdir(self.drm) else []:
            if re.fullmatch(r"card\d+", d):
                v = _read(f"{self.drm}/{d}/device/gpu_busy_percent").strip()
                if v.isdigit(): m = max(m, int(v))
        return m
    def sample(self):
        now = time.monotonic(); dt = max(now - self.t, 0.001)
        cpu, net, disk = self._cpu(), self._net(), self._disk()
        busy = []
        for k, (t1, i1) in cpu.items():
            t0, i0 = self.cpu.get(k, (t1, i1)); dtt = t1 - t0
            if dtt > 0: busy.append((dtt - (i1 - i0)) * 100 / dtt)      # CPU nova (hotplug) ou parada nao entra como 0%
        s = {"cpu_avg": int(sum(busy) / len(busy)) if busy else 0, "cpu_max": int(max(busy)) if busy else 0,
             "gpu": self.gpu_busy(), "net_kib": max(net - self.net, 0) / 1024 / dt, "disk_mib": max(disk - self.disk, 0) / 1048576 / dt}
        self.t, self.cpu, self.net, self.disk = now, cpu, net, disk
        return s

# Decisao POR PROCESSO (nao por unidade): o jogo pode vir do Steam, Sunshine, terminal, Lutris, Heroic, Bottles, Flatpak...
# e a unidade dele tambem tem o launcher (que nao pode congelar). Cada processo que usa a GPU conta sozinho, como "pid:N",
# menos o desktop e apps conhecidos (pelo nome do processo ou do executavel). O gamescope fica de fora: o limite dele e por fps.
DESK = re.compile(r"plasmashell|kwin|xwayland|xdg-desktop|kded|krunner|ksmserver|kscreen|polkit|sddm|spectacle|systemsettings|"
                  r"gamescope|steamwebhelper|^steam$|sunshine|pipewire|wireplumber|kdeconnect|baloo|claude|electron", re.I)
# unidades de launcher: os filhos podem ser jogos, entao a exclusao pela unidade nao vale para elas (so pelo processo)
HOST = re.compile(r"sunshine|steam|konsole|terminal|alacritty|kitty|foot|wezterm|ghostty|lutris|heroic|bottles|itch|minigalaxy|prism|retroarch", re.I)
GFX_ENG = re.compile(r"drm-engine-(gfx|render|rcs\d*|3d|graphics|gr):\s*(\d+) ns")     # amdgpu: gfx; i915: render; xe: rcs
CMP_ENG = re.compile(r"drm-engine-(compute|ccs\d*):\s*(\d+) ns")

class GpuClients:
    """Uso da GPU por processo (fdinfo drm-engine-*, qualquer driver que exponha), chave 'pid:N' ou 'away-game-N.scope'."""
    def __init__(self, deny, proc="/proc", uid=None):
        self.deny = re.compile("|".join(list(deny) or ["$^"]), re.I)
        self.proc, self.uid = proc, os.getuid() if uid is None else uid
        self.prev, self.t = {}, time.monotonic()
    def scan(self):
        cur = {}
        for pid in filter(str.isdigit, os.listdir(self.proc)):
            try:
                if os.stat(f"{self.proc}/{pid}").st_uid != self.uid: continue
                fds = os.listdir(f"{self.proc}/{pid}/fdinfo")
                cg = _read(f"{self.proc}/{pid}/cgroup").strip(); unit = cg.split("/")[-1]
                if "user@" not in cg and "/user.slice/" not in cg: continue     # fora do gerenciador do usuario: nao da para separar
                if not unit.startswith("away-game-") and not HOST.search(unit) and self.deny.search(unit): continue      # app conhecido inteiro (navegador...)
                key = unit if unit.startswith("away-game-") else f"pid:{pid}"
                seen = set(); named = False
                for fd in fds:
                    t = _read(f"{self.proc}/{pid}/fdinfo/{fd}")
                    if "drm-client-id" not in t: continue
                    if not named:       # nome so e lido em quem usa a GPU (barato para o resto)
                        named = True; comm = _read(f"{self.proc}/{pid}/comm").strip()
                        try: exe = os.path.basename(os.readlink(f"{self.proc}/{pid}/exe"))
                        except OSError: exe = ""
                        if DESK.search(comm) or DESK.search(exe) or self.deny.search(comm) or self.deny.search(exe): break
                    cid = re.search(r"drm-client-id:\s*(\d+)", t)
                    if cid and cid.group(1) not in seen:
                        seen.add(cid.group(1))
                        cur[f"{key}|{pid}|{cid.group(1)}"] = (sum(int(v) for _, v in GFX_ENG.findall(t)), sum(int(v) for _, v in CMP_ENG.findall(t)))
            except (OSError, IndexError, ValueError): continue
        now = time.monotonic(); dt = now - self.t
        if dt > 10: self.prev = {}   # estado velho subestima o uso
        dt = max(dt, 0.001); gfx, comp = {}, {}
        for k, (g, c) in cur.items():
            if k in self.prev:
                u = k.split("|")[0]
                gfx[u] = gfx.get(u, 0) + max(g - self.prev[k][0], 0) / (dt * 1e9) * 100
                comp[u] = comp.get(u, 0) + max(c - self.prev[k][1], 0) / (dt * 1e9) * 100
        self.prev, self.t = cur, now
        return gfx, comp
