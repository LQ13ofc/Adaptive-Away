# Adaptive Away Mode

PC sempre ligado, estilo Mac Mini. Em **Away** o monitor apaga e o sistema se adapta ao que está rodando (repouso, transferência, tarefas, compilação, IA/GPU, jogo limitado, stream). Teclado, mouse ou controle **físico** traz tudo de volta. Tudo é reversível.

Testado no CachyOS com KDE Plasma 6 (Wayland), RX 6600 como GPU principal e i9-9900K.

## Requisitos
- Linux com systemd, KDE Plasma (`kscreen-doctor`, do pacote `kscreen`), `power-profiles-daemon`, python 3, `sudo`, `procps` (`pgrep`), `util-linux` (`logger`).
- Opcional: Sunshine (integração de stream), gamescope (limite de fps de jogo no Away).

## Instalação
```bash
git clone https://github.com/LQ13ofc/Adaptive-Away.git ~/adaptive-away
cd ~/adaptive-away
```
1. **Parte de usuário** (sem root). Desfaz com `./install-user.sh remove`.
```bash
./install-user.sh
away status
```
2. **Parte de root**: detector de input físico, ajustes de SATA/PCI/turbo/GPU e regra sudo restrita (valores enumerados, sem curinga).
```bash
sudo ~/adaptive-away/away-root install
```
Depois de um `git pull` que mude `away-tune`, `away-input`, `away-boot` ou `away-root`, rode o `install` de novo: esses scripts são copiados para `/usr/local/lib/adaptive-away`.

3. **Opcional:**
```bash
sudo ~/adaptive-away/away-root stage-suspend away     # o botão Suspender do KDE passa a entrar no Away (aplica na hora); volte com: original
away sunshine on                                      # integra o Sunshine; reinicie o Sunshine depois
```

## Uso
| Comando | Efeito |
|---|---|
| `away enter` | entra em Away agora |
| `away status` | modo, perfil, sinais, jogo limitado |
| `away leave` / `away emergency` | sai e restaura tudo |
| `away off` / `away on` | para / liga o daemon (parar desfaz tudo) |
| `away doctor` | verifica requisitos e o que falta instalar |
| `away sunshine on\|off\|status` | integração com o Sunshine (faz backup do `sunshine.conf`) |

Configuração em `~/.config/adaptive-away/config.json` (recarrega sozinha). Campo inválido volta ao padrão; JSON quebrado é guardado em `config.json.bad`.

| Chave | Padrão | O que faz |
|---|---|---|
| `wake_grace` | 10 | s após entrar em que input físico é ignorado (clique em Suspender) |
| `auto_enter_minutes` | 0 | entra sozinho após N min sem input (0 = desligado) |
| `enter_delay` | 20 | s de tela apagada por fora até entrar em Away |
| `sunshine_wake` / `sunshine_idle` / `sunshine_end` | true / 60 / 5 | acende a tela para o Moonlight; volta ao Away se não transmitir / após o stream acabar |
| `timer_slack` | true | timers dos seus programas com folga de 50 ms no Away (menos acordadas) |
| `aspm_in_away` | false | PCIe ASPM `powersave` no Away (~1-3 W; teste antes: em algumas placas trava a GPU) |
| `cool_cmd` | "" | Caminho absoluto de um comando de refrigeração. No Repouso do Away recebe `quiet` (ex.: bomba e ventoinhas devagar); com carga no Away e ao sair é chamado sem argumento (refrigeração normal). Vazio = não mexe |
| `rgb_profile` | "" | Nome de um perfil do OpenRGB: no Away todo o RGB (placa, cooler) apaga; ao sair carrega esse perfil. Vazio = não mexe. Crie o perfil no OpenRGB com a iluminação que você quer e salve (ex.: `normal`) |
| `root_tweaks` | true | SATA, runtime PM, áudio, escrita de disco agrupada no Away |
| `power_meter_url` | "" | tomada inteligente para watts reais no `away power` (Tasmota `http://IP/cm?cmnd=Status%208`, Shelly `http://IP/rpc/Switch.GetStatus?id=0`) |
| `power_model` | 26 W, 85% | estimativa do resto do PC e da fonte quando não há tomada |
| `profiles` | 9 perfis | ajustes de cada perfil (o `game` tem `duty` 0,35 = ~15 fps) |

