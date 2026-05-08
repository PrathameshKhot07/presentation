def count_tokens(text: str) -> int:
    """Mock token counter using word count."""
    return len(text.split())

def heuristic_importance_score(msg: dict, position_index: int, total_messages: int) -> float:
    """
    Mock importance scorer.
    In a real system, you might ask an LLM to score relevance 1-10, 
    or use a smaller embedding model to check similarity against the latest user query.
    """
    content = msg.get("content", "")
    
    score = 0.0
    
    # 1. Recency bias: newer messages are generally more relevant
    # position_index: 0 is oldest, total_messages-1 is newest
    recency_ratio = position_index / max(1, total_messages)
    score += recency_ratio * 5.0  # Up to 5 points for being recent
    
    # 2. Length heuristic: very short messages ("ok", "thanks") are less important
    words = len(content.split())
    if words < 4:
        score -= 2.0
    elif words > 20:
        score += 2.0
        
    # 3. Keyword heuristic: technical terms or critical words
    content_lower = content.lower()
    important_keywords = ["error", "fix", "important", "bug", "code", "implement"]
    if any(kw in content_lower for kw in important_keywords):
        score += 4.0
        
    return score

def importance_scored_compaction(history: list[dict], max_context_tokens: int, top_k: int = 4) -> list[dict]:
    """
    Compacts the conversation by keeping only the top-K most important messages
    when the context size exceeds 80% of the maximum capacity.
    """
    if not history:
        return []

    # 1. Always preserve system prompts
    system_prompts = [msg for msg in history if msg.get("role") == "system"]
    other_messages = [msg for msg in history if msg.get("role") != "system"]

    # Calculate total current tokens
    total_tokens = sum(count_tokens(m.get("content", "")) for m in history)
    
    threshold = max_context_tokens * 0.8
    print(f"  [Debug] Total tokens: {total_tokens}, 80% Threshold: {threshold}")

    # 2. Check if we exceed 80% of context capacity
    if total_tokens <= threshold:
        print("  [Debug] Context under 80% threshold. No compaction needed.")
        return history

    print("  [Debug] Context exceeds 80% threshold. Triggering importance-scored compaction...")

    # 3. Score each non-system message
    scored_messages = []
    total_other = len(other_messages)
    
    for i, msg in enumerate(other_messages):
        score = heuristic_importance_score(msg, i, total_other)
        
        # We store the original index so we can re-sort them chronologically later!
        scored_messages.append({
            "message": msg,
            "score": score,
            "original_index": i
        })

    # 4. Sort by importance score (Descending)
    scored_messages.sort(key=lambda x: x["score"], reverse=True)

    # 5. Keep Top-K important messages
    top_k_scored = scored_messages[:top_k]
    
    print("  [Debug] Selected top messages by score:")
    for item in top_k_scored:
        print(f"    - Score {item['score']:.1f}: {item['message']['content'][:40]}...")

    # 6. Re-sort the kept messages back into chronological order
    top_k_scored.sort(key=lambda x: x["original_index"])
    retained_messages = [item["message"] for item in top_k_scored]

    # 7. Return compacted history
    return system_prompts + retained_messages

if __name__ == "__main__":
    # Example usage / Test Data
    sample_history = [
        {"role": "system", "content": "You are an expert AI."},
        {"role": "user", "content": "Hello!"}, # Short, old -> low score
        {"role": "assistant", "content": "Hi there! How can I help you today?"}, # Average score
        {"role": "user", "content": "I have a bug in my code. It throws a ValueError."}, # Has keywords, medium recency -> high score
        {"role": "assistant", "content": "Let's fix that error. Please share the code block."}, # Has keywords -> high score
        {"role": "user", "content": "Here is the code: [pretend this is a long code block that takes up space]"}, 
        {"role": "assistant", "content": "I see the problem. You need to cast the string to an int."},
        {"role": "user", "content": "Got it, thanks!"}, # Short, recent -> medium/low score
        {"role": "assistant", "content": "You're welcome! Let me know if you need anything else."},
        {"role": "user", "content": "Actually, how do I implement error handling for that?"} # Recent, keywords -> highest score
    ]

    print("--- Original History ---")
    for m in sample_history:
        print(f"[{m['role'].upper()}]: {m['content']}")
        
    print("\n=======================================================\n")
        
    # Assume max_context_tokens is 50. 80% is 40. 
    # The token count of the above is ~80 tokens, which > 40.
    # So it will trigger compaction and keep the top 4 most important messages.
    print("--- Compaction (Max 50 tokens, keeping Top-4 important messages) ---")
    compacted = importance_scored_compaction(sample_history, max_context_tokens=50, top_k=4)
    
    print("\n--- Resulting Compacted History ---")
    for m in compacted:
        print(f"[{m['role'].upper()}]: {m['content']}")
        
    print("\n=======================================================\n")
    print("--- Compaction (Max 1000 tokens - Should bypass compaction) ---")
    compacted_no_trigger = importance_scored_compaction(sample_history, max_context_tokens=1000, top_k=4)
