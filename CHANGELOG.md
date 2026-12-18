# Changelog

## Não lançado (candidato a v1)
- Perfis adaptativos (9), daemon em Python, helper de input físico, instalador de root reversível, troca de suspensão e monitor virtual agendados para o próximo boot, integração com o Sunshine, `away doctor`.
- Testado sem root com monitor, input e sysfs falsos e falhas injetadas; ciclo Away por DPMS verificado no hardware real.
- Pendente de validação com root: leitura de `/dev/input` real, monitor virtual com Sunshine, ajustes do `away-tune`, consumo em watts.