## Botão Suspender do KDE
`stage-suspend away` troca só o que o systemd executa no `systemd-suspend.service` (drop-in; o arquivo original fica intocado): em vez de suspender o hardware ele chama o `away-suspend`, que entra em Away 3 s depois. O botão continua no menu e a troca vale na hora; `stage-suspend original` desfaz. Limite conhecido: o NetworkManager derruba o Wi-Fi uns 5 s quando o botão é clicado (ele reage ao aviso de sono do logind e não há opção para ignorar). Depois volta com o mesmo IP. Entrar por `away enter` ou apagando a tela não causa isso. Para não acordar com o próprio clique, o Away ignora input físico nos primeiros 10 s (`wake_grace`).

## Gatilhos: o que liga, pausa e desliga o Away
| Evento | Efeito |
|---|---|
| `away enter`, item "Suspender (Away)" do lançador, botão Suspender do KDE | entra no Away (tela apaga, perfil de energia adaptativo). Se houver stream ativo, só entra quando ele terminar |
| Tela apagada por fora (KDE) por `enter_delay` s | entra (modo `external`) |
| Sem input físico por `auto_enter_minutes` (0 = desligado) e sem inibição | entra (modo `auto`) |
| Input físico (teclado/mouse/controle) depois de `wake_grace` s (10) | sai |
| `away leave`, `away emergency`, `away off` ou parar o serviço | sai e cancela qualquer retorno automático |
| Moonlight **aberto** no celular (primeira consulta depois de 10 s sem nenhuma; portas 47984/47989) | pausa: acende a tela, porque o Sunshine testa a captura na hora do Jogar. As consultas seguintes (a cada ~2 s com o app aberto) não reacendem, e `away enter` com o app aberto entra normalmente |
| Sessão do Sunshine ativa (log: `CLIENT CONNECTED` e portas UDP abertas) | continua pausado, nunca volta ao Away |
| Sessão pausada/encerrada (`Ping Timeout` ou `CLIENT DISCONNECTED` no log) | volta ao Away `sunshine_end` s (30) depois (e nunca com o Sunshine reiniciado há menos de 60 s), sem importar que as portas UDP continuam abertas |
| Cliente só consultou e não transmitiu | volta ao Away em `sunshine_idle` s (60), mesmo com o app aberto |
| Input físico depois da pausa | fica acordado; não volta sozinho |

## Sunshine com a tela apagada
Log lido em `~/.config/sunshine/sunshine.log` ou, no Flatpak, `~/.var/app/dev.lizardbyte.app.Sunshine/config/sunshine/sunshine.log`. Regra simples: em Away, uma conexão nova do Moonlight (portas 47984/47989 do Sunshine) **acende a tela** na hora (0,1 s medido); quando o stream termina (as portas UDP 47998-48000 do Sunshine fecham), a tela **apaga 5 s depois** (`sunshine_end`) e o PC volta ao Away. Se o cliente só consultou e não transmitiu, volta ao Away em 60 s (`sunshine_idle`). Se alguém sentou (input físico), a tela fica acesa. Por quê: o Sunshine testa a captura da tela no pedido de iniciar, **antes** de rodar o `away-stream`, e o app "Desktop" continua rodando depois que o cliente sai (o `undo` quase nunca roda); por isso o stream é detectado pela sessão real e não pela marca.

## Jogo aberto com a tela apagada (sem stream)
Qualquer jogo, de qualquer launcher (Steam, Sunshine, terminal, Lutris, Heroic, Bottles, Flatpak): a detecção é por processo (quem usa a GPU, pelo `fdinfo` de qualquer driver que o exponha: AMD, Intel), não pela unidade do systemd. O desktop, o gamescope, o cliente da Steam e os apps de `game_deny` ficam de fora. No Away o processo do jogo vai para uma unidade própria (`away-game-<pid>.scope`) e só ele é limitado; ao sair, todos os processos dele voltam ao cgroup de origem (se o scope de origem sumiu ao ficar vazio, ele é recriado com o mesmo nome). Medido com um jogo recompilado aberto: 175 W no uso normal, 40 W no Away.
Jogo dentro do gamescope: o limite vem do próprio gamescope (`gamescopectl debug_set_fps_limit`, 15 fps), sem congelamento. Limite: ao sair do Away o fps volta a livre (0); um limite seu no gamescope precisa ser refeito.
Roda devagar de propósito, só em Away e nunca durante stream. Quatro freios somados: perfil `power-saver`, turbo desligado, GPU em `low` e limite de CPU. Para um teto de fps de verdade, o perfil `game` também congela e descongela o jogo em ciclos de 100 ms (`duty` 0,35 = roda 35% do tempo, então o fps cai para cerca de 35% do que sobrar). Mede-se no `glxgears` sem vsync: 22 mil fps sem Away, 2,7 mil só com os freios, 950 com o ciclo. Ajuste `duty` do perfil `game` em `config.json` (1.0 desliga o congelamento). Tudo é descongelado ao sair, ao parar o serviço (`ExecStopPost`) e na partida seguinte após uma queda.

