# Planejamento: modos de contagem do Gamedoro

## Objetivo

Permitir escolher se o orçamento de jogo conta apenas com um jogo configurado
aberto ou durante todo o tempo em que o daemon estiver executando.

## Requisitos

- **Original:** manter o ciclo de jogo e bloqueio existentes.
- **Original:** disponibilizar um modo que conte independentemente de programas
  abertos e uma forma simples de alternar pela CLI.
- **Decisão aprovada:** `game` mantém o comportamento atual; `always` conta
  enquanto o daemon roda, mas não enquanto ele está parado.
- **Decisão aprovada:** alterações de modo passam a valer no próximo ciclo de
  jogo; o ciclo ativo mantém o modo com que começou.
- **Decisão adicionada:** bônus de lançamento só se aplica em modo `game`, já que
  `always` mede diretamente o tempo decorrido com o daemon ativo.

## Solução e etapas

1. Adicionar `mode` à configuração validada e à CLI (`--mode game|always`).
2. Fazer o ciclo consumir o orçamento de acordo com o modo e preservar o modo
   ativo em reinicializações.
3. Mostrar modo e progresso corretos no status.
4. Testar os dois modos, alternância, persistência e documentação.

## Critérios de conclusão

Os testes devem verificar que `game` pausa sem jogo aberto, `always` continua
contando, e o modo selecionado é persistido e retomado corretamente.
