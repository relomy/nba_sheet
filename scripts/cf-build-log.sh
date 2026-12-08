#!/bin/sh
# Print the Cloudflare Workers Builds log for one build.
# Usage: scripts/cf-build-log.sh <check-run-or-dashboard-url>
#        CLOUDFLARE_ACCOUNT_ID=<id> scripts/cf-build-log.sh <build-uuid>
# The read-only token comes from the macOS keychain; see docs/deploy-dashboard.md.
set -eu

service=${CF_BUILDS_KEYCHAIN_SERVICE:-cloudflare-workers-builds-read}
account=${CF_BUILDS_KEYCHAIN_ACCOUNT:-nba_sheet}

[ $# -eq 1 ] || { echo "usage: $0 <check-run-url|build-uuid>" >&2; exit 2; }

token=$(security find-generic-password -s "$service" -a "$account" -w 2>/dev/null) || token=
if [ -z "$token" ]; then
    cat >&2 <<MSG
No Cloudflare token in the keychain (service '$service', account '$account').
Create an API token with the account permission "Workers CI Read" (read-only),
then store it (the command prompts for the value):
  security add-generic-password -s $service -a $account -w
MSG
    exit 1
fi

case $1 in
    */builds/*)
        build=${1##*/builds/}
        build=${build%%[/?#]*}
        acct=${1#*dash.cloudflare.com/}
        acct=${acct%%/*}
        ;;
    *)
        build=$1
        acct=${CLOUDFLARE_ACCOUNT_ID:-}
        ;;
esac
[ -n "$acct" ] || { echo "Set CLOUDFLARE_ACCOUNT_ID or pass a dashboard/check-run URL." >&2; exit 2; }

base="https://api.cloudflare.com/client/v4/accounts/$acct/builds/builds/$build/logs"
cursor=
while :; do
    url=$base
    [ -z "$cursor" ] || url="$base?cursor=$cursor"
    # The token goes in a curl config on stdin so it never appears in argv.
    resp=$(printf 'header = "Authorization: Bearer %s"\n' "$token" |
        curl -sS --fail-with-body -K - "$url") || {
        echo "Cloudflare API request failed: $resp" >&2
        exit 1
    }
    printf '%s\n' "$resp" | jq -r '.result.lines[]? | (if type == "array" then join(" ") else tostring end)'
    [ "$(printf '%s' "$resp" | jq -r '.result.truncated // false')" = true ] || break
    next=$(printf '%s' "$resp" | jq -r '.result.cursor // empty')
    [ -n "$next" ] && [ "$next" != "$cursor" ] || break
    cursor=$next
done
