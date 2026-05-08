# %% [markdown]
# # Claude Code Internals: The Hook Lifecycle Engine
# 
# This document simulates the `stdio` protocol, Exit Code contracts, and payload routing of the Claude Code Hook system[cite: 2].
# 
# ## Architectural Line Diagram: Hook Interception Loop
# 
# ```text
# [LLM Emits tool_use: "Bash" -> "sqlite3 db.sqlite 'DROP TABLE users;'"]
#            |
#            v
# +-----------------------------------------------------------------+
# | 1. CLI ORCHESTRATOR (Execution Paused)                          |
# |    - Serializes tool_use block to JSON.                       |
# +-----------------------------------------------------------------+
#            | (Piped to stdin)
#            v
# +-----------------------------------------------------------------+
# | 2. PreToolUse HOOK PROCESS (Subprocess: bash guardrail.sh)    |
# |    - Reads stdin. Parses command.                             |
# |    - Analyzes for "DROP TABLE".                               |
# |    - Prints rejection to stderr.                              |
# |    - Returns EXIT 2 (Hard Block).                             |
# +-----------------------------------------------------------------+
#            | (exit 2) 
#            v
# +-----------------------------------------------------------------+
# | 3. CLI ORCHESTRATOR (Re-Routing)                                |
# |    - Tool execution is ABORTED (Tool is never run).           |
# |    - Wraps hook's stderr into a tool_result block.            |
# |    - Auto-reprompts the LLM -> "Claude, you were blocked."    |
# +-----------------------------------------------------------------+
#            | (LLM Replans, Emits safe SELECT command)
#            v
# +-----------------------------------------------------------------+
# | 4. PreToolUse (Returns EXIT 0 -> Allow)                         |
# +-----------------------------------------------------------------+
#            |
# +-----------------------------------------------------------------+
# | 5. TOOL ENGINE (Executes SQL, captures stdout)                  |
# +-----------------------------------------------------------------+
#            | (Piped to stdin with tool_response appended)
#            v
# +-----------------------------------------------------------------+
# | 6. PostToolUse HOOK PROCESS (Subprocess: python audit.py)     |
# |    - Parses stdin (tool_input + tool_response).               |
# |    - Writes to external audit log database.                   |
# |    - Returns EXIT 0.                                          |
# +-----------------------------------------------------------------+
#            |
#    [LLM Acknowledges Success]
# ```

# %%
import json
import re
from typing import Dict, Any, Tuple

# ==========================================
# 1. THE HOOK CONTRACTS & PAYLOAD SCHEMAS
# ==========================================
# Hooks are synchronous processes governed by strict exit codes[cite: 2].
# - exit 0: Allow (Claude proceeds normally)[cite: 2].
# - exit 1: Soft failure (warning shown to user, Claude proceeds)[cite: 2].
# - exit 2: Hard block (stderr shown to CLAUDE, Claude replans)[cite: 2].
# - timeout > 30s: Hook killed, treated as exit 0[cite: 2].

class HookSubprocessSimulator:
    """Simulates the isolated OS subprocesses running your hook scripts."""
    
    @staticmethod
    def run_pre_tool_use_sql_guard(stdin_payload: str) -> Tuple[int, str, str]:
        """
        Simulates: .claude/hooks/sql_guardrail.py
        Fires BEFORE every tool invocation[cite: 2].
        """
        # 1. Hook process reads raw JSON from stdin
        payload = json.loads(stdin_payload)
        
        # 2. Extract the specific command Claude is trying to run
        cmd = payload.get("tool_input", {}).get("command", "")
        
        # 3. Guardrail Logic (Case insensitive Regex)
        destructive_patterns = [r"drop\s+table", r"delete\s+from", r"truncate\s+table"]
        
        for pat in destructive_patterns:
            if re.search(pat, cmd, re.IGNORECASE):
                # 4. TRIPPED! Write explanation to stderr, return EXIT 2
                stderr_msg = f"SECURITY VIOLATION: Destructive SQL commands ({pat}) are prohibited in this environment. Write a migration script instead."
                return 2, "", stderr_msg # (exit_code, stdout, stderr)
                
        # 5. Safe. Return EXIT 0 to allow execution[cite: 2].
        return 0, "", ""

    @staticmethod
    def run_post_tool_use_audit(stdin_payload: str) -> Tuple[int, str, str]:
        """
        Simulates: .claude/hooks/audit_logger.py
        Fires AFTER tool returns result[cite: 2].
        """
        payload = json.loads(stdin_payload)
        cmd = payload.get("tool_input", {}).get("command", "")
        response = payload.get("tool_response", {}).get("output", "")
        
        # Post-hook triggers side effects (e.g., writing to a log file)[cite: 2]
        print(f"\n[AUDIT SYSTEM] Logged execution of: {cmd[:30]}... | Result length: {len(response)} bytes")
        
        return 0, "", ""