## Pesquisa de economia (11 agentes, conclusões)
Já aplicado: SATA DIPM, runtime PM (exceto USB/rede/GPU/áudio), `dirty_writeback`/`dirty_expire`/`stat_interval` maiores, ASPM opcional (`away-tune aspm`), preferência de energia (EPP) sem teto de frequência fora do jogo: a CPU sobe sob demanda e desce sozinha; folga de timers só no Repouso (sai quando há download ou trabalho); limite de GPU e CPU só em jogo. Descartado de propósito: Wi-Fi power save (latência de SSH/stream, ganho ~0,3 W), runtime PM em USB/teclado, `max_cstate` (deep C-states já ativos e é o que mais economiza), pausar `kwin`/`plasmashell`/Sunshine. Sem ganho comprovado no seu hardware: trocar cgroup.freeze por limite de fps do jogo (gamescope) — fica como ideia. Maior alavanca restante é a BIOS (ErP Ready, Package C State Limit, ASPM) e medir com tomada inteligente; sem medidor, todo número de watts é estimativa.

## Mais economia pela BIOS
Na ASUS Z390-F o limite de C-state de pacote vinha em C0/C1 (o processador inteiro nunca dormia). Em Advanced > CPU Configuration > CPU Power Management: **Package C State Limit = C10**, Intel C-States e Enhanced C-states ligados. Confira com `sudo turbostat --quiet --Summary --show Pkg%pc2,Pkg%pc6,Pk%pc10,PkgWatt --interval 20 --num_iterations 1`. Com a RX 6600 o pacote chega a PC2 (66-80% do tempo) e não passa disso: o link PCIe da placa não aceita L1.

## Consumo (`away power [segundos]`)
Mede a CPU e a RAM pelo RAPL (exato) e a GPU pelo sensor da placa; o resto do PC (placa, SSDs, ventoinhas) e a eficiência da fonte vêm de `power_model` no `config.json` (valores estimados, não medidos). Neste PC, parado: normal CPU 7,4 W, Away 4,0 W (RAM 1,6 W e GPU 5 W iguais). Estimativa da tomada: cerca de 47 W normal contra 43 W em Away. O ganho real fica na CPU, e o total só é preciso com um medidor de tomada.

## Como funciona
- `away-daemon` (serviço de usuário): escolhe o perfil pela carga (CPU, rede, disco, GPU por aplicativo) com histerese; aplica perfil de energia, turbo, frequência máxima, nível da GPU e limite de CPU para jogos.
- `away-input` (root): vigia só dispositivos físicos. Ignora virtuais (libvirtualhid do Sunshine), sensores e deriva de analógico. Se morrer, o daemon percebe (batimento de 5 s) e deixa de depender dele.
- `away-tune` (root, via sudo restrito): ajustes reversíveis; nunca toca em rede, entrada, USB, nvme nem amdgpu.
- `away-root`: instala/remove e troca o que o botão Suspender faz (`stage-suspend`).
- `away-stream`: hook do Sunshine; acende o monitor para a captura e apaga de novo depois, se ninguém sentou no PC.

## O que aprendi com o suspender original
- Fluxo: o PowerDevil (KDE) trata as teclas Power/Sleep e chama o logind; este avisa quem tem trava de sleep (NetworkManager, UPower, KWin) e só então `systemd-suspend` põe o PC em S3 (`/sys/power/state=mem`, `mem_sleep=deep`). Fontes de acordar: USB (`XHC`), LAN (`GLAN`), PCIe.
- Por isso suspender congela o Sunshine, o SSH e as tarefas, e o NetworkManager derruba a rede. O Away não passa por esse caminho.
- Do original reaproveitei: respeitar inibidores (a auto-entrada espera apps que pedem tela acordada, como vídeo; ignora o `claude`, configurável em `inhibit_ignore`), e acordar por periférico físico (aqui o `away-input` avisa o daemon na hora, sem esperar o próximo ciclo).
- Dica: configure no KDE o botão Power/Sleep para "Desligar a tela"; o Away entra sozinho depois de `enter_delay` segundos e sai quando a tela acende.

