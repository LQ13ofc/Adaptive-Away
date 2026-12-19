# Changelog

## Não lançado (candidato a v1)
- Perfis adaptativos (9), daemon em Python, helper de input físico, instalador de root reversível, troca de suspensão e monitor virtual agendados para o próximo boot, integração com o Sunshine, `away doctor`.
- Testado sem root com monitor, input e sysfs falsos e falhas injetadas; ciclo Away por DPMS verificado no hardware real.
- Sunshine: conexão acende a tela, fim da sessão (inclui sessão pausada) volta ao Away; botão Suspender do KDE chama o Away; limitador de fps por congelamento; `away power`.
- Pendente: consumo real em watts (só estimativa), jogo real sob o limitador, retomada de players MPRIS.
