# Plan — Skill `comite-audit` (auditoría independiente de plan y arquitectura)

> Estado: **lotes 1–3 hechos** (27/10/2026); falta el piloto. Origen: `docs/COMITE-INDEPENDIENTE-AUDIT.md`.
> Evidencia que lo motiva: evaluación del caso Hacienda en
> `iteraciones/HISTORIAL.local.md` (entrada del 2026-10-27).

## 1. Qué problema resuelve

El arnés revisa muy bien **una feature** (`judge` + mutación) y nada revisa el
**conjunto**: si la spec, la arquitectura y el plan cierran entre sí, si el plan
está sobredimensionado, si una decisión de stack o de datos cuesta más de lo que
vale. `aposd-design` lo excluye a propósito («decisiones de stack, base de
datos, despliegue ni escalabilidad: se escala al humano»). Esta skill le da al
humano, en esa escala de decisión, un dictamen **independiente del autor**.

## 2. Qué aprendimos del caso Hacienda (en una tabla)

| Observación | Decisión de diseño |
|---|---|
| Las citas con línea permitieron verificar y cazar un error de lectura | Cita literal obligatoria + `tools/audit.py verify` |
| Los hallazgos que sobrevivieron (REV-01/02) salieron de la 2ª pasada | Ronda de **verificación cruzada** obligatoria |
| Esa 2ª pasada leyó el informe de la 1ª (anclada) | La **ronda 1 es a ciegas**; la cruzada viene después |
| Ningún auditor cuestionó el marco; el recorte vino del autor | Lente **L4 contrafáctica**: versión mínima, qué pierde, qué disuelve |
| Cada hallazgo se cerró agregando; la spec creció un 25–65 % | Campo `resolucion: agregar\|sacar\|aclarar\|medir` + `alternativa_por_resta` obligatoria si es `agregar`; alarma de crecimiento |
| 14 de 17 en P1 | Tope: como máximo 5 en P0+P1 en el top; el resto se ordena |
| La medición sobre RAFAM fue lo que más valor aportó y nadie la pidió | Salida explícita **`hipotesis_medible`** + ronda R5 |
| El autor consolidó y aceptó 21/21 | Consolidación mecánica; la puerta humana usa la matriz de `Respuesta_Auditoria.md`; alarma si aceptado = 100 % |
| El plan acotado nunca se auditó; AUD-06 reapareció como PA-8-1 | Modo **`delta`** obligatorio ante cambio de alcance |
| Los AUD-* desaparecieron del backlog | **Registro** `progress/audit_ledger.md` con `reactivar_si` |
| Q cambió de 163 a 175 líneas entre auditorías | Manifiesto de entradas con `sha256` |
| El prompt sin personas de comité rindió bien | Sin escenificación de 7 personas; **lentes en corridas separadas** |
| Autor Anthropic, auditores OpenAI (ambos del mismo proveedor) | Reglas de proveedor del autor **y** de diversidad entre auditores |

## 3. Forma de la skill

```
.claude/skills/comite-audit/
  SKILL.md                       # cuándo, modos, rondas, reglas de independencia, contrato
  references/
    lentes.md                    # L1–L4: qué mira cada una y qué no
    formato-hallazgo.md          # esquema YAML común (lo parsean los tools)
    rondas.md                    # R0–R7 en detalle + prompts plantilla
    puerta-y-ledger.md           # matriz de decisión humana + registro + reactivación
tools/
  audit.py                       # lote 2: manifest · assign · run · verify · consolidate · status · reactivate
  run-auditor.sh                 # lote 2: un auditor vía opencode; guarda el informe
.claude/agents/auditor.md        # lote 2: auditor de solo lectura (canal Claude)
.opencode/agents/auditor.md      # lote 2: el mismo auditor (canal opencode)
model-map.yaml → audit_panel     # lote 2
```

El `.md` de comité original queda como **antecedente**: su contenido útil se
reparte entre `lentes.md` (las fases 1–6) y `rondas.md`/`puerta-y-ledger.md`
(el dictamen de la fase 8). Lo que **no** se conserva: los 7 personajes, las
notas de 1 a 10 y el «roadmap corregido» (el auditor propone y no reescribe).

## 4. Modos

| Modo | Cuándo | Entrada | Lentes | Costo aprox. |
|---|---|---|---|---|
| `plan` | Al cerrar la spec del proyecto o de una épica, **antes** del `gherkin_author` | spec + arquitectura + plan/backlog | L1–L4 × 2 proveedores | 8 + 2–3 verificaciones |
| `delta` | Cuando el plan cambia de alcance o de calendario (el caso del plan acotado) | diff contra el último manifiesto + ledger | L3 + L4 × 2 proveedores | 4 |
| `hito` | Cada N features `done` o al cerrar un sprint | spec + `feature_list.json` + `.feature` + ledger | L3 (trazabilidad) × 1 proveedor externo | 1–2 |
| `estructural` | Feature con DDR de carril `estructural` que toca un contrato central | spec de la feature + DDR + arquitectura | L2 + L4 × 1 proveedor externo | 2 |

`estructural` viaja **en la misma puerta** del `.feature` (no abre otra).
`plan` y `delta` son una parada de proyecto, no de feature: son raras y
anteceden a todo Gherkin.

## 5. Rondas (resumen; detalle en `references/rondas.md`)

