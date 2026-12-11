# Diário de desenvolvimento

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
