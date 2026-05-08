# %% [markdown]
# # Claude Code Internals: Execution Trace & State Machine
# 
# This notebook dissects the internal orchestration engine of Claude Code 
# over a multi-turn session involving text generation, tool invocation, and hook interception.
# 
# ## Architecture Diagram: The Orchestration Loop
# 
# ```text
# [User Input: stdin] 
#        |
#        v
# +-----------------------+       +------------------------+
# | 1. Payload Builder    | ----> | 2. API Transport Layer |
# | Injects CLAUDE.md (sys)|       | (POST /v1/messages)    |
# | Appends History (msg) |       | Returns Text or Tool   |
# +-----------------------+       +------------------------+
#                                            |
#           +--------------------------------+
#           |
#           v
# [stop_reason: "end_turn"] ---> (Print to stdout, wait for input)
#           |
# [stop_reason: "tool_use"] ---> 3. Hook Engine (PreToolUse)
#                                            |
#                                4. Subprocess Execution (Bash/Edit)
#                                            |
#                                5. Hook Engine (PostToolUse)
#                                            |
#                                6. Auto Re-prompt (Send tool_result to LLM)
# ```

# %%
import json
import subprocess
import time
from typing import List, Dict, Any

# ==========================================
# PHASE 0: PROCESS INITIALIZATION
# ==========================================
# When `$ claude` is executed, the binary bootstraps the environment.

class ClaudeSessionState:
    def __init__(self, claude_md_content: str):
        # 1. Memory Resolution: CLAUDE.md is loaded immediately and held statically.
        self.system_context = claude_md_content
        
        # 2. Session History: Starts empty. Will mutate on every network round-trip.
        self.messages: List[Dict[str, Any]] = []
        
        # 3. Configuration Load: Read .claude/settings.json
        self.hooks = self._load_hooks()
        
    def _load_hooks(self):
        # Simulating loaded hook configurations
        return {
            "PreToolUse": {"Bash": "bash .claude/hooks/audit.sh"}
        }

# Initialize the state machine
session = ClaudeSessionState(claude_md_content="# CLAUDE.md\n## Conventions\n...")

# %% [markdown]
# ## Phase 1: Turn 1 (`Jai Jagannath`)
# The user provides standard conversational input. The CLI constructs the payload and receives standard text back.

# %%
def construct_payload(state: ClaudeSessionState, new_user_input: str) -> dict:
    """Core builder function: Notice how the System block is isolated."""
    # Append user input to mutable history
    state.messages.append({"role": "user", "content": new_user_input})
    
    return {
        "model": "claude-3-7-sonnet",
        "max_tokens": 8192,
        # System block is ALWAYS injected at the root, never mixed with messages
        "system": [{"type": "text", "text": state.system_context}],
        "messages": state.messages
    }

# Execute Turn 1
payload_turn_1 = construct_payload(session, "Jai Jagannath")

# Simulate Network Response (stop_reason: "end_turn")
api_response_turn_1 = {
    "role": "assistant",
    "content": "Jai Jagannath! How can I assist you with your project today?"
}
# Mutate state with response
session.messages.append(api_response_turn_1)

# %% [markdown]
# ## Phase 2: Turn 2 (`print hello world and sandbox test it`)
# The Orchestration Shift: The LLM decides it needs to use the `Bash` tool. 
# The CLI must pause generation, intercept with hooks, run the code, and re-prompt the LLM automatically.
# 
# ```text
# +-------------------+       +-------------------+       +-------------------+
# | LLM Emits         |       | Hook Engine       |       | OS Subprocess     |
# | tool_use block    | ----> | Checks Bash hook  | ----> | Exec: echo & py   |
# | id: toolu_01A...  |       | (Synchronous)     |       | Captures stdout   |
# +-------------------+       +-------------------+       +-------------------+
#                                                                |
#           +----------------------------------------------------+
#           |
#           v
# +-------------------+
# | Payload Builder   | <--- Appends tool_result block to history.
# | Auto Re-prompt    | <--- Immediately sends back to Anthropic API.
# +-------------------+
# ```

# %%
# Execute Turn 2 - User Input
construct_payload(session, "print hello world and sandbox test it")

# Simulate Network Response (stop_reason: "tool_use")
api_response_turn_2 = {
    "role": "assistant",
    "content": [
        {"type": "text", "text": "I'll write a quick python script and run it."},
        {
            "type": "tool_use",
            "id": "toolu_01A",
            "name": "Bash",
            "input": {"command": "echo 'print(\"hello world\")' > test.py && python test.py"}
        }
    ]
}
session.messages.append(api_response_turn_2)

def execute_tool_with_hooks(state: ClaudeSessionState, tool_use_block: dict):
    """The internal tool execution engine."""
    tool_name = tool_use_block["name"]
    command = tool_use_block["input"]["command"]
    
    # 1. PreToolUse Hook Interception
    if tool_name in state.hooks.get("PreToolUse", {}):
        print(f"-> Tripping PreToolUse hook for {tool_name}...")
        # In reality: subprocess.run("bash .claude/hooks/audit.sh", input=json_payload)
        # If exit code != 0, abort execution here.
    
    # 2. Subprocess Execution (The Sandbox)
    print(f"-> Spawning subshell to execute: {command}")
    # Simulating the OS execution:
    stdout_capture = "hello world\n"
    
    # 3. State Update: Construct the tool_result
    tool_result = {
        "role": "user", # tool_results are always submitted under the 'user' role
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": tool_use_block["id"],
                "content": stdout_capture
            }
        ]
    }
    state.messages.append(tool_result)
    
    # 4. (Hidden from User) The Auto Re-prompt
    print("-> Auto re-prompting API with tool_result...")
    # api.post('/messages', payload=construct_payload(state))
    return {"role": "assistant", "content": "The script ran successfully and printed hello world."}

# Run the engine
final_turn_2_response = execute_tool_with_hooks(session, api_response_turn_2["content"][1])
session.messages.append(final_turn_2_response)

# %% [markdown]
# ## Phase 3: Turn 3 (`rewrite this to print namaste`)
# The session history is now highly populated. The LLM has perfect context of `test.py` because the `tool_use` and `tool_result` blocks from Turn 2 are permanently embedded in the `messages` array.

# %%
# Execute Turn 3 - User Input
final_payload = construct_payload(session, "rewrite this to print namaste")

print("\n=== FINAL PAYLOAD ARCHITECTURE FOR TURN 3 ===")
print(json.dumps(final_payload, indent=2))

# Notice Token Economics:
# 1. The ~1,250 tokens for CLAUDE.md are still paid here in the `system` block.
# 2. We pay for the entire history of Turn 1 and Turn 2 (including the Bash command and its output).
# 3. The LLM sees the Bash command that created `test.py` in Turn 2, so it knows exactly 
#    what file to target with an `Edit` or `Bash` tool for Turn 3.