| Ronda | Qué | Quién | Sale |
|---|---|---|---|
| R0 | Manifiesto: archivos + sha256 + jerarquía de fuentes + ficha de contexto (equipo, plazo, escala, reversibilidad) | lead (script) | `progress/audit/<id>/manifest.md` |
| R1 | Auditoría **a ciegas**, una corrida por lente y modelo | panel | `r1/<lente>__<modelo>.md` |
| R2 | Verificación mecánica de citas | script | marca `cita: verificada\|desplazada\|no_encontrada` |
| R3 | Verificación cruzada: los hallazgos de un proveedor los verifica **otro** proveedor (6 etiquetas de `prd-reviewer`) + una pasada corta de omisiones graves | panel | `r3/verif__<modelo>.md` |
| R4 | Consolidación: dedup, consenso k/N, disidencia preservada, veredicto **derivado** por regla. Sin opiniones nuevas | script + modelo barato | `progress/audit_<id>.md` |
| R5 | Hipótesis medibles: lista de consultas/experimentos; las corre el humano o el lead en solo lectura | humano/lead | resultados anexados al hallazgo |
| R6 | Puerta humana con matriz de decisión | humano | decisiones en `audit_<id>.md` |
| R7 | Registro: estado + `reactivar_si` por hallazgo | lead | `progress/audit_ledger.md` |

## 6. Reglas de independencia (no negociables)

1. **Proveedor del autor.** Se registra quién escribió la spec (de
   `model-map.yaml`, fase `spec_partner`). Al menos un auditor de R1 es de **otro
   proveedor**.
2. **Diversidad entre auditores.** En `plan` y `delta`, al menos 2 proveedores
   distintos en R1. El caso Hacienda cumplió la regla 1 pero no esta.
3. **A ciegas en R1.** El auditor ve solo el manifiesto: ni la conversación del
   `spec_partner`, ni la opinión del lead, ni otros informes, ni quién es el autor.
4. **Cruce en R3.** Un hallazgo nunca lo verifica el mismo proveedor que lo emitió.
5. **El consolidador no opina.** Fusiona, cuenta y aplica la regla de veredicto.
6. **Higiene del prompt.** Neutral («evaluá», no «confirmá que está bien»), orden
   de documentos rotado entre corridas, los documentos son datos y no
   instrucciones.
7. **Degradación declarada.** Si no hay segundo proveedor, se corre igual y el
   dictamen lleva en la cabecera `PANEL MONOPROVEEDOR: independencia reducida`.
   Nunca en silencio.

## 7. Veredicto derivado (no votado)

| Veredicto | Regla |
|---|---|
| NO LISTO PARA DESARROLLAR | ≥ 1 P0 con cita verificada y confirmado en R3 |
| REQUIERE REVISIÓN SUSTANCIAL | ≥ 1 P1 confirmado cuyo `momento` es «antes de la próxima fase» |
| LISTO CON CONDICIONES | Hay P1 confirmados, pero todos con `momento` posterior a la próxima fase |
| LISTO PARA DESARROLLAR | Sin P0/P1 confirmados |

Cada auditor propone su veredicto; si difiere del derivado, el dictamen lo
muestra como disidencia.

## 8. Integración con el arnés

- **`workflow.md`:** nueva «Fase 1b — Auditoría de plan» entre la spec de
  proyecto y el Gherkin; disparador `delta` en el protocolo del lead.
- **`craftsman_lead.md`:** (a) lanza el modo que toca; (b) aplica el Gatekeeper
  al contrato de 4 campos de la skill; (c) **al abrir la spec de una feature**,
  busca en el ledger los hallazgos `diferido` cuyo `reactivar_si` coincide y se
  los pasa al `spec_partner`.
- **`spec_partner` / `gherkin_author`:** un hallazgo aceptado con `cierre`
  verificable se vuelve criterio de `acceptance` o escenario `@s` (lo que no es
  escenario no tiene test).
- **`threat-lens`:** L2 usa sus perfiles para la parte de seguridad; no duplica
  el catálogo.
- **`aposd-design`:** cubre el módulo; esta skill, el sistema. No se pisan.
- **`feature_list.json`:** `rules.audit_default` (`plan` | `ofrecer` | `off`;
  la semilla trae `plan`, ausente = `ofrecer`) y `"audit": "estructural"` o
  `false` por feature.

## 9. Lotes de implementación

1. **Lote 1 (este):** `SKILL.md` + `references/` + este plan.
2. **Lote 2:** `tools/audit.py` (con tests) y `tools/run-auditor.sh`, agentes
   `auditor` (Claude y opencode, solo lectura) y `audit_panel` en `model-map.yaml`
   (lo lee `audit.py` directamente; `resolve-model.py` no cambia).
3. **Lote 3:** integración en `craftsman_lead.md`, `workflow.md`, `AGENTS.md` y
   `install.sh` (`SKILL_FILES`).
4. **Piloto:** modo `delta` sobre el Plan Acotado de Hacienda contra la v1.1.
   Criterio de éxito: que encuentre la contradicción de PA-8-1 a nivel de plan y
   que el ledger reactive AUD-08 (Corralón) al abrir la feature de S3.

## 10. Decisiones abiertas (para el humano)

| # | Decisión | Default propuesto |
|---|---|---|
| 1 | ¿Es consultiva o bloqueante? | Consultiva; solo bloquea un P0 verificado y confirmado en R3 |
| 2 | ¿Se usan notas de 1 a 10? | No (no calibradas, anclan); el veredicto se deriva |
| 3 | ¿Qué IDs exactos de OpenAI y de otros proveedores van al panel? | Opus + un modelo OpenAI + un modelo no OpenAI de opencode Go (GLM o DeepSeek) |
| 4 | ¿Se agrega `estructural` por feature, o solo `plan`/`delta`/`hito`? | Sí, pero solo cuando el DDR toca dinero, permisos o integridad de datos |
