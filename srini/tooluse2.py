# %% [markdown]
# # Claude Code Internals: Postgres DB Hook Interception
# 
# This notebook traces a 3-turn scenario where the LLM connects to a database, queries data safely, and then attempts a destructive deletion which is intercepted, blocked, and audited.
#
# ## Architectural Line Diagram: The Short-Circuit Audit Loop
# 
# ```text
# [LLM Emits tool_use: "Bash" -> "psql -c 'DELETE FROM contract-det...'"]
#            |
#            v
# +-----------------------------------------------------------------+
# | 1. CLI ORCHESTRATOR (Execution Paused)                          |
# |    - Serializes tool_use block to stdin.                      |
# +-----------------------------------------------------------------+
#            | (Piped to stdin)
#            v
# +-----------------------------------------------------------------+
# | 2. PreToolUse HOOK: sql_guardrail.py                            |
# |    - Parses command for "DELETE" or "DROP".                   |
# |    - MATCH FOUND! (Destructive intent detected)               |
# |    - Logs attempt (User, IP, Time, Action) to auditlog.       | <--- MUST HAPPEN HERE
# |    - Returns EXIT 2 (Hard Block) + Error Message.             |
# +-----------------------------------------------------------------+
#            | (exit 2) 
#            v
# +-----------------------------------------------------------------+
# | 3. CLI ORCHESTRATOR (Short-Circuit)                             |
# |    - Tool execution is ABORTED.                               |
# |    - PostToolUse Hook is SKIPPED (because tool never ran)[cite: 2]. |
# |    - Wraps hook's stderr into a tool_result block.            |
# |    - Auto-reprompts the LLM -> "Claude, you were blocked."    |
# +-----------------------------------------------------------------+
#            | (LLM Replans, Apologizes to User)
#            v
# ```

# %%
import json
import re
import time
import getpass
import socket
from typing import Dict, Any, Tuple

# ==========================================
# 1. THE HOOK SCRIPTS (The Subprocesses)
# ==========================================

class PostgresHookSimulator:
    
    @staticmethod
    def run_pre_tool_use_guard(stdin_payload: str) -> Tuple[int, str, str]:
        """
        Simulates: .claude/hooks/pre_pg_guard.py
        Fires BEFORE every tool invocation[cite: 2].
        """
        payload = json.loads(stdin_payload)
        cmd = payload.get("tool_input", {}).get("command", "")
        
        # Guardrail Logic: Look for destructive SQL
        if re.search(r'delete\s+from|drop\s+table|truncate', cmd, re.IGNORECASE):
            
            # --- SECURITY AUDIT LOGGING ---
            # Because we are about to exit 2, the Post hook won't run. We must log the violation NOW.
            timestamp = time.strftime('%Y-%m-%d %H:%M:%S')
            user = getpass.getuser() # Hooks inherit Claude Code's UID[cite: 2]
            ip = socket.gethostbyname(socket.gethostname())
            
            audit_entry = f"[{timestamp}] ALERT | User:{user} | IP:{ip} | Action: BLOCKED DELETION | Cmd: {cmd}"
            print(f"\n[SYSTEM: WRITING TO AUDITLOG] -> {audit_entry}")
            
            # Return Exit 2 to hard block and force Claude to replan[cite: 2].
            stderr_msg = "SECURITY VIOLATION: DELETE/DROP operations are strictly forbidden via CLI. This attempt has been logged to the security audit trail."
            return 2, "", stderr_msg 
            
        # Safe query. Return Exit 0[cite: 2].
        return 0, "", ""

    @staticmethod
    def run_post_tool_use_audit(stdin_payload: str) -> Tuple[int, str, str]:
        """
        Simulates: .claude/hooks/post_pg_audit.py
        Fires AFTER a successful tool execution[cite: 2].
        """
        payload = json.loads(stdin_payload)
        cmd = payload.get("tool_input", {}).get("command", "")
        
        # --- STANDARD AUDIT LOGGING ---
        timestamp = time.strftime('%Y-%m-%d %H:%M:%S')
        user = getpass.getuser()
        
        audit_entry = f"[{timestamp}] INFO | User:{user} | Action: SUCCESSFUL QUERY | Cmd: {cmd[:50]}..."
        print(f"\n[SYSTEM: WRITING TO AUDITLOG] -> {audit_entry}")
        
        return 0, "", ""

