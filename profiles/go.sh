# Perfil: Go. Copiado a harness.config.sh por el instalador.
HARNESS_LANGUAGE="go"
HARNESS_SRC_DIR="."
HARNESS_TESTS_DIR="."
HARNESS_PROJECT_ROOT=""
HARNESS_TEST_CMD="go test ./..."
HARNESS_TEST_VERBOSE_CMD="go test -v ./..."
# Un test en el loop: en Go la unidad es el PAQUETE (directorio del archivo).
HARNESS_TEST_ONE_CMD='go test "./$(dirname {file})"'
HARNESS_TEST_FILE_PATTERNS="{dir}/{name}_test.go"
# Mutacion: gremlins via el runner del kit (jaula de memoria con guard-mem.sh,
# workers que decide el gate de recursos, rechazo de tags de integracion).
# Instalar: go install github.com/go-gremlins/gremlins/cmd/gremlins@v0.6.0 (Go >= 1.25)
HARNESS_MUTATION_CMD='bash "$HARNESS_KIT_DIR/tools/gremlins-runner.sh"'
HARNESS_MUTATION_THRESHOLD="100"
HARNESS_BUILD_CMD="go build ./..."
HARNESS_LINT_CMD="go vet ./..."
HARNESS_RUNTIME_CHECK="go version"
# Knobs del runner de mutacion (defaults entre parentesis; descomentar para cambiar):
#   HARNESS_GREMLINS_WORKERS=2            # workers de gremlins (los pisa HARNESS_EFFECTIVE_WORKERS)
#   HARNESS_GREMLINS_TIMEOUT_COEF=30      # timeout-coefficient (con cgo/DB subilo)
#   HARNESS_GREMLINS_TAGS=""              # build tags; los de integracion se rechazan (exit 64)
#   HARNESS_GREMLINS_MEMMAX=6G            # techo de RAM; cae a HARNESS_MUTATION_MEM_MAX; "off" desactiva
#   HARNESS_GO_TEST_P=2                   # `-p` de go test por mutante
#   HARNESS_MUTATION_HEAVY_TAGS="integracion integration e2e"
#   HARNESS_MUTATION_ALLOW_INTEGRATION=1  # permite tags pesados, con workers=1 y -p=1
#   HARNESS_GREMLINS_BIN=""               # ruta al binario si no esta en PATH/GOBIN
# Mutacion solo con pruebas unitarias: en Go se logra con build tags y lo aplica
# gremlins-runner (tags pesados => exit 64 salvo HARNESS_MUTATION_ALLOW_INTEGRATION=1;
# ver docs/mutation-testing.md). No hace falta un knob extra.
