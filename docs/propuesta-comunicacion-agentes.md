# Propuesta: comunicación entre agentes a más bajo nivel. ¿Conviene?

Estado: **evaluado con datos (2026-12-04), propuesta para implementar** dentro de `docs/plan-recursos-integrado.md` (ítems R2.5 a R2.8).

## La hipótesis

Pasar la comunicación entre el lead y los subagentes a un formato de más bajo nivel (códigos, campos fijos, menos prosa) para procesos que se orquestan. Ahorraría tokens y tiempo de lectura sin perder la trazabilidad para el humano.

## Cómo se midió

Sobre las 6 sesiones más recientes de `web-artefactos` y de `mcp-datos` (`~/.claude-trabajo/projects/…`):

- 136 subagentes;
- 122 informes de cierre (`SubagentHandback`);
- todos los resultados de herramientas que leyó el lead.

Los tokens se estimaron como caracteres / 4.

## Qué mostraron los datos

**1. Los informes de los subagentes ya son cortos y pesan poco.**

| Agente | Informes | Mediana | Máximo |
|---|---|---|---|
| `tdd_craftsman` | 62 | 1632 chars (~400 tok) | 4760 |
| `judge` | 23 | 1660 | 3269 |
| `mutation_tester` | 15 | 1226 | 1972 |
| `gherkin_author` | 3 | 1410 | 1904 |

El contrato de 4 campos (`status`/`artifact`/`risks`/`next`) ya funciona como formato de bajo nivel. Los informes suman ~84k tokens en 12 sesiones, unos 7k por sesión. Del total que lee el lead, los retornos de `Agent` son el **6%**.

**2. Lo que se lleva el contexto del lead es otra cosa:**

| Fuente | Tokens | % |
|---|---|---|
| Bash de exploración (grep/cat/sed/ls/python sobre PRD, docs, código) | ~320k | 49,5% |
| Mensajes entrantes (notificaciones, informes, hooks) | ~146k | 22,5% |
| Texto propio del lead | ~73k | 11,2% |
| Retornos de `Agent` | ~39k | 6,0% |
| Tests y mutación por Bash | ~23k | 3,6% |

Dentro de la exploración hay dos bolsas que sí son de orquestación:

- **Vigilar la máquina a mano:** `docker ps`, `pgrep`, etc. Fueron **128 llamadas y ~31k tokens**.
- **Reconstruir el estado leyendo `progress/`:** grep, sed, tail y python sobre `progress/`. Fueron **~36k tokens**.

**3. El problema de comunicación más caro es que el informe no llega, no su tamaño:**

- 14 de 136 subagentes (**10%**) terminaron sin entregar su informe.
- 24 de 86 notificaciones no traían resultado. Varias decían «waiting on its own background work», que es el mismo patrón de corrida en segundo plano del incidente.
- El lead gastó **41 `SendMessage` y 35 `TaskStop`** en recuperar o cortar subagentes.

**4. La prosa de los informes lleva el criterio, y eso no se puede comprimir.** Ejemplo real de un `mutation_tester` (`oauth_puente`):

- `status: done` con «score 261/261 = 100%, tras verificar por overlay … gremlins crudo 247/262 = 94.3%»;
- `next: … el veredicto PASS depende de aceptar la verificación por overlay`.

Si eso se redujera a `status=done score=100`, el lead perdería justo lo que tenía que decidir. Peor: el 94,3% crudo quedaría escondido detrás de un `done`.

## Veredicto

**Como reemplazo general: no conviene.** Ahorraría como mucho una parte del 6% y perdería el criterio que el lead necesita para decidir.

**Sí conviene a bajo nivel en cuatro lugares**, donde el dato es mecánico y hoy se obtiene caro o se pierde:

| | Qué | Por qué (dato) | Ganancia esperada |
|---|---|---|---|
| R2.5 | **Sobre + cuerpo.** El subagente escribe `progress/.handoff/<fase>-<feature>.json` con los campos mecánicos (`status`, `exit`, `score_raw`, `score_adj`, `method`, `counts`, `artifact`, `runs`, `next_action`), y además manda su prosa como hasta hoy | El Gatekeeper puede validar contra el disco sin interpretar prosa. Un `score_raw` distinto de `score_adj` salta solo | Menos errores, más que menos tokens |
| R2.6 | **El sobre es el plan B de la entrega.** Si no llega el `SubagentHandback`, el lead lee el sobre del disco antes de mandar un `SendMessage` | 10% de subagentes sin informe; 41 `SendMessage` + 35 `TaskStop` | Menos idas y vueltas, menos estado perdido |
| R2.7 | **`harness-heavy status` reemplaza la vigilancia a mano** (ya está en R1.1; acá se mide) | 128 llamadas `docker`/`pgrep`, ~31k tokens | Una línea por corrida |
| R2.8 | **`harness state`: el estado del trabajo en un vistazo.** Feature activa, escenarios aprobados o no, último `RESULT` por fase, sobres pendientes, `.suite-pendiente`, corridas vivas. Todo sale de `feature_list.json`, `progress/.handoff/` y del estado de `harness-heavy` | ~36k tokens reconstruyendo estado desde `progress/` | Un comando al arrancar y antes de cada fase |

**Trazabilidad para el humano: no cambia.**

- Los `.md` de `progress/` (`tdd_*`, `judge_*`, `mutation_*`) siguen siendo la fuente para leer.
- El sobre JSON es un índice para máquinas, con punteros a esos `.md` y a los `runs/` de `harness-heavy`.
- `progress/history.md` y el historial no cambian.

## Formato del sobre (borrador)

```json
{"v":1,"fase":"mutation","feature":"oauth_puente","agent":"mutation_tester",
 "status":"done","exit":0,"ts":"2026-12-04T15:02:11Z",
 "score_raw":94.3,"score_adj":100.0,"method":"overlay","killed":261,"lived":0,"not_covered":0,
 "artifact":"progress/mutation_oauth_puente.md","runs":["r9k2m1"],
 "next_action":"lead_decide","next_reason":"PASS depende de aceptar overlay"}
```

- `next_action` es un valor fijo: `close`, `back_to_tdd`, `rerun`, `widen_scope`, `lead_decide` o `human_decide`. Es lo único que el lead necesita para elegir la rama; el `next_reason` y la prosa explican el porqué.
- El sobre lo **escribe una herramienta**, no el agente a mano: `harness handoff --fase … --status … --exit … [--score-raw …]`. Así no hay JSON roto ni campos inventados, y la herramienta lee el `RESULT=` del último run para cruzarlo con lo que declara el agente.

## Cómo comprobar que sirvió

Repetir esta misma medición sobre 6 sesiones después de implementarlo. Se espera:

- llamadas `docker`/`pgrep` del lead: de ~128 a menos de 15;
- lecturas de `progress/` para reconstruir estado: de ~36k tokens a menos de 8k;
- `SendMessage` + `TaskStop` de recuperación: de ~76 a menos de 20;
- ningún cierre con `score_raw` por debajo del umbral sin una decisión registrada.

Si no se cumple, se revierte. El sobre es aditivo y quitarlo no rompe nada.