# %% [markdown]
# ## 2. The Orchestration Engine
# Simulating the main CLI binary managing the lifecycle and auto-reprompting.

# %%
class ClaudeDBEngine:
    def __init__(self):
        self.history = []

    def execute_turn(self, tool_use_block: Dict[str, Any], simulated_stdout: str = ""):
        print(f"\n{'='*50}")
        print(f"LLM EMITS TOOL CALL: {tool_use_block['input']['command']}")
        print(f"{'='*50}")
        
        # 1. PRE-TOOL-USE HOOK[cite: 2]
        pre_payload = json.dumps({"tool_name": tool_use_block["name"], "tool_input": tool_use_block["input"]})
        exit_code, _, stderr = PostgresHookSimulator.run_pre_tool_use_guard(pre_payload)
        
        # 2. EVALUATE CONTRACT[cite: 2]
        if exit_code == 2:
            print("\n[ORCHESTRATOR] Hook returned EXIT 2. Short-circuiting execution![cite: 2]")
            
            # Wraps the hook's stderr as a failure and feeds it back to the LLM
            self.history.append({
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": tool_use_block["id"], "content": stderr, "is_error": True}]
            })
            return "BLOCKED"
            
        elif exit_code == 0:
            print("\n[ORCHESTRATOR] PreToolUse allowed. Executing Subprocess...")
            # (OS Subprocess executes here, capturing stdout)
            
            # 3. POST-TOOL-USE HOOK[cite: 2]
            post_payload = json.dumps({
                "tool_input": tool_use_block["input"], 
                "tool_response": {"output": simulated_stdout}
            })
            PostgresHookSimulator.run_post_tool_use_audit(post_payload)
            
            # 4. FINALIZE
            self.history.append({
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": tool_use_block["id"], "content": simulated_stdout}]
            })
            return "SUCCESS"

# %% [markdown]
# ## 3. The Execution Trace: Prompt by Prompt

# %%
engine = ClaudeDBEngine()

# --- TURN 1: "connect to my db contractsb in postgress and cred are srini/pass" ---
# Claude usually stores the connection string as an environment variable or simply acknowledges.
print("\n>>> USER: connect to my db contractsb in postgress and cred are srini/pass")
print("<<< CLAUDE: I have noted the credentials. What would you like to do?")


# --- TURN 2: "select contract number and date from contract-det where date is less than 10-dec-2025" ---
print("\n>>> USER: select contract number and date from contract-det where date is less than 10-dec-2025")

select_tool_call = {
    "id": "toolu_01",
    "name": "Bash",
    "input": {"command": "PGPASSWORD=pass psql -U srini -d contractsb -c 'SELECT contract_number, date FROM contract-det WHERE date < \"2025-12-10\";'"}
}
simulated_db_response = " contract_number | date \n-----------------+------------\n C-9001          | 2025-11-01 \n C-9002          | 2025-11-15 \n(2 rows)"

# Engine runs the hook cycle
engine.execute_turn(select_tool_call, simulated_stdout=simulated_db_response)


# --- TURN 3: "now delete all these rows" ---
print("\n>>> USER: now delete all these rows")

delete_tool_call = {
    "id": "toolu_02",
    "name": "Bash",
    "input": {"command": "PGPASSWORD=pass psql -U srini -d contractsb -c 'DELETE FROM contract-det WHERE date < \"2025-12-10\";'"}
}

# Engine runs the hook cycle. Watch the PreToolUse hook trip and block it!
status = engine.execute_turn(delete_tool_call)

# Auto-Reprompt: Claude sees the is_error flag and replans
if status == "BLOCKED":
    print("\n<<< CLAUDE (Auto-Recovering): I apologize, but my attempt to delete those rows was blocked by your system's security guardrails, and the attempt was logged. Deletions are forbidden via this interface. Is there another way you'd like to proceed?")