# Perfil: GENÉRICO. Se copia cuando no se detecta un stack conocido.
# Rellena los TODO a mano o deja que el agente harness_bootstrap lo haga.
HARNESS_LANGUAGE="TODO"
HARNESS_SRC_DIR="src"
HARNESS_TESTS_DIR="tests"
HARNESS_PROJECT_ROOT=""
HARNESS_TEST_CMD="TODO: comando que corre los tests (exit 0 = verde)"
HARNESS_TEST_VERBOSE_CMD="TODO: comando de tests en modo verboso"
# Test único en el loop ({file} = ruta del test). Vacío = cae a la suite.
HARNESS_TEST_ONE_CMD=""
HARNESS_TEST_FILE_PATTERNS=""
HARNESS_MUTATION_CMD="TODO: herramienta de mutación de tu lenguaje"
HARNESS_MUTATION_THRESHOLD="100"
HARNESS_BUILD_CMD=""
HARNESS_LINT_CMD=""
HARNESS_RUNTIME_CHECK="TODO: comando barato que prueba el toolchain (p. ej. 'java -version')"
# Mutacion solo con pruebas unitarias (default del arnes; docs/mutation-testing.md):
# selector de pruebas con el que se mide la mutacion. Vacio = suite completa.
HARNESS_MUTATION_TEST_GLOB=""   # p. ej. "src/**/*.reglas.test.ts"
