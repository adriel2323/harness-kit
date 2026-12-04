# Recursos de la máquina: reglas para los agentes

> Vigente desde 2026-12-04 (Fase 0 de `docs/plan-recursos-integrado.md`).
> Son **reglas transitorias**: cuando exista `harness-heavy submit`/`wait`
> (R1.7), la sección «Corridas largas» cambia. El resto sigue igual.

## Por qué

El 2026-12-04 la máquina se colgó y hubo que apagarla a la fuerza. Dos subagentes lanzaron cada uno, con `nohup … &`, una mutación con tests de integración: unos 177 contenedores Postgres en 17 minutos. No lo hicieron por capricho: la mutación estaba deshabilitada con un `echo` en la config, una llamada a Bash dura como mucho 10 minutos y no había un camino del arnés para algo más largo. Estas reglas son ese camino.

## Reglas

1. **Lo pesado solo pasa por los wrappers:**
   - `tools/run-mutation.sh` para la mutación;
   - `tools/run-tests.sh` para la suite;
   - `./init.sh` para la verificación.

   Nunca llames al mutador directo (`gremlins`, `stryker`, `mutmut`, `go-mutesting`, `cargo mutants`, `pitest`, `mutate.py`).
2. **Nunca `nohup`, `&`, `setsid` ni scripts propios** (`run_gremlins.sh`, drivers en el scratchpad) para correr tests o mutación.
3. **Corridas largas (regla transitoria).** Una corrida por llamada a Bash, que entre en **9 minutos**. Si un archivo no entra:
   - corré menos a la vez (un archivo por llamada);
   - si aun así no entra, devolvé `partial` con lo que hiciste y qué falta;
   - el lead decide. **No esperes en bucle** (`until grep …; sleep`).
4. **Lo pesado va de a uno.** El lead nunca lanza dos subagentes de fase pesada (mutación, suite de integración) en paralelo. El subagente no lanza dos corridas pesadas a la vez.
5. **Mutación solo con pruebas unitarias.** Nunca agregues tags de integración (`-tags integracion`, `integration`, `e2e`) a una mutación, salvo que el proyecto tenga `HARNESS_MUTATION_ALLOW_INTEGRATION=1`.
6. **No amplíes la corrida por tu cuenta.** Si un scope angosto da sobrevivientes raros y querés correr la suite entera o la integración, **pedíselo al lead** en `next`. No lo hagas vos.
7. **Leé la última línea, no el log.** Los wrappers terminan con una línea `[harness] RESULT=…`, y el hook `Stop` deja su log en `progress/.init-last.log`. Abrí el log solo si `RESULT` no alcanza para decidir.
8. **Nunca crees `.harness-guard-off`** ni apagues protecciones (`HARNESS_MEM_MAX=off`, etc.).

## Exit code → acción

| Exit | Significa | El subagente | El lead |
|---|---|---|---|
| 0 | Verde | Sigue | — |
| 1 / 3 | Sobrevivientes / evidencia truncada | `partial` (nunca PASS con 3) | Vuelve al `tdd_craftsman` o corre sin `--max` |
| 2 | La suite sin mutar está roja | `blocked` | Vuelve al `tdd_craftsman` |
| 64 | Uso inválido | Corrige la llamada; no la repite igual | — |
| 75 | No hubo turno o se abortó por recursos (desde la Fase 1) | Un solo reintento; si vuelve a dar 75, `blocked` con el motivo | Le avisa al humano; no reintenta en bucle |
| 78 | Mutación deshabilitada en la config | `blocked`; **no** llames al mutador directo | Decide el humano: habilitarla o eximir la feature |
| 124 | La herramienta cortó la llamada por tiempo | `partial`: qué corrió y qué falta (regla 3) | Parte la corrida o la posterga |
| 137 | El cgroup mató un proceso por memoria | Hallazgo (test o mutante patológico); no reintentes igual | Lo registra |
