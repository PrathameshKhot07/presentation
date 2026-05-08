def count_tokens(text: str) -> int:
    """
    Mock token counter. In a real scenario, you would use a library like 'tiktoken' 
    or the specific tokenizer for your model. Here we use word count as a rough approximation.
    """
    return len(text.split())

def sliding_window_compaction(history: list[dict], max_tokens: int) -> list[dict]:
    """
    Keeps the last K tokens from the conversation history array,
    but always preserves the system prompt(s).
    """
    if not history:
        return []

    # 1. Separate system prompts from the rest of the conversation
    system_prompts = [msg for msg in history if msg.get("role") == "system"]
    other_messages = [msg for msg in history if msg.get("role") != "system"]

    # 2. Calculate tokens used by system prompts
    system_tokens = sum(count_tokens(msg.get("content", "")) for msg in system_prompts)

    # 3. Check if system prompts alone take up the entire window
    if system_tokens >= max_tokens:
        # Rule says "always preserves the system prompt"
        return system_prompts

    remaining_tokens = max_tokens - system_tokens
    
    # 4. Traverse other messages from newest to oldest
    retained_messages = []
    current_tokens = 0

    for msg in reversed(other_messages):
        msg_tokens = count_tokens(msg.get("content", ""))
        
        if current_tokens + msg_tokens <= remaining_tokens:
            # We have room for this whole message, insert at the beginning to maintain chronological order
            retained_messages.insert(0, msg)
            current_tokens += msg_tokens
        else:
            # Stop including older messages once we hit the token limit
            break

    # 5. Return the preserved system prompts followed by the retained recent messages
    return system_prompts + retained_messages

if __name__ == "__main__":
    # Example usage / Test Data
    sample_history = [
        {"role": "system", "content": "You are a helpful AI assistant. Always be concise."}, # 9 tokens
        {"role": "user", "content": "Hi, can you help me with a python script?"}, # 9 tokens
        {"role": "assistant", "content": "Of course! What do you need the script to do?"}, # 10 tokens
        {"role": "user", "content": "I need a sliding window algorithm for token compaction."}, # 9 tokens
        {"role": "assistant", "content": "Sure, here is how you can implement a sliding window compaction. You need to keep track of max tokens."}, # 19 tokens
        {"role": "user", "content": "Great, thanks!"} # 2 tokens
    ]

    print("--- Original History (Total ~58 tokens) ---")
    for m in sample_history:
        print(f"[{m['role'].upper()}] ({count_tokens(m['content'])} tokens): {m['content']}")
        
    print("\n=======================================================\n")
        
    print("--- Compaction with Max 40 tokens ---")
    # Should keep System (9) + user(2) + assistant(19) + user(9) = 39 tokens
    compacted_40 = sliding_window_compaction(sample_history, max_tokens=40)
    for m in compacted_40:
        print(f"[{m['role'].upper()}] ({count_tokens(m['content'])} tokens): {m['content']}")
        
    print("\n=======================================================\n")

    print("--- Compaction with Max 20 tokens ---")
    # Should keep System (9) + user(2) = 11 tokens. Next one (assistant: 19 tokens) won't fit!
    compacted_20 = sliding_window_compaction(sample_history, max_tokens=20)
    for m in compacted_20:
        print(f"[{m['role'].upper()}] ({count_tokens(m['content'])} tokens): {m['content']}")
