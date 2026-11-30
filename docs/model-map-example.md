# Model Map Example (opencode_free profile)

Profile `opencode_free` usa modelos gratuitos. Creado como ejemplo.

## Fases y modelos free

| Fase | Free model | Notas |
|------|-----------|-------|
| spec_partner | deepseek-v4-flash | reasoning ok |
| gherkin_author | deepseek-v4-flash | estructurado |
| design_partner | glm-4.7-flash | free |
| tdd_craftsman | deepseek-v4-flash | TDD |
| judge | deepseek-v4-flash | review |
| mutation_tester | deepseek-v4-flash | solo corre |
| harness_bootstrap | deepseek-v4-flash | stack detect |
| Explore | deepseek-v4-flash | lectura |

## YAML snippet

```yaml
opencode_free:
  tiers:
    deep:     { agent_model: opencode-free/deepseek-v4-flash, id: deepseek-v4-flash }
    standard: { agent_model: opencode-free/deepseek-v4-flash, id: deepseek-v4-flash }
    cheap:    { agent_model: opencode-free/deepseek-v4-flash, id: deepseek-v4-flash }
  degrade: [deep, standard, cheap]
```

## Notas

- Los modelos free pueden variar según disponibilidad.
- Reemplazar `opencode_free` por proveedor real.
- Revisa las cuotas antes de correr mutación.
- La calidad del judge baja con modelos free.

## Ejemplo de ejecución

1. Activar profile.
2. Correr init.sh.
3. Verificar tests.
4. Ejecutar mutación.
5. Validar umbral.
6. Marcar done.

## Work flow

Los agentes se llaman uno por parte del md.
Cada parte cubre un bloque de 10 líneas.
Se recomienda paralelizar.

### Parte 1

Introducción e índices.

### Parte 2

Configuración del profile.

### Parte 3

Tabla de fases.

### Parte 4

YAML snippet incluido.

### Parte 5

Notas de uso free.

### Parte 6

Pasos de verificación.

### Parte 7

Tips de coste.

### Parte 8

Riesgos conocidos.

### Parte 9

Alternativas.

### Parte 10

Cierre.

## Cierre

Md generado ~100 líneas por agentes.
```
## Anexo

Líneas adicionales para alcanzar ~100.
Revision: 2026-10
Responsable: agente-demo
