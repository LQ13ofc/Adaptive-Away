# Changelog

## 1.0.0 (2026-12-18)
Primeira versão estável.

**Modo Away** (PC ligado, tela apagada, consumo baixo, tudo rodando)
- Daemon em Python com 9 perfis adaptativos (repouso, transferência, tarefas, compilação, IA/GPU, jogo limitado, stream...).
- Entra por `away enter`, pelo botão Suspender do KDE (drop-in no `systemd-suspend.service`, original intocado), pelo item "Suspender (Away)" do lançador, por tela apagada ou por inatividade (opcional). Sai só com input físico (teclado/mouse/controle), após 10 s de folga.
- Sunshine: conexão do Moonlight acende a tela na hora; fim ou pausa da sessão (`Ping Timeout`) volta ao Away em 5 s; vários clientes; scan de rede não acorda.
- Jogo sem ninguém olhando: limitado a ~15 fps (gamescope ou congelamento cíclico do cgroup), CPU e GPU em economia; nada fecha.
- Retoma players MPRIS que o KDE pausar ao suspender.

**Economia no Away** (tudo reversível ao sair)
- Perfil power-saver, sem turbo, GPU `low`; timers dos programas agrupados (folga de 50 ms); SATA DIPM e runtime PM de SSD/portas/PCI; áudio em economia; escrita de disco agrupada; ASPM opcional.
- Medido (i9-9900K + RX 6600): CPU 4,8 → 2,5 W, GPU 5 → 3 W, interrupções 2641 → 535/s, Sunshine 119 → 34 acordadas/s, CPU 99% em C10. Mais o monitor apagado (não medido).
- `away power`: watts por RAPL + sensor da GPU + estimativa, ou tomada inteligente (Tasmota/Shelly).

**Robustez**
- Recupera de queda (monitor, jogos congelados, ajustes de root), config inválida volta ao padrão, recupera `WAYLAND_DISPLAY` quando o daemon sobe antes do Plasma.
- Testes: unitários, falhas injetadas, fuzz de configuração, ajustes de root em sysfs falso, integração com Sunshine e suspensão; estresse e carga no hardware real.

**Limites conhecidos**
- Watts de tomada só estimados sem medidor; o pacote da CPU não passa de PC2 com a RX 6600 (link PCIe sem L1).
- O botão Suspender derruba o Wi-Fi ~5 s (NetworkManager); `away enter` não derruba.
