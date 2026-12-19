#!/usr/bin/env python3
"""away-input como processo real, com dispositivos FALSOS (FIFOs) e sysfs falso. Sem root."""
import os, signal, struct, subprocess, sys, tempfile, time
here = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
T = tempfile.mkdtemp(); DEV, SYS, RUN = f"{T}/dev", f"{T}/sys", f"{T}/run"; os.makedirs(DEV); os.makedirs(SYS)
def mkdev(n, name, ev="120013", virtual=False):
    base = f"{T}/real/{n}" if not virtual else f"{T}/devices/virtual/input/{n}"
    os.makedirs(f"{base}/capabilities"); open(f"{base}/name", "w").write(name); open(f"{base}/capabilities/ev", "w").write(ev); open(f"{base}/properties", "w").write("0")
    os.makedirs(f"{SYS}/{n}"); os.symlink(base, f"{SYS}/{n}/device"); os.mkfifo(f"{DEV}/{n}")
mkdev("event0", "Teclado fisico"); mkdev("event1", "libvirtualhid keyboard", virtual=True); mkdev("event2", "Mouse fisico", ev="17")
import socket, json as _j
URT = f"{T}/urt/1000"; os.makedirs(URT); SOCK = f"{URT}/away.sock"
rx = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); rx.bind(SOCK); rx.setblocking(False)
def status(mode): open(f"{URT}/away.status", "w").write(_j.dumps({"mode": mode}))
env = dict(os.environ, AWAY_RUNDIR=RUN, AWAY_SYSINPUT=SYS, AWAY_DEVINPUT=DEV, AWAY_USERRT=f"{T}/urt")
def got():
    try: return rx.recv(16)
    except BlockingIOError: return None
fails = []
def check(n, c):
    print(("ok    " if c else "FALHOU"), n)
    if not c: fails.append(n)
# abre o lado de escrita antes (O_RDWR nao bloqueia) e depois sobe o helper
w = {n: os.open(f"{DEV}/{n}", os.O_RDWR | os.O_NONBLOCK) for n in ("event0", "event1", "event2")}
p = subprocess.Popen([f"{here}/away-input"], env=env)
def ev(n, t, c, v): os.write(w[n], struct.pack("llHHi", 0, 0, t, c, v))
def last(): 
    try: return float(open(f"{RUN}/last-input").read())
    except (OSError, ValueError): return 0.0
def wait(cond, to=8):
    end = time.time() + to
    while time.time() < end:
        if cond(): return True
        time.sleep(0.1)
    return False
check("helper sobe e cria o arquivo de batimento", wait(lambda: os.path.exists(f"{RUN}/helper")))
time.sleep(0.5)       # primeiro scan registra os dispositivos
ev("event1", 1, 30, 1); time.sleep(0.6); check("tecla de dispositivo VIRTUAL ignorada", last() == 0.0)
ev("event2", 2, 0, 1); time.sleep(0.6); check("ruido de mouse (1 contagem) ignorado", last() == 0.0)
status("normal"); ev("event0", 1, 30, 1); check("tecla fisica atualiza last-input", wait(lambda: last() > 0))
time.sleep(0.3); check("modo normal: daemon NAO e acordado (sem custo ao digitar)", got() is None)
status("away"); time.sleep(0.4); ev("event0", 1, 31, 1); time.sleep(0.6); check("em Away: daemon recebe 'wake' na hora", got() == b"wake")
t1 = last(); time.sleep(0.4); ev("event2", 2, 0, 5); check("movimento real do mouse atualiza", wait(lambda: last() > t1))
h0 = os.stat(f"{RUN}/helper").st_mtime; check("batimento: helper e tocado periodicamente", wait(lambda: os.stat(f"{RUN}/helper").st_mtime > h0, 8))
os.close(w["event0"]); os.kill(p.pid, 0)
def ticks():
    f = open(f"/proc/{p.pid}/stat").read().rsplit(")", 1)[1].split(); return int(f[11]) + int(f[12])
t0 = ticks(); time.sleep(1.5); used = ticks() - t0
check(f"helper vivo e sem girar apos HUP ({used} ticks de CPU em 1,5 s)", p.poll() is None and used < 15)
p.send_signal(signal.SIGTERM); rc = p.wait(5)
check("SIGTERM: sai e remove o arquivo helper", rc == 0 and not os.path.exists(f"{RUN}/helper"))
# root nunca segue link no lugar do away.sock
import importlib.machinery, importlib.util
_ld = importlib.machinery.SourceFileLoader("awayinput", f"{here}/away-input"); W = importlib.util.module_from_spec(importlib.util.spec_from_loader("awayinput", _ld)); _ld.exec_module(W)
import socket as _so
_real = f"{URT}/real.sock"; _s = _so.socket(_so.AF_UNIX, _so.SOCK_DGRAM); _s.bind(_real)
_lnk = f"{URT}/lnk.sock"; os.symlink(_real, _lnk)
check("own_socket: socket de verdade aceito, link recusado", W.own_socket(_real) and not W.own_socket(_lnk))
_s.close()

print("\nFALHAS:", fails or "nenhuma"); sys.exit(1 if fails else 0)
