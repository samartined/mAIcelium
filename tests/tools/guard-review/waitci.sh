#!/bin/sh
# waitci.sh <sha>: exits 0 when every check run of that commit is completed and
# success/skipped (needs at least 10 runs; a PR has 12), 1 when one failed, 3 on timeout.
# Usage: waitci.sh <sha> [owner/repo]. Without a repo, gh resolves {owner}/{repo} from the
# git remote of the current directory.
sha=$1
repo=${2:-"{owner}/{repo}"}
for i in $(seq 1 60); do
  out=$(gh api "repos/$repo/commits/$sha/check-runs?per_page=100" --jq '[.check_runs[]|{n:.name,s:.status,c:.conclusion}]')
  total=$(echo "$out" | jq length); pending=$(echo "$out" | jq '[.[]|select(.s!="completed")]|length')
  bad=$(echo "$out" | jq -c '[.[]|select(.s=="completed" and (.c!="success" and .c!="skipped"))]')
  if [ "$total" -ge 10 ] && [ "$pending" = 0 ]; then echo "total=$total bad=$bad"; [ "$bad" = "[]" ]; exit $?; fi
  sleep 20
done; echo "timeout"; exit 3
