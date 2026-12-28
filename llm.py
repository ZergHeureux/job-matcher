"""Run Claude through headless Claude Code (`claude -p`) so calls bill to the Claude subscription, not the API.

Auth: CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`) in .env or the environment.
"""
import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

from pydantic import BaseModel, ValidationError


class LLMError(Exception):
    pass


def claude_bin() -> str:
    if os.getenv("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    found = shutil.which("claude")
    if not found:
        raise LLMError("Claude Code CLI not found: npm install -g @anthropic-ai/claude-code")
    # On Windows `claude` is a .cmd wrapper; cmd.exe would mangle long JSON arguments, so call the exe it wraps.
    exe = Path(found).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe"
    return str(exe) if found.lower().endswith(".cmd") and exe.exists() else found


def _payload(out: dict):
    if out.get("structured_output") is not None:
        return out["structured_output"]
    text = (out.get("result") or "").strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(text)


async def ask(system: str, prompt: str, schema: type[BaseModel], model: str, effort: str, timeout: int = 300):
    """One stateless, tool-less Claude call; returns a validated `schema` instance or raises LLMError."""
    # Empty cwd: no CLAUDE.md or project settings get loaded. Windows can still lock it after a kill: not fatal.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sys_file = Path(tmp) / "system.md"
        sys_file.write_text(system, encoding="utf-8")
        proc = await asyncio.create_subprocess_exec(
            claude_bin(), "-p", "--output-format", "json",
            "--json-schema", json.dumps(schema.model_json_schema()),
            "--system-prompt-file", str(sys_file), "--model", model, "--effort", effort,
            "--tools", "", "--strict-mcp-config", "--no-session-persistence",
            cwd=tmp, env={k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"},  # bill the subscription
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(prompt.encode("utf-8")), timeout)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise LLMError(f"claude timed out after {timeout}s")
    try:
        res = json.loads(out)
    except json.JSONDecodeError:
        raise LLMError(f"claude exit {proc.returncode}: {(err or out).decode(errors='replace')[:500]}")
    if res.get("is_error") or proc.returncode:
        raise LLMError(f"claude error ({res.get('subtype')}): {str(res.get('result'))[:500]}")
    try:
        return schema.model_validate(_payload(res))
    except (json.JSONDecodeError, ValidationError) as e:
        raise LLMError(f"bad JSON from claude: {e}") from e
