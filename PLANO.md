# Plano de ação (2026-12-18)

## Medido agora no PC real (20-30 s cada, sem medidor de tomada)
| | Normal | Away |
|---|---|---|
| Interrupções/s | 2641 | 686 |
| Trocas de contexto/s (proxy de acordadas) | 1958 | 480 |
| CPU em C10 (estado mais profundo) | 89,0% | 98,9% |
| Frequência média | 2332 MHz | 800 MHz |
| EPP / turbo | performance / ligado | power / desligado |
| GPU (hwmon) | 5,0 W, auto | 3,0 W, low, sclk 0 MHz |

Quem ainda acorda a CPU em Away: o app Claude Desktop (~190/s, só enquanto esta sessão está aberta), **Sunshine ~119/s** (uma thread `TaskPool::worker` acorda 100x/s mesmo sem cliente), ananicy-cpp 13/s, powerdevil 12/s.

## Status após executar o plano (medido no PC real)
Away antes → depois: interrupções/s 686 → 535; trocas de contexto/s 480 → 355; Sunshine 119 → 34 acordadas/s; C10 ~99%; GPU 3 W. Ao sair do Away tudo volta (áudio 0, ASPM default, timers originais).

| # | Item | Status |
|---|---|---|
| 1 | Timers agrupados (`timerslack` 50 ms, threads de usuário, renovado a cada 120 s) | **feito**, medido |
| 2 | BIOS (ErP, Package C State, ASPM nativo) | **seu**: não dá por software |
| 3 | Tomada inteligente no `away power` (`power_meter_url`, Tasmota/Shelly) | **feito**, testado com servidor falso; falta o aparelho |
| 4 | ASPM `powersave` no Away (`aspm_in_away`) | **feito**; teste de 60 s com GPU, rede e disco sem erro; ligado na sua config, padrão desligado |
| 5 | Áudio `power_save=1` no Away | **feito**, medido |
| 6 | Perfil POWER_SAVING da GPU | **descartado**: exige nível `manual`, conflita com `low`, que já zera o sclk |
| 7 | Limite de fps pelo gamescope (`gamescopectl debug_set_fps_limit`) | **feito**; testado com gamescope headless (CPU do jogo -50%) |
| 8 | Vários clientes Sunshine | **feito** (conta conexões no log) |
| 9 | Scan de rede não acorda (ignora SYN_RECV e IP fora de LAN/VPN) | **feito** |
| 10 | Wi-Fi cai ~5 s no botão Suspender | **limite**: NetworkManager não tem opção para ignorar o PrepareForSleep do logind; use `away enter` ou apagar a tela para não ter queda |
| 11 | YouTube/MPRIS ao vivo | **seu**: testar com vídeo tocando |
| 12 | Jogo real sob o limitador | **seu**: abrir um jogo e `away enter` |

## Achado 2026-12-18: o processador nunca entra em economia de pacote
turbostat (root), 20 s cada: **Pkg%pc2 a Pk%pc10 = 0,00% em normal e em Away**. Os núcleos chegam a C10, mas o pacote (cache, controlador de memória, PCIe, chipset) fica sempre acordado. Todos os links PCIe estão com ASPM L1 ligado em Away (lspci), então o bloqueio quase certamente é a BIOS (limite de C-state de pacote em C0/C1).
Na BIOS (ASUS Z390-F, Advanced > CPU Configuration > CPU Power Management Control): Intel C-States = Enabled, Enhanced C-states = Enabled, CPU C6/C7 report = Enabled, **Package C State Limit = C10** (ou C8), e ASPM nativo (PCH/DMI/PEG). Medir de novo com `sudo turbostat --quiet --Summary --show Pkg%pc2,Pkg%pc6,Pkg%pc8,Pk%pc10,PkgWatt --interval 20 --num_iterations 1`. Ganho esperado: o maior que sobra (estimativa 3-8 W na tomada; não medido). Se o pacote continuar em 0%, próximo suspeito: a placa de rede I219-V com cabo desligado (desativar a LAN onboard na BIOS se não usa cabo).

Outros que sobram: LEDs RGB da placa (Aura) e do water cooler H115i apagados no Away (openrgb, `cachyos-extra-v3`; ~1-3 W), ventoinhas/bomba do H115i em modo silencioso no Away (liquidctl, fora dos repositórios), runtime PM de SSD e portas SATA (feito agora).

