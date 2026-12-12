# Diário de desenvolvimento

## 2026-12-12 — Overlay no modo always

- **Objetivo:** exibir o bloqueio também quando o modo `always` inicia uma pausa
  sem nenhum jogo aberto.
- **Arquivos alterados:** `gamedoro/daemon.py`, `tests/test_daemon.py`, README.
- **Implementação:** sem jogo em `always`, o overlay cobre todas as telas e
  permanece aguardando Enter após o fim do temporizador. Também cobre todas as
  telas se um jogo estiver aberto em outro workspace. O comportamento de ocultar
  o overlay quando um jogo sai de vista em modo `game` não muda.
- **Validação:** testes direcionados e suíte completa executados após a alteração.

## 2026-12-11 — Modo independente de programas

- **Objetivo:** permitir o bloqueio após um período contado mesmo sem jogos
  abertos e tornar o modo alternável pela CLI.
- **Arquivos alterados:** `gamedoro/cycle.py`, `config.py`, `state.py`,
  `daemon.py`, `ctl.py`, `__main__.py`; README e exemplo TOML; testes de ciclo,
  configuração, estado, daemon, CLI e status.
- **Implementação:** modos `game` e `always`; CLI `--mode`; status reporta modo;
  modos em curso persistem; troca ocorre ao iniciar novo ciclo. Bônus de
  lançamento é ignorado em `always`.
- **Validação:** `python3 -m unittest` executado: 231 testes aprovados.
  `git diff --check` também passou sem erros de whitespace.
