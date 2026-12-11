# Decisões arquiteturais

## ADR-001 — Modos de contagem do orçamento

**Status:** aprovada
**Data:** 2026-12-11
**Problema:** além do modo existente, o usuário quer que o orçamento conte sem
depender de quais programas estão abertos.
**Alternativas consideradas:** manter a contagem ligada a jogos; contar enquanto
o daemon está ativo; contar também durante a parada do daemon.
**Decisão escolhida:** oferecer `game` (comportamento atual) e `always` (conta
enquanto o daemon está ativo, independente dos programas). O daemon parado pausa
a contagem. A CLI seleciona o modo com `--mode game|always`.
**Responsável pela decisão:** usuário, após recomendação.
**Justificativa:** mantém compatibilidade por padrão e atende o novo caso sem
alterar a arquitetura do serviço.
**Consequências positivas:** mudança pequena, modo explícito no status e no
arquivo de configuração.
**Consequências negativas:** `always` depende do daemon estar rodando; bônus de
lançamento não se aplica nesse modo.
**Impacto no projeto:** configuração, CLI, máquina de estados, daemon, status,
persistência, testes e documentação.

**Aplicação no próximo ciclo:** aprovada junto com ADR-001. O ciclo em andamento
guarda seu modo atual; a alteração configurada entra quando um novo ciclo começa.
