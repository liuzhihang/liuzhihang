#!/usr/bin/env bash
set -euo pipefail

message=$1
shift
git add -- "$@"
if git diff --cached --quiet; then exit 0; fi
git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -m "$message"
auth=$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 | tr -d '\r\n')
echo "::add-mask::$auth"
git -c "http.extraHeader=AUTHORIZATION: basic $auth" push origin "HEAD:$GITHUB_REF"
