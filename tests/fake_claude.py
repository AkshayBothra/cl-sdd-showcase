"""Test helper: a fake `claude -p` session. Behaviour chosen by FAKE_CLAUDE_MODE.

Emits the same JSON fields the real CLI does (is_error, result, total_cost_usd,
duration_ms, session_id, num_turns, subtype) plus a diagnostic echo of its argv/env.
"""
import json
import os
import sys
import time

mode = os.environ.get("FAKE_CLAUDE_MODE", "ok")
prompt = sys.stdin.read()

if mode == "sleep":
    time.sleep(60)

base = {
    "type": "result",
    "is_error": False,
    "subtype": "success",
    "result": f"done:{len(prompt)}",
    "total_cost_usd": 0.42,
    "duration_ms": 1234,
    "session_id": "sess-1",
    "num_turns": 7,
}
if mode == "usage_limit":
    base.update(is_error=True, subtype="success",
                result="Claude AI usage limit reached|1700000000", num_turns=1)
elif mode == "api_5xx":
    base.update(is_error=True, subtype="success", num_turns=1,
                result="API Error: 529 {\"type\":\"error\",\"error\":{\"type\":\"overloaded_error\"}}")
elif mode == "auth_fail":
    base.update(is_error=True, subtype="success", num_turns=1,
                result="OAuth token has expired. Please run /login")
elif mode == "ok_prose":
    base.update(result="I handled the usage limit reached case and the API Error: 503 path.")
elif mode == "budget":
    base.update(is_error=True, subtype="error_max_budget_usd", result="", num_turns=9)

base["diag"] = {
    "argv": sys.argv[1:],
    "cwd": os.getcwd(),
    "claude_env_keys": sorted(k for k in os.environ if k.upper().startswith("CLAUDE")),
    "config_dir": os.environ.get("CLAUDE_CONFIG_DIR"),
    "anthropic_keys": sorted(k for k in os.environ if k.upper().startswith("ANTHROPIC")),
    "has_api_key": any(k.upper() == "ANTHROPIC_API_KEY" for k in os.environ),
    "has_clsdd_token": "CLSDD_CLAUDE_TOKEN" in os.environ,
    "oauth_token_present": bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")),
    "path": os.environ.get("PATH", ""),
    "path0": os.environ.get("PATH", "").split(os.pathsep)[0],
}
print(json.dumps(base))