### Depois da BIOS (Package C State Limit = C10, reboot)
MSR 0xE2 agora = C10. turbostat: normal PC2 80%, Away PC2 66%; **PC6/PC8/PC10 continuam 0%**. Pacote em Away ~3,0 W (antes 2,5 W em outra medição: diferença está no ruído).
Bloqueio dos estados profundos: o link PCIe da RX 6600 (`01:00.0`, `03:00.0`) está sem L1 (`l1_aspm=0`), e o kernel **recusa** ligar (`echo 1 > .../link/l1_aspm` não muda o valor; GPU e kernel sem erro no teste). Sem L1 na GPU de linhas da CPU, o pacote não passa de PC2: limite comum de desktop com placa de vídeo.
Única tentativa restante: `amdgpu.aspm=1` na linha do kernel (força ASPM no driver; reboot; risco de tela preta/travamento da GPU, desfazível tirando o parâmetro). Ganho esperado pequeno (1-2 W, estimativa).

## Prioridade 1: maior ganho, baixo risco
1. **Coalescer timers em Away (ideia do Mac: timer coalescing).** No Away, `away-tune slack on` grava `timerslack_ns` = 50 ms nas threads de processos do usuário (inclusive Sunshine), e `slack off` restaura o valor anterior (fica salvo no estado em /run). Corta as 100 acordadas/s do Sunshine para ~20/s sem pará-lo. Precisa de root (`CAP_SYS_NICE`; confirmado: sem root dá "Operação não permitida"). Validar: acordadas antes/depois, e conexão do Moonlight continua < 1 s. Risco: timers atrasam até 50 ms (só em Away; o stream sai do Away).
2. **BIOS (feito por você, não por software):** ErP Ready, Package C State Limit = C10/Auto, ASPM nativo (PCH/DMI). Medir antes/depois.
3. **Medidor de tomada** (tomada inteligente com chip CSE7766 + Tasmota/ESPHome, ou Shelly com API local). Sem isso, todo número de watts é estimativa. Integração: `away power` lê a tomada pela rede local, se configurada.

## Prioridade 2: ganho médio, validar no hardware
4. **ASPM `powersave` automático no Away** (hoje existe `away-tune aspm` manual). Testar 1 h de Away + stream + jogo sem travar a GPU; se estável, ligar por padrão com config para desligar.
5. **Áudio `snd_hda_intel power_save=1` em Away** (fora do Away fica 0, para não estalar). Ganho ~0,5 W. Risco: estalo ao voltar, raro travamento do codec.
6. **GPU `pp_power_profile_mode` POWER_SAVING em Away sem stream** (além de `low`). Medir hwmon; reverter se o Moonlight demorar para conectar.
7. **Limite de fps por gamescope** em vez de congelamento cíclico, quando o jogo for lançado via gamescope (`gamescopectl debug_set_fps_limit 15`). Menos travadas, menos joules por quadro. Manter o congelamento como plano B.

## Prioridade 3: robustez e lógica
8. **Vários clientes Sunshine:** um `Ping Timeout` de um cliente com outro ainda conectado apaga a tela. Contar conexões por IP no log em vez de só o último evento.
9. **Scan de rede nas portas 47984/47989 acende a tela por 60 s.** Só acordar se o IP já estiver pareado (`~/.config/sunshine/sunshine_state.json`) ou se vier da LAN.
10. **Wi-Fi cai ~5 s ao clicar em Suspender** (NetworkManager reage ao PrepareForSleep). Investigar inibidor de sono do logind (`systemd-inhibit --what=sleep` pelo daemon) para o botão não chegar a sinalizar suspensão.
11. **YouTube/MPRIS:** testar a retomada com vídeo real.
12. **Jogo real sob o limitador** (só testado com glxgears).

## Feito nesta rodada
- `away-tune`: `dirty_expire_centisecs=6000`, `stat_interval=10` em Away.
- Daemon: o log do Sunshine só é relido quando muda (antes lia 64 KB duas vezes por segundo).
- Sessão pausada do Sunshine volta ao Away; `away leave` cancela retorno; `away enter` durante stream espera.

## Critério para v1
Itens 1, 8, 9 feitos e testados; 11 e 12 verificados ao vivo; watts reais medidos (item 3) ou declarados como estimativa no README.
