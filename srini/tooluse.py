# %% [markdown]
# # Claude Code Internals: Core Execution & Failure Recovery Trace
# 
# This document outlines the raw state machine of Claude Code. We are ignoring hooks and external tools to look at the exact bytes and decisions flowing through the engine across a specific 4-turn sequence:
# 1. "Jai Jagannath" (Text Generation)
# 2. "write a python program called hello-world.py" (File System Mutation)
# 3. "please run it for me" (Subprocess Execution)
# 4. "add this to my github repo" (Subprocess Failure & LLM Recovery)
# 
# ## Architectural Line Diagram: The Core Loop
# 
# ```text
#                        +---------------------------------------+
#                        | 1. PAYLOAD BUILDER                    |
#                        | - Injects CLAUDE.md into 'system'     |
#  [User stdin] -------->| - Appends user text to 'messages'     |
#                        +---------------------------------------+
#                                          | (JSON POST)
#                                          v
#                        +---------------------------------------+
#                        | 2. LLM INFERENCE (Anthropic API)      |
#                        +---------------------------------------+
#                                          | (JSON Response)
#                                          v
#                        +---------------------------------------+
#                        | 3. ROUTER                             |
#                        +---------------------------------------+
#                          /                                \
#       [stop_reason: "end_turn"]                [stop_reason: "tool_use"]
#                 /                                         \
#  +-------------------------+                 +-------------------------+
#  | 4a. PRINT TO STDOUT     |                 | 4b. TOOL ENGINE         |
#  | (Wait for next prompt)  |                 | - Parse JSON Schema     |
#  +-------------------------+                 | - Execute (Bash/Write)  |
#                                              | - Capture stdout/stderr |
#                                              +-------------------------+
#                                                           |
#                                              +-------------------------+
#                                              | 5. AUTO RE-PROMPT       |
#                                              | - Wrap in 'tool_result' |
#                                              | - Push to history       |
#                                              | - Loop back to Step 1   |
#                                              +-------------------------+
# ```

# %%
import json
from typing import List, Dict, Any

class CoreClaudeEngine:
    """Simulates the pure internal state without hooks or MCP."""
    def __init__(self):
        # The immutable system context injected at every turn[cite: 2]
        self.system_context = "# CLAUDE.md\nProject: Sandbox" 
        # The mutable session history that grows with every turn
        self.messages: List[Dict[str, Any]] = []

engine = CoreClaudeEngine()

def print_payload(title: str, payload: dict):
    """Helper to visualize the exact JSON sent to the Anthropic API."""
    print(f"\n{'='*15} {title} {'='*15}")
    print(json.dumps(payload, indent=2))

# %% [markdown]
# ## Turn 1: "Jai Jagannath"
# **Action:** Pure conversational text generation.
# **Engine State:** The engine initializes. It reads `CLAUDE.md` and isolates it in the `system` array[cite: 2]. The user prompt goes into `messages`.

# %%
# 1. Payload Construction
engine.messages.append({"role": "user", "content": "Jai Jagannath"})

payload_turn_1 = {
    "system": [{"type": "text", "text": engine.system_context}],
    "messages": list(engine.messages) # Copy for simulation
}
print_payload("API Payload: Turn 1", payload_turn_1)

# 2. Simulated API Response (stop_reason: "end_turn")
api_resp_1 = {
    "role": "assistant",
    "content": "Jai Jagannath! How can I help you build today?"
}
engine.messages.append(api_resp_1)

# %% [markdown]
# ## Turn 2: "write a python program called hello-world.py"
# **Action:** Tool execution (File creation).
# **Engine State:** The LLM realizes it needs to manipulate the filesystem. It emits a `tool_use` block using the `Write` tool.
# *Architectural Note:* The `Write` tool is an atomic operation. It creates directories if needed and does a full replacement—never a partial edit[cite: 2].

# %%
engine.messages.append({"role": "user", "content": "write a python program called hello-world.py"})

# Simulated API Response (stop_reason: "tool_use")
api_resp_2 = {
    "role": "assistant",
    "content": [
        {"type": "text", "text": "I will create that file for you now."},
        {
            "type": "tool_use",
            "id": "toolu_write_01",
            "name": "Write",
            "input": {
                "file_path": "hello-world.py",
                "content": "print('Hello, World!')"
            }
        }
    ]
}
engine.messages.append(api_resp_2)

