# Puerta humana (R6) y registro de hallazgos (R7)

## R6 · Matriz de decisión

Es la forma de `Respuesta_Auditoria.md` del caso Hacienda, que funcionó. Va al
final de `progress/audit_<id>.md` y la completa el humano, o el autor con
aprobación del humano:

| ID | Sev. | Decisión | Qué cambia | Dónde | Cierre y momento |
|---|---|---|---|---|---|
| L2-gpt-03 | P1 | aceptado | Roles por proceso; excepción para la cola | spec §G4 | Prueba de privilegios · antes de F-003 |
| L4-opus-01 | P1 | disuelto | Sin espejo: consulta a demanda | spec §G3 | — |
| L1-glm-02 | P2 | diferido | — | — | reactivar_si: «alertas» · S2 |

Valores de **Decisión** (sin tildes):

- `aceptado`: se corrige tal cual.
- `aceptado_acotado`: se corrige el problema real sin la recomendación
  excesiva. Se dice qué parte no se adopta.
- `disuelto`: el problema deja de existir por un recorte o un cambio de diseño.
  Se dice cuál.
- `diferido`: se resuelve más adelante. Necesita `reactivar_si` y un momento.
- `riesgo_aceptado`: no se resuelve, a conciencia. Se dice quién lo acepta.
- `no_aceptado`: se explica por qué, con evidencia.

**Cómo la presenta el lead:**

```markdown
## 🚪 PUERTA DE AUDITORÍA — <id>
**Veredicto derivado:** <…> · **Panel:** <…> (<monoproveedor sí/no>)
**Lo que bloquea ahora:** <P0/P1 con momento = antes de la próxima fase>
**Versión mínima propuesta (L4):** <2–4 líneas> · disuelve: <IDs>
**Hipótesis para medir antes de decidir:** <lista corta>
**Alarmas:** <aceptación 100 % | crecimiento > 25 % | hallazgos sin dueño>

Completá la matriz de decisión en progress/audit_<id>.md, o respondé
«acepto la recomendación» para tomar las decisiones sugeridas por el
consolidador (quedan como `aprobado por humano (delegado)`).
```

**Sin respuesta, no se avanza** al Gherkin en `plan`/`delta` si hay un P0, o un
P1 con momento «antes de la próxima fase». En `hito` y `estructural` sí se
avanza, y la puerta queda registrada en el ledger como pendiente.

## Alarmas (las calcula el lead)

- **Aceptación del 100 %** con ≥ 5 hallazgos: se le pregunta al humano cuáles
  podrían ser `disuelto` en lugar de `aceptado`. En el caso Hacienda fue 21/21 y
  luego el recorte disolvió varios.
- **Crecimiento:** si los documentos del manifiesto crecen > 25 % en bytes tras
  incorporar las decisiones, se sugiere un `delta` con L4 antes del Gherkin.
- **Hallazgo sin dueño:** un `aceptado` o `diferido` sin momento, o un `diferido`
  sin `reactivar_si`, es un error que el Gatekeeper rechaza.

## R7 · Ledger

`progress/audit_ledger.md` es acumulativo, uno por proyecto, y no se borra:

```markdown
# Ledger de auditoría

| ID | Auditoría | Título | Sev. | Estado | Dónde / por qué | reactivar_si | Momento |
|---|---|---|---|---|---|---|---|
| L2-gpt-03 | plan-mostrador-20261027 | Privilegios vs. operaciones | P1 | resuelto | spec §G4; test @s12 F-003 | — | F-003 |
| L1-glm-02 | plan-mostrador-20261027 | Control de Corralón omitible | P1 | diferido | Corralón sale del MVP | corralon, articulo controlado, nomenclador | S3 |
```

**Estados:** `abierto` | `resuelto` | `disuelto` | `diferido` |
`riesgo_aceptado` | `descartado`.

- `resuelto` exige un puntero verificable: una sección de la spec y, si aplica,
  el escenario `@s` o el test que lo cubre.
- `reactivar_si` es una lista de **términos grepeables** (temas, entidades,
  nombres de feature) y no una frase.

## Reactivación

El lead la ejecuta (lote 3):

1. **Al abrir la spec de una feature**, el `craftsman_lead` hace grep de los
   términos `reactivar_si` de los hallazgos `diferido` y `riesgo_aceptado`
   contra el nombre, la descripción y el `acceptance` de la feature.
2. Si hay coincidencia, le pasa esos hallazgos al `spec_partner` como
   **entrada obligatoria**: tiene que resolverlos (pasan a `resuelto` con su
   puntero) o re-diferirlos explícitamente con el humano.
3. **En modo `hito`**, L3 revisa los `diferido` cuyo momento ya pasó.
4. **En modo `delta`**, el extracto del ledger va en el manifiesto: lo que el
   plan nuevo deja caer sin registrar es un hallazgo.
