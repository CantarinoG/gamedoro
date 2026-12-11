# Fluxo do sistema

O CLI salva a seleção em `config.toml`. O daemon carrega essa configuração e
restaura o ciclo salvo. A máquina de estados decide se desconta o tempo:

```mermaid
flowchart TD
    A[CLI --mode game ou always] --> B[config.toml]
    B --> C[Daemon]
    C --> D{Ciclo PLAYING}
    D -->|game: jogo aberto| E[Desconta orçamento]
    D -->|game: sem jogo| F[Orçamento pausado]
    D -->|always: daemon ativo| E
    E --> G{Orçamento esgotado?}
    G -->|sim| H[Bloqueia jogos abertos e inicia intervalo]
    G -->|não| D
    H --> I[READY / confirmação / novo ciclo]
```

`Cycle` contém o modo ativo e o orçamento. O daemon procura jogos para congelar
durante o bloqueio nos dois modos. A configuração recém-editada é mantida como
próximo modo e aplicada quando começa o próximo ciclo. `state.py` salva o modo
ativo, evitando que uma reinicialização mude silenciosamente um ciclo em curso.

O timer só avança enquanto o daemon está executando. O estado de bloqueio
continua seguindo o comportamento já existente e conta em tempo de parede mesmo
se o daemon parar.
