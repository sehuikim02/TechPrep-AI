"""
TechPrep-AI DB MCP Python Stdio Client Verification Script
==========================================================
공식 MCP Python SDK(`mcp.ClientSession` + `stdio_client`)로
`backend/db_mcp_server.py`를 실제 Stdio JSON-RPC 프로토콜로 구동·호출하고,
정상 응답 데이터 및 `logs/mcp_calls.log`의 'MCP 경유' 호출 로그 증가를 검증합니다.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SERVER_SCRIPT = PROJECT_ROOT / "backend" / "db_mcp_server.py"
DEFAULT_LOG_PATH = PROJECT_ROOT / "logs" / "mcp_calls.log"


def _count_log_lines(log_path: Path) -> int:
    if not log_path.exists():
        return 0
    return len(log_path.read_text(encoding="utf-8").splitlines())


def _extract_tool_json(call_result) -> dict:
    chunks = []
    for item in getattr(call_result, "content", []) or []:
        text = getattr(item, "text", None)
        if text:
            chunks.append(text)
    raw = "\n".join(chunks).strip()
    if not raw:
        raise RuntimeError(f"Empty MCP tool response: {call_result}")
    return json.loads(raw)


async def run_verification() -> int:
    log_path = Path(os.environ.get("MCP_CALLS_LOG_PATH", str(DEFAULT_LOG_PATH)))
    before_count = _count_log_lines(log_path)

    server_env = dict(os.environ)
    server_env["DB_READONLY"] = "true"
    server_env["SQLITE_DB_PATH"] = server_env.get("SQLITE_DB_PATH", str(PROJECT_ROOT / "data" / "app.db"))
    server_env["MCP_CALLS_LOG_PATH"] = str(log_path)

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-u", str(SERVER_SCRIPT)],
        env=server_env,
    )

    print(f"🔌 Connecting to DB MCP Server via Stdio: {SERVER_SCRIPT}")
    print(f"📝 Audit Log Path: {log_path} (lines before={before_count})")

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            tools_res = await session.list_tools()
            tool_names = [t.name for t in tools_res.tools]
            print(f"🧰 Discovered MCP Tools ({len(tool_names)}): {tool_names}")

            # 1. get_db_status
            res_status = _extract_tool_json(await session.call_tool("get_db_status", {}))
            assert res_status.get("readonly_mode") is True
            print(
                f"✅ [1/3] get_db_status -> engine={res_status.get('engine')}, "
                f"tables={len(res_status.get('tables', []))}"
            )

            # 2. analyze_login_failure_rules
            res_rules = _extract_tool_json(
                await session.call_tool(
                    "analyze_login_failure_rules",
                    {"lookback_days": 30, "burst_window_minutes": 15},
                )
            )
            assert res_rules.get("status") == "success"
            rule_summary = res_rules.get("summary", {})
            print(
                f"✅ [2/3] analyze_login_failure_rules -> attempts={rule_summary.get('total_login_attempts')}, "
                f"failures={rule_summary.get('total_failures')}, "
                f"bursts={rule_summary.get('detected_burst_count')}, "
                f"rules={len(res_rules.get('recommended_alert_rules', []))}"
            )

            # 3. extract_bookmarked_expiring_topics
            res_topics = _extract_tool_json(
                await session.call_tool(
                    "extract_bookmarked_expiring_topics",
                    {"retention_days": 30, "expiring_soon_days": 7, "top_n": 10},
                )
            )
            assert res_topics.get("status") == "success"
            topic_summary = res_topics.get("summary", {})
            print(
                f"✅ [3/3] extract_bookmarked_expiring_topics -> bookmarks={topic_summary.get('total_bookmarks')}, "
                f"expired_protected={topic_summary.get('expired_protected_count')}, "
                f"cleanup_candidates={topic_summary.get('unbookmarked_cleanup_candidate_count')}"
            )

    after_lines = log_path.read_text(encoding="utf-8").splitlines() if log_path.exists() else []
    after_count = len(after_lines)
    added_lines = after_lines[before_count:]

    print(f"\n📄 Log Line Count: {before_count} -> {after_count} (+{len(added_lines)} lines)")
    assert len(added_lines) == 3, f"Expected 3 new MCP log lines, got {len(added_lines)}"
    for line in added_lines:
        assert "MCP 경유" in line, f"'MCP 경유' missing in log line: {line}"
        print(f"   {line}")

    print("\n🎉 MCP Stdio direct client call & mcp_calls.log verification PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_verification()))
