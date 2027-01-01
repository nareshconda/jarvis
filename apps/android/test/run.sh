#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
out="$(mktemp -d)"; trap 'rm -rf "$out"' EXIT
javac -encoding UTF-8 -d "$out" ../app/src/io/github/nareshconda/jarvis/HandRules.java HandRulesTest.java
java -cp "$out" io.github.nareshconda.jarvis.HandRulesTest