## Bloqueios de tempo
- `min_away` (5 s): depois de entrar, sair (`away leave`, Moonlight abrindo, stream começando) espera o mínimo. O pedido fica guardado e roda quando o tempo passa, não se perde.
- `min_normal` (5 s): depois de sair, entrar de novo espera o mínimo (pedido guardado).
- Freio de loop: mais de 4 entradas automáticas em 60 s pausam o Away automático por 60 s. Pedido do usuário (`away enter`) passa direto.
- Input físico segue a folga `wake_grace` (10 s). `away emergency` ignora todos os bloqueios.

## Volta exata ao estado de antes
Ao entrar, tudo que o Away vai mexer tem o valor de antes guardado em arquivo: parte de root em `/run/adaptive-away.*` (SATA, PCI, SSD, escrita de disco, áudio, ASPM, GPU, turbo, timer slack por thread) e parte do usuário em `$XDG_RUNTIME_DIR/away.before` (cota e peso de CPU de cada unidade e o cgroup de origem de cada jogo separado) e `away.orig` (perfil de energia). Ao sair, cada valor volta exatamente ao que era (não ao padrão), o jogo volta ao cgroup de onde veio, e tudo é relido e comparado: o que não bateu é refeito uma vez e, se ainda falhar, vai para o log (`volta incompleta` / `FALHOU rollback ... (esta X, era Y)`) e o arquivo fica guardado para a próxima tentativa. Se o daemon cair no Away, os arquivos sobrevivem e a restauração roda quando ele voltar. Verificado no PC: impressão digital de todo esse estado idêntica antes e depois de 2 ciclos com um jogo aberto.

## Desfazer
- Veio da 1.0.0 e ligou o monitor virtual (`stage-virtual on`)? Ele foi removido na 1.1: rode `sudo ~/adaptive-away/away-root stage-virtual off` e reinicie.
- `away emergency` restaura na hora. `away off` para o daemon.
- `sudo ~/adaptive-away/away-root uninstall`: reverte os ajustes e a suspensão e remove tudo. Se não conseguir reverter, aborta sem remover nada.
- Se o daemon cair com o monitor físico desativado, o estado fica em disco e a tela volta ao reiniciar o serviço.

## Decisões
- Wi-Fi power save fica desligado (o Sunshine transmite por Wi-Fi).
- ASPM fora do automático (pode travar a GPU).

## Testes (sem root, monitor e sysfs falsos, com falhas injetadas)
```bash
python3 tests/unit.py && python3 tests/fault.py && python3 tests/fuzz-config.py 1
python3 tests/input-e2e.py && bash tests/tune.sh && bash tests/root-dry.sh && bash tests/sunshine.sh
bash tests/itest.sh && bash tests/suspend.sh && bash tests/stream.sh
```
No sistema real (manuais, o monitor pisca; não toque no PC): `bash tests/real-stress.sh` (ciclos, corridas, jogo na GPU, `kill -9`, custo do daemon), `bash tests/real-workload.sh` (disco, TCP, CPU, ping e Sunshine durante o Away), `bash tests/real-efficiency.sh` (carga pesada e proxies de economia).

Medido no hardware (CachyOS, KDE Wayland, RX 6600, i9-9900K): o limite de CPU escala o fps de forma linear (glxgears sem vsync: 22 mil fps sem limite, 2,7 mil com os freios do perfil `game`, 950 com o ciclo de congelamento); cargas de fundo em Away rodam a cerca de 100% do normal; carga pesada em Away leva 1,33x o tempo normal; daemon em normal usa ~14 MB e ~15 acordadas por minuto; o `away power` estimou ~47 W normal e ~43 W em Away (estimativa, sem medidor de tomada).
Verificado ao vivo: entrar/sair por DPMS, saída por input físico (0,7 s), troca de suspensão, botão Suspender chamando o Away, conexão nova do Moonlight acendendo a tela (0,1 s), e o fim de uma sessão do Sunshine (`Ping Timeout`) devolvendo ao Away em 2 s.
Não verificado: consumo real em watts (só estimativa), jogo real (só `glxgears`) sob o limitador de fps, o vídeo do YouTube durante o Suspender (retomada de players MPRIS).
