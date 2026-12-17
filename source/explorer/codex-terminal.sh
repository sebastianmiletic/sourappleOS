#!/bin/sh
# Keep the signed-in account and use HTTPS streaming on the handheld.
console=/mnt/mmc/MUOS/theme/sourapple/explorer/codex-console.py
if [ "${1-}" = --line ] || { [ "$#" -eq 0 ] && [ ! -t 0 ]; }; then
    exec /usr/bin/python3 "$console"
fi
if [ "$#" -eq 0 ]; then
    /usr/bin/python3 "$console" --check-network || exit 1
    set -- --no-daemon \
        -c 'tui.alternate_screen="always"' \
        -c 'tui.animations=false' \
        -c 'check_for_update_on_startup=false' \
        -c 'tui.status_line=["model-with-reasoning","current-dir"]'
fi
export SHELL=/bin/bash SOURAPPLE_CODEX=1
exec /usr/bin/codex \
    -c 'sandbox_mode="danger-full-access"' \
    -c 'approval_policy="never"' \
    -c 'model_provider="sourapple_http"' \
    -c 'model_providers.sourapple_http={name="OpenAI",base_url="https://chatgpt.com/backend-api/codex",wire_api="responses",requires_openai_auth=true,supports_websockets=false,request_max_retries=1,stream_max_retries=1}' \
    "$@"
