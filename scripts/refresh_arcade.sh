#!/usr/bin/env bash
set -euo pipefail

# Never overwrite the previous images with a partially generated pair.
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/assets"

npm ci --ignore-scripts --no-audit --no-fund --prefix scripts
cli=./scripts/node_modules/.bin/pacman-contribution-graph
"$cli" --platform github --username liuzhihang --game pacman --gameTheme github --output "$stage/assets/profile-arcade-light.svg"
"$cli" --platform github --username liuzhihang --game pacman --gameTheme github-dark --output "$stage/assets/profile-arcade-dark.svg"
python3 scripts/refresh_profile.py --arcade-fallbacks --output "$stage"

# Both themes and both stills have now passed the converter's XML checks.
# The workflow publishes these four paths only if this entire step succeeds.
cp "$stage"/assets/profile-arcade-{light,dark}.svg "$stage"/assets/profile-arcade-still-{light,dark}.svg assets/
