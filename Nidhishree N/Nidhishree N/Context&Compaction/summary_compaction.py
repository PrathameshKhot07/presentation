def mock_summarizer_llm(messages: list[dict]) -> str:
    """
    Mock function to simulate calling an LLM to summarize a list of messages.
    In a real scenario, you would make an API call (e.g., to Gemini or OpenAI)
    passing these messages with a prompt like: "Summarize the following conversation..."
    """
    if not messages:
        return ""
    
    # Extract topics/roles just to make the mock summary look somewhat relevant
    topics = []
    for msg in messages:
        if "capital" in msg.get("content", "").lower():
            topics.append("geography")
        elif "wrote" in msg.get("content", "").lower():
            topics.append("literature")
            
    topics_str = ", ".join(set(topics)) if topics else "various topics"
    return f"[Mock LLM Summary] The user and assistant discussed {topics_str}. The assistant answered questions accurately."

def summary_compaction(history: list[dict], keep_last_n_turns: int = 2) -> list[dict]:
    """
    Compresses old turns by calling a summarizer LLM, injects the summary as context,
    and discards the original old turns.
    
    :param history: The full conversation history array.
    :param keep_last_n_turns: Number of recent messages (turns) to retain as raw text.
    """
    if not history:
        return []

    # 1. Preserve System Prompts (they shouldn't be summarized away)
    system_prompts = [msg for msg in history if msg.get("role") == "system"]
    other_messages = [msg for msg in history if msg.get("role") != "system"]

    # If the history is short, no need to compact
    if len(other_messages) <= keep_last_n_turns:
        return history

    # 2. Identify old turns to summarize vs recent turns to keep raw
    old_turns = other_messages[:-keep_last_n_turns]
    recent_turns = other_messages[-keep_last_n_turns:]

    # 3. Call the summarizer LLM on the old turns
    summary_text = mock_summarizer_llm(old_turns)
    
    # 4. Inject the summary as a new system/context message
    summary_message = {
        "role": "system",
        "content": f"--- Summary of previous conversation ---\n{summary_text}\n----------------------------------------"
    }

    # 5. Return the compacted history: Original Systems + New Summary + Recent Turns
    compacted_history = system_prompts + [summary_message] + recent_turns
    
    return compacted_history

if __name__ == "__main__":
    # Example usage / Test Data
    sample_history = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Hi, what is the capital of France?"},
        {"role": "assistant", "content": "The capital of France is Paris."},
        {"role": "user", "content": "What about Japan?"},
        {"role": "assistant", "content": "The capital of Japan is Tokyo."},
        {"role": "user", "content": "Who wrote Hamlet?"},
        {"role": "assistant", "content": "William Shakespeare wrote Hamlet."},
        {"role": "user", "content": "Thanks for all the help!"},
        {"role": "assistant", "content": "You're very welcome!"}
    ]

    print("--- Original History ---")
    for m in sample_history:
        print(f"[{m['role'].upper()}]: {m['content']}")
        
    print("\n=======================================================\n")
        
    # We want to keep the last 2 messages (the "Thanks" and "You're welcome")
    # and summarize everything before that.
    print("--- Compaction (Keeping last 2 raw messages) ---")
    compacted = summary_compaction(sample_history, keep_last_n_turns=2)
    
    for m in compacted:
        print(f"[{m['role'].upper()}]: {m['content']}")