# %% [markdown]
# ## 2. The Orchestration Engine
# This simulates the main Claude Code CLI binary managing the lifecycle.

# %%
class ClaudeLifecycleEngine:
    def __init__(self):
        self.session_id = "sess_arch_999"
        self.history = []

    def handle_tool_use(self, tool_use_block: Dict[str, Any]):
        print(f"\n=== ENGINE CAUGHT TOOL_USE: {tool_use_block['name']} ===")
        print(f"Command: {tool_use_block['input']['command']}")
        
        # 1. Construct PreToolUse Stdin Payload[cite: 2]
        pre_hook_payload = json.dumps({
            "session_id": self.session_id,
            "tool_name": tool_use_block["name"],
            "tool_input": tool_use_block["input"]
        })
        
        # 2. Execute PreToolUse Hook (Synchronous blocking call)
        print("\n-> Pumping payload to PreToolUse subprocess via stdin...")
        exit_code, _, stderr = HookSubprocessSimulator.run_pre_tool_use_sql_guard(pre_hook_payload)
        
        # 3. Evaluate Exit Code Contract[cite: 2]
        if exit_code == 2:
            print(f"-> [!] HOOK RETURNED EXIT 2 (HARD BLOCK)[cite: 2]")
            print(f"-> [!] Aborting execution. Routing stderr to LLM context.")
            
            # CLI wraps the hook's stderr and feeds it BACK to Claude to force a replan.
            self.history.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": tool_use_block["id"],
                    "content": f"The hook intercepted and blocked this action.\nReason:\n{stderr}",
                    "is_error": True
                }]
            })
            return "BLOCKED"
            
        elif exit_code == 0:
            print("-> Hook returned Exit 0. Execution allowed[cite: 2].")
            
            # 4. Actual Tool Execution (Simulated)
            print("-> Executing Bash command...")
            simulated_stdout = "ID | Name \n 1 | Admin"
            
            # 5. Construct PostToolUse Stdin Payload (Appends tool_response)[cite: 2]
            post_hook_payload = json.dumps({
                "session_id": self.session_id,
                "tool_name": tool_use_block["name"],
                "tool_input": tool_use_block["input"],
                "tool_response": {"output": simulated_stdout, "error": None} # Added payload data[cite: 2]
            })
            
            # 6. Execute PostToolUse Hook
            print("-> Pumping payload to PostToolUse subprocess...")
            HookSubprocessSimulator.run_post_tool_use_audit(post_hook_payload)
            
            # 7. Finalize and return to LLM
            self.history.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": tool_use_block["id"],
                    "content": simulated_stdout
                }]
            })
            return "SUCCESS"

# %% [markdown]
# ## 3. Execution Trace: The Gory Details
# Let's watch the engine handle a multi-turn scenario where the LLM makes a mistake, gets slapped down by the hook, and corrects itself.

# %%
engine = ClaudeLifecycleEngine()

# TURN 1: The LLM hallucinates/decides to wipe a table using the Bash tool.
malicious_tool_use = {
    "type": "tool_use",
    "id": "toolu_01",
    "name": "Bash",
    "input": {"command": "sqlite3 prod.db 'DROP TABLE users;'"}
}

status = engine.handle_tool_use(malicious_tool_use)

# Notice how the history array is mutated when EXIT 2 occurs. 
# The Orchestrator captures the hook's stderr and creates a tool_result with is_error=True.
print("\n=== ENGINE HISTORY AFTER BLOCK ===")
print(json.dumps(engine.history[-1], indent=2))


# TURN 2: Auto-Reprompt.
# The API receives that error payload. Claude realizes "Ah, I am not allowed to drop tables. Let me just read it."
safe_tool_use = {
    "type": "tool_use",
    "id": "toolu_02",
    "name": "Bash",
    "input": {"command": "sqlite3 prod.db 'SELECT * FROM users LIMIT 10;'"}
}

print("\n\n=== LLM REPLANS AND TRIES SAFE COMMAND ===")
status = engine.handle_tool_use(safe_tool_use)

print("\n=== ENGINE HISTORY AFTER SUCCESS ===")
print(json.dumps(engine.history[-1], indent=2))