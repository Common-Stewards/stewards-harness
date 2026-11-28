#!/usr/bin/env bash
# Adapted from Illyism/seo-skills (`seo/domain-migration/scripts/verify-redirects.sh`), MIT License.
# Modified 2026 by Common Stewards: curl option-injection guard (`--`), HTTP/HTTPS protocol restriction,
# request timeout, and strict CSV parsing.
# Usage: bash scripts/verify-redirects.sh seo/redirect-map.csv
# Checks: first hop is 301/308, Location equals mapped URL, <= max hops, final status 200.
# Set HTTP_MAX_HOPS=2 only on hosts that force HTTP->HTTPS before app redirects run.
set -uo pipefail
MAP="${1:-seo/redirect-map.csv}"
HTTP_MAX_HOPS="${HTTP_MAX_HOPS:-1}"
pass=0
fail=0

if [[ ! -f "$MAP" ]]; then
  echo "Missing redirect map: $MAP" >&2
  exit 2
fi

check() {
  local old="$1" new="$2" max="${3:-1}" code loc hops final landed
  if [[ "$old" != http://* && "$old" != https://* ]]; then
    fail=$((fail + 1))
    echo "FAIL $old  invalid scheme (only http:// and https:// allowed)"
    return
  fi
  read -r code loc < <(curl -s --proto '=http,https' --proto-redir '=http,https' --max-time 15 -o /dev/null -w '%{http_code} %{redirect_url}\n' -- "$old")
  read -r hops final landed < <(curl -sL --proto '=http,https' --proto-redir '=http,https' --max-time 15 -o /dev/null -w '%{num_redirects} %{http_code} %{url_effective}\n' -- "$old")
  if [[ "$hops" =~ ^[0-9]+$ && "$code" =~ ^30[18]$ && ( "$loc" == "$new" || "$max" != "1" ) && "$landed" == "$new" && "$hops" -le "$max" && "$final" == "200" ]]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    echo "FAIL $old  code=$code hops=$hops final=$final"
    echo "     got:      ${landed:-$loc}"
    echo "     expected: $new"
  fi
}

while IFS=, read -r old new _rest || [[ -n "${old:-}" ]]; do
  old="${old%$'\r'}"
  new="${new%$'\r'}"
  [[ -z "$old" || "$old" == "old_url" || "$old" == \#* ]] && continue
  check "$old" "$new"
  [[ "$old" == https://* ]] && check "http://${old#https://}" "$new" "$HTTP_MAX_HOPS"
done < "$MAP"

echo "$pass passed, $fail failed"
[[ "$fail" -eq 0 ]]
