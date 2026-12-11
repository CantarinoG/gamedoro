# Aprendizados

## O que foi construído?

Uma escolha de política de tempo: `game` conta somente quando um jogo
configurado está aberto; `always` conta sempre que o serviço está ativo.

## Como funciona?

1. `--mode game` ou `--mode always` grava o valor em TOML.
2. `Settings.validate()` rejeita outros valores.
3. `Cycle.tick()` decide se desconta o orçamento.
4. O daemon guarda alterações do modo para o ciclo seguinte.
5. `state.py` persiste o modo ativo para uma reinicialização não alterar o
   comportamento de um ciclo em andamento.

## Conceitos aplicados

- **Máquina de estados:** `PLAYING`, `BLOCKED` e `READY` continuam delimitando as
  fases. O modo altera apenas a regra de consumo durante `PLAYING`.
- **Configuração validada:** o tipo `str` permite representar a opção, e
  `validate()` restringe-a ao conjunto fechado `game`/`always`.
- **Persistência compatível:** estados antigos sem a chave `mode` usam o modo da
  configuração, mantendo compatibilidade com o formato anterior.
- **Teste unitário:** o tempo é injetado em chamadas a `tick`, então a regra pode
  ser testada sem esperar pelo relógio real.

## Decisões e alternativas

O padrão continua sendo `game`, evitando mudar usuários existentes. `always`
conta com o daemon ativo, não enquanto ele está parado. Bônus de lançamento fica
limitado ao modo `game`, pois em `always` o tempo já é contado continuamente.
Ver ADR-001 para o registro completo.

## O que observar ao evoluir

Se um modo futuro precisar contar também enquanto o serviço está parado, será
necessário definir como o tempo de suspensão do computador deve ser tratado e
como evitar que uma parada manual consuma o orçamento. Também será necessário
revisar o carregamento do estado e as mensagens de status, não apenas a condição
em `Cycle.tick()`.
