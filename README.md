# Adaptive Away Mode

PC sempre ligado. Em Away o monitor apaga e o sistema se adapta ao que roda; teclado, mouse ou controle FISICO traz tudo de volta.

## Peças
- `away-daemon` (serviço de usuário `away-daemon`): escolhe o perfil pela situação (repouso, transferência, leve, moderado, pesado, IA/GPU, jogo limitado, stream, seguro). Config: `~/.config/adaptive-away/config.json` (recarrega sozinha; valor inválido volta ao padrão).
- `away` (CLI): `status | enter | leave | emergency | reload | on | off | sunshine on|off|status`. `modo-sleep` = `away enter`.
- `away-input` (root): vigia só dispositivos físicos; ignora virtuais (libvirtualhid do Sunshine), sensores de movimento e deriva de analógico.
- `away-root` (root): `install`, `uninstall`, `stage-suspend away|original` (vale no próximo boot), `stage-virtual on|off` (parâmetro do kernel no Limine, vale após reiniciar).
- `away-boot` (root, boot) aplica a suspensão agendada. `away-tune` (root): SATA, PCI, turbo, frequência máxima, GPU.
- `away-stream`: chamado pelo Sunshine. `away-game`, `away-watch`: legados (o `away-watch` está desativado).
- `tests/`: `itest-basico.sh` e `itest-virtual.sh` (monitor e input falsos; nunca tocam no monitor real).

## Instalação e uso

Requisitos: Linux com systemd, KDE Plasma (Wayland), `power-profiles-daemon`, python 3, `sudo`. Testado no CachyOS com KDE 6, RX 6600 e i9-9900K.

```bash
git clone https://github.com/LQ13ofc/Adaptive-Away.git ~/adaptive-away
cd ~/adaptive-away
```

1. **Parte de usuário** (sem root): crie o serviço e o comando `away`.
```bash
mkdir -p ~/.config/systemd/user ~/.local/bin
sed "s|%h/adaptive-away|$HOME/adaptive-away|" away-daemon.service > ~/.config/systemd/user/away-daemon.service
ln -sf ~/adaptive-away/away-ctl ~/.local/bin/away
systemctl --user daemon-reload && systemctl --user enable --now away-daemon
away status
```
2. **Parte de root** (detector de input físico, ajustes de SATA/PCI/turbo/GPU, regra sudo restrita):
```bash
sudo ~/adaptive-away/away-root install
```
3. **Opcional, vale após reiniciar:**
```bash
sudo ~/adaptive-away/away-root stage-suspend away      # desativa a suspensão real; volte com: original
sudo ~/adaptive-away/away-root stage-virtual on        # monitor virtual (Limine) para o Sunshine
away sunshine on                                       # integra o Sunshine; reinicie o Sunshine depois
```

Uso diário: `away enter` apaga o monitor e economiza; teclado, mouse ou controle físico desfazem. `away status` mostra o perfil atual. `away emergency` restaura tudo.

Testes (monitor e input falsos): `python3 tests/fault.py`, `bash tests/itest-basico.sh`, `bash tests/itest-virtual.sh`.

## Desfazer
- `away off` para o daemon, que desfaz tudo ao sair. `away emergency` restaura na hora.
- `sudo ~/adaptive-away/away-root uninstall`: remove serviços, regra de root e monitor virtual; restaura a suspensão original.

## Decisões
- Wi-Fi power save fica desligado (o Sunshine transmite por Wi-Fi).
- ASPM fora do automático (pode travar a GPU).
- A RX 6600 é a GPU principal e não entra em D3cold com o KDE nela.
- Se o daemon cair com o monitor físico desativado, o estado fica em disco e a tela volta ao reiniciar o serviço.
