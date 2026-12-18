#!/usr/bin/env python3
"""Cargas de fundo para provar que os processos seguem funcionando em Away. Uso: workload.py LOG SEGUNDOS
Grava 1 linha JSON por segundo: tick, disco (MB/s), tcp local (mensagens/s), cpu leve (iteracoes)."""
import json, os, socket, sys, tempfile, threading, time
log, secs = sys.argv[1], float(sys.argv[2]); stats = {"disk": 0.0, "tcp": 0, "cpu": 0}; stop = threading.Event()
def disk():
    d = tempfile.mkdtemp(); blob = os.urandom(4 << 20)
    while not stop.is_set():
        p = f"{d}/f"; open(p, "wb").write(blob); open(p, "rb").read(); stats["disk"] += 8.0
def tcp():
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
    def echo():
        c, _ = srv.accept()
        while not stop.is_set():
            d = c.recv(1024)
            if not d: break
            c.sendall(d)
    threading.Thread(target=echo, daemon=True).start()
    c = socket.create_connection(("127.0.0.1", port)); c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    while not stop.is_set(): c.sendall(b"x" * 512); c.recv(1024); stats["tcp"] += 1
def cpu():
    while not stop.is_set():                       # ~25% de um nucleo
        t = time.perf_counter()
        while time.perf_counter() - t < 0.025: stats["cpu"] += 1
        time.sleep(0.075)
for f in (disk, tcp, cpu): threading.Thread(target=f, daemon=True).start()
out = open(log, "w", buffering=1); t0 = time.time(); last = dict(stats); n = 0
while time.time() - t0 < secs:
    n += 1; time.sleep(max(0, t0 + n - time.time()))
    cur = dict(stats); out.write(json.dumps({"t": round(time.time(), 3), "n": n, "disk": cur["disk"] - last["disk"], "tcp": cur["tcp"] - last["tcp"], "cpu": cur["cpu"] - last["cpu"]}) + "\n"); last = cur
stop.set()
