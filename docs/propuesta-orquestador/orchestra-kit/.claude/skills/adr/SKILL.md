---
name: adr
description: Registrar decisiones de arquitectura como ADRs en docs/decisions/. Usar cuando se elige entre alternativas estructurales (datos, integración, despliegue, seguridad, contratos entre módulos), cuando una puerta humana de aposd-design o arch-review termina con una elección, cuando se resuelve una decisión abierta de nivel arquitectura, o cuando el usuario dice "dejalo como ADR", "documentá esta decisión" o "por qué hicimos X".
---

# ADR — Architecture Decision Records

Un ADR registra **una** decisión significativa, su contexto, las alternativas
descartadas y sus consecuencias. Vive en `docs/decisions/NNNN-titulo.md`, junto al
código, y **no se edita después de aceptado**: si la decisión cambia se escribe un
ADR nuevo que reemplaza al anterior.

## ¿Merece un ADR?

Escribí un ADR si se cumplen **al menos dos**:

- Revertirlo cuesta más de un día de trabajo.
- Afecta a más de un módulo, servicio o equipo.
- Toca datos de personas, seguridad, integración externa (FHIR, X-Road, padrones) o infraestructura.
- Alguien en 6 meses va a preguntar "¿por qué está hecho así?".
- Hubo alternativas razonables y se descartó alguna.

**No** escribas un ADR para elegir una librería utilitaria, renombrar, ajustar
estilos o cualquier cosa reversible en un commit. Eso va con `orch decide --level menor`.

## Quién escribe ADRs

- **El orquestador** (o vos en una sesión directa) crea y acepta ADRs.
- **Los subagentes NO crean ADRs.** Si un subagente llega a una decisión de
  arquitectura, la registra con `orch ask` (pregunta abierta) y sigue con el supuesto
  o se frena. Así se evitan choques de numeración y decisiones sin aprobación humana.

## Flujo

1. **Revisar lo existente.** Leer `docs/decisions/README.md` y los ADRs relacionados.
   Si la nueva decisión contradice un ADR aceptado, esto es un *reemplazo*: decirlo.
2. **Puerta humana.** Si la decisión no fue aprobada por el usuario, presentar
   2–3 opciones con trade-offs y una recomendación (el mismo formato que usan
   `aposd-design` y `arch-review`) y **esperar la elección**. Nunca aceptar un ADR
   de arquitectura sin aprobación humana explícita.
3. **Crear el archivo:**
   ```bash
   python3 .claude/orchestra/orch.py adr new "Título corto en forma de decisión" --deciders "Adriel" --related "OD-005, spec-014"
   ```
   Imprime la ruta del archivo nuevo (numerado y agregado al índice).
4. **Completar las secciones** (ver plantilla abajo). Reglas:
   - *Contexto*: hechos y fuerzas, no la solución.
   - *Opciones consideradas*: incluir las descartadas con 1 línea de por qué.
   - *Consecuencias*: lo bueno, lo malo, y las preguntas que quedan abiertas (con su OD).
   - *Reglas para agentes*: lo que un agente **no** debe hacer por esta decisión.
     Es la sección que más evita retrabajo.
5. **Marcar el estado** `Aceptado` cuando el usuario lo aprueba y actualizar la fila del índice.
6. **Registrar y conectar:**
   ```bash
   python3 .claude/orchestra/orch.py decide "Título" --agent orquestador --level arquitectura --chosen "Opción B" --options "A|B|C" --why "…" --adr ADR-0009
   python3 .claude/orchestra/orch.py resolve OD-005 --answer "…" --adr ADR-0009   # si venía de una OD
   ```
7. Si el ADR **reemplaza** a otro: en el viejo cambiar solo la línea de estado a
   `Reemplazado por ADR-00XX`; en el nuevo poner `Reemplaza a ADR-00YY` en *Relacionado*.

## Plantilla

```markdown
# ADR-0009: El mapa 147 lee de la réplica, nunca de producción

- **Estado:** Aceptado            <!-- Propuesto | Aceptado | Rechazado | Reemplazado por ADR-00XX -->
- **Fecha:** 2026-11-11
- **Decisores:** Adriel
- **Relacionado:** OD-004 · spec-014 · reemplaza a —

## Contexto
La DB del Sistema 147 es productiva y sin réplica de escritura. El mapa necesita
lecturas frecuentes (cada ≤10 s) de reclamos y cuadrillas.

## Opciones consideradas
1. **Leer de producción** — simple, pero arriesga la operación del 147. Descartada.
2. **Réplica de lectura** ← elegida.
3. **CDC a un store propio** — más fresco, demasiado costo para v1.

## Decisión
Elegimos la réplica de lectura `replica147` porque aísla la carga y ya existe.

## Consecuencias
- ✅ Cero riesgo sobre la operación del 147.
- ⚠️ Retraso de replicación (~5 s) visible en el mapa.
- ❓ ¿Hace falta CDC en v2? → OD-006

## Reglas para agentes
- No abrir conexiones a la DB productiva del 147, ni siquiera de lectura.
- Toda consulta del mapa pasa por `src/data/replica147.py`.
```

## Índice

`docs/decisions/README.md` mantiene una tabla `| ADR | Título | Estado | Fecha |`.
`orch adr new` agrega la fila; al aceptar o reemplazar, actualizar la columna Estado.

## Cómo lo usan los agentes

El `CLAUDE.md` del proyecto apunta al índice. Antes de un cambio estructural,
cualquier agente lee los ADRs relacionados y respeta sus *Reglas para agentes*.
Si cree que un ADR está mal, **no lo contradice en el código**: abre una OD
(`orch ask`) proponiendo reemplazarlo.
