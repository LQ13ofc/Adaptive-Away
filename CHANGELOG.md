# Changelog

## 1.2.0 (não lançado)
- RGB e refrigeração nunca travam o Away: antes, com o OpenRGB ainda rodando, o pedido seguinte esperava até 5 s e atrasava a volta por input. Agora vai para uma fila e roda quando o anterior termina (só o último pedido vale).
- Refrigeração silenciosa no Repouso (`cool_cmd`): o daemon chama o comando com `quiet` e, com carga ou ao sair, sem argumento. Medido num AIO H115i: bomba 2790 -> 1020 rpm e ventoinhas 725 -> 365 rpm, líquido só 1 °C mais quente; sob carga cheia no Away volta à performance e a CPU fica em 89 °C.
- RGB apagado no Away pelo OpenRGB (`rgb_profile`: perfil carregado ao sair).
- Botão Suspender: o Away entra na hora, e não 10 s depois. O logind avisa o "sono" e o KWin desliga e religa o vídeo; antes a área de trabalho reaparecia por segundos até o Away apagar.

- Tela que apagava e acendia em loop depois de sair do Moonlight: o app aberto no celular consulta o PC a cada 2 s, e cada consulta acordava o Away. Agora só o app sendo aberto (consultas voltando depois de 10 s sem nenhuma) acende; saiu do stream, a tela apaga em 5 s mesmo com o app aberto.
- O Sunshine (Flatpak, `...Sunshine.service`) não é mais tratado como jogo nem limitado a 1 núcleo no Away (`game_deny` sem diferenciar maiúsculas).

- Jogo aberto pelo Sunshine ficava sem limite no Away (ou limitava o Sunshine inteiro): agora vai para uma unidade própria e é limitado sozinho. Jogo congelado numa amostra não tira mais o limite por um tick. Medido: 175 W normal → 40 W no Away com o jogo aberto.

- Jogos da Steam: a Steam também abre os jogos no próprio cgroup; só o processo do jogo é limitado, nunca o cliente (`steam`, `steamwebhelper`), e os downloads seguem no Away.
- Daemon mais leve no Away com jogo: conexões do Moonlight lidas a cada 3 s, GPU a cada 5 s, tick de 2 s (2,2% → ~1% de um núcleo). Medido: limitar o jogo a 15% do tempo não economiza mais que 35% (40,0 vs 40,4 W); 5% gasta mais.

- GPU presa em 800 MHz depois de sair do Away (visto com o Zelda: 24 fps, GPU 99% ocupada a 27 W): nos 60 s seguintes à saída, GPU ocupada e abaixo de 1 GHz por 3 checagens refaz low → original, que destrava. Medido: o `low` no Away economiza ~4 W com jogo (43 vs 47 W), por isso fica.

- Volta exata: valor de antes de cada ajuste guardado em arquivo e devolvido exatamente (cota/peso de CPU anteriores, jogo de volta ao cgroup de origem, GPU com empurrão low → valor salvo), relido e comparado depois; falha é refeita e registrada, e o arquivo sobrevive a queda do daemon.

- Compatível com qualquer jogo/launcher: detecção por processo (não por unidade), `fdinfo` de qualquer driver (AMD, Intel), gamescope e desktop excluídos; jogo leve que oscila perto de 0% de GPU segue sendo varrido; a volta devolve todos os processos do jogo e recria o scope de origem se ele sumiu.

- Bloqueios de tempo: mínimo de 5 s em Away e fora dele (pedidos guardados, não perdidos), freio de loop (4 entradas automáticas em 60 s), emergência ignora tudo.

- Sem teto de CPU fora do jogo: Repouso, Transferência e Tarefas leves não travam mais a frequência nem desligam o turbo (o processador sobe sob demanda e desce sozinho); a folga de timers só vale no Repouso e sai na hora quando há download/atividade. Downloads não ficam mais lentos no Away.

- Sunshine: Moonlight e stream acendem a tela na hora, sem esperar o `min_away` (a captura KMS travava com "Hang detected" na reconexão); `sunshine_end` 5 → 30 s (o resume do Moonlight não roda o prep-cmd); não volta ao Away com o Sunshine reiniciado há menos de 60 s (teste de encoder com a tela apagada fazia cair no VAAPI ou falhar); conexões lidas a cada tick no Away; contador de clientes zera no fim do app; regra sudo inclui `slack-off`.

## 1.1.0 (2026-12-19)
**Removido**
- Monitor virtual e o modo `disable-output`: a tela agora é só por DPMS. A chave `screen_off_method` é ignorada. Quem usou `stage-virtual on` na 1.0.0: `sudo ./away-root stage-virtual off` e reinicie (o `uninstall` também limpa).
- Sobras da interface gráfica (campos `icon`/`desc` dos perfis, `config.save`).

**Corrigido**
- Tela que não apagava depois de reiniciar: o daemon subia sem `WAYLAND_DISPLAY` e o `kscreen-doctor` morria; agora recupera do `systemd --user` ou do socket. Falha ao apagar a tela passa a ir para o log.
- Processos abertos durante o Away voltam ao timer padrão ao sair (antes herdavam a folga de 50 ms para sempre).
- Jogo no gamescope com `gamescopectl` antigo ou falhando cai no congelamento em vez de ficar sem limite.
- D-Bus lento (`busctl` com timeout) não atrasa mais a saída por input físico.
- Helpers de root não seguem link simbólico no lugar do `away.sock`.
- Log do Sunshine Flatpak; cliente Moonlight por IPv6 público acorda a tela.

**Adicionado**
- Runtime PM de SSD e portas SATA no Away; tabela de configuração e dica de BIOS (Package C State Limit) no README.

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