# 3. Tool Engine Execution
# The engine intercepts 'toolu_write_01', writes to disk atomically, and constructs the result.
tool_result_2 = {
    "role": "user", # tool_results are ALWAYS appended as the 'user' role
    "content": [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_write_01",
            "content": "File written successfully."
        }
    ]
}
engine.messages.append(tool_result_2)

# Note: In reality, the CLI instantly auto-reprompts the API here with the tool_result 
# so the LLM can acknowledge the write. We'll simulate the LLM's acknowledgement.
engine.messages.append({"role": "assistant", "content": "The file hello-world.py has been created."})

# %% [markdown]
# ## Turn 3: "please run it for me"
# **Action:** Subprocess execution.
# **Engine State:** The LLM uses the `Bash` tool. The engine spawns a subshell, executes the command, and captures `stdout`.
# *Architectural Note:* The `Bash` tool maintains state per-session, meaning PWD (present working directory) persists across calls[cite: 2].

# %%
engine.messages.append({"role": "user", "content": "please run it for me"})

# Simulated API Response (stop_reason: "tool_use")
api_resp_3 = {
    "role": "assistant",
    "content": [
        {
            "type": "tool_use",
            "id": "toolu_bash_02",
            "name": "Bash",
            "input": {"command": "python hello-world.py"}
        }
    ]
}
engine.messages.append(api_resp_3)

# 3. Tool Engine Execution (Subprocess)
# Engine does: subprocess.run("python hello-world.py", shell=True, capture_output=True)
captured_stdout = "Hello, World!\n"

tool_result_3 = {
    "role": "user",
    "content": [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_bash_02",
            "content": captured_stdout
        }
    ]
}
engine.messages.append(tool_result_3)
engine.messages.append({"role": "assistant", "content": f"The script output:\n{captured_stdout}"})

# %% [markdown]
# ## Turn 4: "now please create add this to my github repo" (THE FAILURE CASE)
# **Action:** Subprocess failure and LLM self-correction.
# **Engine State:** The LLM attempts to use the `gh` (GitHub) CLI via the `Bash` tool. However, the software is missing. 
# 
# **What exactly happens architecturally?**
# 1. The OS subprocess throws an error (exit code 127).
# 2. The Claude Tool Engine does *not* crash. It captures `stderr`.
# 3. It sets `is_error: true` in the `tool_result` JSON block.
# 4. It auto-reprompts the Anthropic API.
# 5. The LLM reads the error, realizes its plan failed, and generates a fallback text response to the user.

# %%
engine.messages.append({"role": "user", "content": "now please create add this to my github repo"})

# 1. LLM attempts to use the GitHub CLI
api_resp_4 = {
    "role": "assistant",
    "content": [
        {
            "type": "tool_use",
            "id": "toolu_bash_03",
            "name": "Bash",
            "input": {"command": "gh repo create my-sandbox --public --source=. --remote=origin"}
        }
    ]
}
engine.messages.append(api_resp_4)

# 2. Tool Engine Execution (Subprocess FAILURE)
# Engine does: result = subprocess.run("gh repo...", shell=True, capture_output=True)
# result.returncode == 127
captured_stderr = "bash: gh: command not found\n"

# 3. Constructing the Error Result
tool_error_result = {
    "role": "user",
    "content": [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_bash_03",
            "content": captured_stderr,
            "is_error": True  # <-- CRITICAL ARCHITECTURAL FLAG
        }
    ]
}
engine.messages.append(tool_error_result)

print_payload("API Payload: Auto-Reprompt After Failure", {
    "system": [{"type": "text", "text": engine.system_context}],
    "messages": engine.messages[-3:] # Showing just the recent context
})

# 4. LLM Self-Correction
# The API receives the payload, sees "is_error: true" and the "command not found" string.
# It abandons the `gh` tool and responds to the user.
api_recovery_resp = {
    "role": "assistant",
    "content": "It looks like the GitHub CLI (`gh`) is not installed on your system. We can either initialize a standard git repository and push it using standard git commands if you have an existing empty repo, or you will need to install the GitHub CLI first. How would you like to proceed?"
}
engine.messages.append(api_recovery_resp)

print("\n=== FINAL TERMINAL OUTPUT TO USER ===")
print(api_recovery_resp["content"])