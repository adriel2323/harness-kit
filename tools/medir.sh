#!/usr/bin/env bash
# medir.sh ETIQUETA -- CMD…  Mide una corrida: contenedores Docker creados, MB escritos al disco físico
# (todo el sistema: tiene ruido de otros procesos) y segundos; con `go test -v`, cuenta PASS y SKIP.
# Usado en R3.2 (docs/plan-recursos-integrado.md). Correlo SIEMPRE dentro del turno, por ej.:
#   harness-heavy submit --class suite --each 1 2 3 -- bash <kit>/tools/medir.sh base-{} -- go test -v -count=1 -tags integracion ./...
set -u
et=$1; shift; [ "$1" = "--" ] && shift
dev=$(lsblk -sno NAME,TYPE "$(findmnt -no SOURCE /)" | awk '$2=="disk"{gsub(/[^a-zA-Z0-9]/,"",$1);print $1}' | head -1)
sec(){ awk -v d="$dev" '$3==d{print $10}' /proc/diskstats; }
ev=$(mktemp); docker events --filter type=container --filter event=create --format '{{.Actor.Attributes.image}}' > "$ev" & EP=$!
sleep 0.5; s0=$(sec); t0=$(date +%s.%N)
"$@" > "$ev.out" 2>&1; rc=$?
t1=$(date +%s.%N); s1=$(sec); sleep 0.5; kill $EP 2>/dev/null
printf '[medir] %s rc=%s contenedores=%s escritos_MB=%s seg=%.1f\n' "$et" "$rc" "$(wc -l < "$ev")" "$(( (s1-s0)*512/1048576 ))" "$(echo "$t1-$t0" | bc)"
echo "[medir] $et por_imagen: $(sort "$ev" | uniq -c | awk '{printf "%s×%s ",$1,$2}')"
echo "[medir] $et pass=$(grep -c -- '--- PASS' "$ev.out") skip=$(grep -c -- '--- SKIP' "$ev.out")"; grep -E "^(FAIL|--- FAIL)" "$ev.out" | head -5; rm -f "$ev" "$ev.out"; exit $rc
