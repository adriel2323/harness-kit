# Sobre de handoff (R2.5, R2.6)

Indice para maquinas de lo que un subagente declara al cerrar una fase. La
prosa del informe (`status`/`artifact`/`risks`/`next`) **sigue siendo
obligatoria** y es la fuente para el humano; el sobre es aditivo.

## Que es

`progress/.handoff/<fase>-<feature>.json` (v=1): `fase`, `feature`, `agent`,
`status`, `exit`, `ts`, y si aplican `score_raw`, `score_adj`, `method`,
`killed`, `lived`, `not_covered`, `artifact`, `runs`, `next_action`,
`next_reason`. Lo escribe una herramienta (nunca a mano):

```
bash <kit>/tools/harness.sh handoff --fase mutation --feature X --status done \
  --exit 0 --score-raw 94.3 --score-adj 100 --method overlay --killed 261 \
  --lived 0 --not-covered 0 --artifact progress/mutation_X.md --run r9k2m1 \
  --next-action lead_decide --next-reason "PASS depende de overlay" --agent mutation_tester
```

Cada subagente lo ejecuta **al final, ANTES de su informe**. La herramienta:
valida enums y que `--artifact` exista (exit 64); cruza `--exit` y `status` con
el `exit` y la linea `RESULT=` de cada `--run` de harness-heavy (si no
coinciden, o `done` con run != 0: agrega `mismatch` y sale 65; el sobre se
escribe igual); y si `score_raw` < `HARNESS_MUTATION_THRESHOLD` con `done`,
agrega `warning`.

## next_action y que hace el lead

| Valor | El lead |
|---|---|
| `close` | Verifica gates y cierra (R1). |
| `back_to_tdd` | Relanza `tdd_craftsman` una vez con el feedback del `artifact`. |
| `rerun` | Relanza la misma fase una vez. |
| `widen_scope` | Amplia el alcance (rango/archivos) y relanza la fase. |
| `lead_decide` | Decide el lead leyendo `next_reason` y la prosa; registra la decision. |
| `human_decide` | Para y escala al humano. |

`mismatch` o `warning` presentes: no se avanza sin una decision registrada.

## R2.6: el sobre como plan B de la entrega

Si el informe no llega (sin `SubagentHandback`), el lead corre
`bash tools/harness.sh handoff-show <fase> <feature>` **antes** de mandar un
`SendMessage` o `TaskStop`. Si el sobre existe, la fase termino y alcanza para
decidir; el detalle esta en el `artifact`.

## Estado en un vistazo

`bash tools/harness.sh state [--json]`: feature activa, escenarios, sobres,
marcas `.suite-*`, corridas activas de harness-heavy y ultimo `RESULT` de init.
