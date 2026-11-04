# Formato del hallazgo

Cada hallazgo es **un bloque YAML** dentro del informe Markdown, con una
etiqueta de valla `yaml hallazgo` para que los tools lo encuentren sin ambigüedad.
Los campos son fijos y los valores enumerados se escriben tal cual, sin tildes,
para que sean grepeables.

````markdown
```yaml hallazgo
id: L2-gpt-03                 # <lente>-<alias del auditor>-<n>; lo asigna el auditor
lente: L2                     # L1 | L2 | L3 | L4
titulo: Los privilegios impiden operaciones obligatorias
severidad: P1                 # P0 | P1 | P2 | P3
certeza: confirmado           # confirmado | probable | no_verificable
tipo: contradiccion           # contradiccion | omision | ambiguedad | sobredimension | riesgo | pregunta | fortaleza
evidencia:
  - doc: T                    # alias del manifiesto
    lineas: "131-136"         # una línea o rango
    cita: "compras_app no tiene privilegios de escritura sobre el esquema rafam"
  - doc: T
    lineas: "548"
    cita: "la API inserta en rafam.sync_pedido"
problema: >
  La API debe encolar en rafam.sync_pedido, pero su rol no puede escribir ese esquema.
consecuencia: >
  Siguiendo los permisos al pie de la letra, el refresco puntual falla; resolverlo
  con privilegios amplios rompe la separación.
resolucion: aclarar            # agregar | sacar | aclarar | medir
alternativa_por_resta: >       # obligatoria si resolucion = agregar
  no aplica: es una contradicción entre dos secciones, no falta de mecanismo.
recomendacion: >
  Privilegios por proceso, tabla y operación; excepción estrecha para la cola.
cierre: >                      # condición verificable, no "definir X"
  Con los roles reales, las operaciones requeridas funcionan y la escritura sobre
  la copia, el UPDATE del historial y el DDL fallan.
momento: antes de F-003        # antes de <fase | feature | hito | produccion>
bloquea_proxima_fase: true     # true si hay que cerrarlo antes de la PRÓXIMA fase del plan; alimenta el veredicto
hipotesis_medible:             # opcional; obligatoria si certeza = probable y se puede medir
  consulta: >
    SELECT count(*) FROM ... WHERE beneficiario <> proveedor_oc  -- solo lectura
  cambia_si: >
    Si da 0 en 3 ejercicios, baja a P3; si da > 0, se confirma.
```
````

## Reglas

- **`cita`**: texto literal copiado del documento, de 200 caracteres como máximo.
  Se permite normalizar espacios. No se parafrasea: si no podés citar, la
  certeza es `no_verificable`.
- **`lineas`**: las del archivo **tal como lo lista el manifiesto** (mismo
  sha256). `audit.py verify` busca la cita en ±5 líneas: si la encuentra
  ahí marca `verificada`, si la encuentra en otro lugar `desplazada`, y si no
  aparece `no_encontrada`.
- **`tipo: fortaleza`**: se usa para lo que conviene conservar. Va sin
  `resolucion` ni `cierre`.
- **`tipo: pregunta`**: información que falta y cambiaría el veredicto. En
  `consecuencia` va qué conclusión depende de la respuesta.
- **`momento`**: si no sabés cuándo bloquea, poné `antes de produccion` y bajá la
  certeza. Es el campo que alimenta la regla del veredicto.
- **`alternativa_por_resta`**: es obligatoria si `resolucion = agregar`. Vale
  responder `no aplica: <por qué>`, pero no dejarla vacía.

## Bloque de verificación (lo escribe el verificador en R3)

Uno por hallazgo verificado, con etiqueta de valla `yaml verificacion`:

````markdown
```yaml verificacion
id: L2-astra-03                # el ID del hallazgo verificado, tal cual
resultado: PARCIALMENTE_CONFIRMADO   # CONFIRMADO | PARCIALMENTE_CONFIRMADO | INCORRECTO | SOBREVALORADO | SUBVALORADO | NO_VERIFICABLE
severidad_sugerida: P2         # solo si SOBREVALORADO o SUBVALORADO
nota: "T:533 sí actualiza _visto_en; queda la ambigüedad, no el error."
cita_propia: { doc: T, lineas: "533", cita: "y _visto_en = now()" }
recomendacion_cuestionada: >   # opcional: si la recomendación es desproporcionada, la alternativa mínima
  Frescura por entidad; no hace falta publicación atómica de toda la copia.
```
````

Las omisiones que agrega el verificador van como bloques `yaml hallazgo`
normales, con su propio alias en el `id`.

## Lo que calcula `tools/audit.py` (nadie lo escribe a mano)

- **R2 (`verify`)**: marca cada cita como `verificada`, `desplazada` o
  `no_encontrada`, en `r2/citas.json`.
- **R4 (`consolidate`)**: agrupa los hallazgos por evidencia solapada (mismo
  documento, rangos de líneas a ±1), calcula el consenso `k/N`, aplica
  `severidad_sugerida` y deriva el estado de cada grupo:
  - `descartado`: cita no encontrada o INCORRECTO;
  - `confirmado`: CONFIRMADO, PARCIALMENTE, SOBRE o SUBVALORADO;
  - `sin_verificar`: sin bloque de R3;
  - `no_verificable`.
- **Puerta**: la `decision` se anota en la matriz del dictamen (ver
  `puerta-y-ledger.md`).

## Informe de cada auditor (R1)

```markdown
# R1 · <lente> · <alias del auditor>
Manifiesto: <id> · Modelo: <id exacto> · Proveedor: <proveedor>

## Reconstrucción          (L1 y L3: qué entendiste; L4: la versión mínima)
## Fortalezas              (bloques tipo: fortaleza)
## Hallazgos               (bloques yaml hallazgo, ordenados por severidad)
## Preguntas que cambiarían el veredicto
## Veredicto propuesto     (uno de los 4, con una línea de justificación)
## Límites                 (qué no leíste, qué no pudiste verificar)
```
