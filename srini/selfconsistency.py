import google.generativeai as genai
import re
from collections import Counter
import os

# 1. Configure the API
# Make sure to set your API key as an environment variable: 
# export GEMINI_API_KEY="your-key-here"
genai.configure(api_key=os.environ["GEMINI_API_KEY"])

# Initialize the model (using a standard text model)
model = genai.GenerativeModel('gemini-1.5-flash')

def get_self_consistent_answer(question: str, num_paths: int = 5) -> tuple:
    """
    Generates multiple reasoning paths and returns the majority vote answer.
    """
    
    # The Few-Shot Chain of Thought Prompt
    base_prompt = f"""You are a logical problem solver. Think step-by-step to solve the following problems. Always conclude your final answer
      in the format: "Therefore, the answer is [final number]".

Q: A baker has 150 flour sacks. He uses 20 sacks on Monday and twice as many on Tuesday. On Wednesday, he buys 50 more sacks. How many sacks does he have left?
A: The baker starts with 150 sacks. 
Monday: Uses 20 sacks. 150 - 20 = 130 sacks left.
Tuesday: Uses twice as many as Monday, which is 20 * 2 = 40 sacks. 130 - 40 = 90 sacks left.
Wednesday: Buys 50 sacks. 90 + 50 = 140 sacks.
Therefore, the answer is 140.

Q: Roger has 5 tennis balls. He buys 2 more cans of tennis balls. Each can has 3 tennis balls. How many tennis balls does he have now?
A: Roger starts with 5 balls. 
2 cans of 3 tennis balls each is 2 * 3 = 6 balls. 
5 + 6 = 11 tennis balls.
Therefore, the answer is 11.

Q: {question}
A: """

    extracted_answers = []
    reasoning_paths = []

    print(f"Generating {num_paths} reasoning paths...\n")

    for i in range(num_paths):
        # Temperature must be > 0.0 to get diverse reasoning paths
        # 0.7 is a good sweet spot for self-consistency
        response = model.generate_content(
            base_prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.7, 
            )
        )
        
        path_text = response.text
        reasoning_paths.append(path_text)
        
        # Extract the final number using Regex based on our trigger phrase
        # This looks for "Therefore, the answer is " followed by numbers
        match = re.search(r"Therefore, the answer is\s*([0-9,\.]+)", path_text, re.IGNORECASE)
        
        if match:
            # Clean up commas (e.g., 1,000 -> 1000)
            clean_number = match.group(1).replace(",", "")
            extracted_answers.append(clean_number)
            print(f"Path {i+1} answer: {clean_number}")
        else:
            print(f"Path {i+1} answer: [Failed to extract]")

    # Perform Majority Voting
    if extracted_answers:
        vote_counts = Counter(extracted_answers)
        most_common_answer, votes = vote_counts.most_common(1)[0]
        
        print("\n--- Voting Results ---")
        for ans, count in vote_counts.items():
            print(f"Answer '{ans}': {count} vote(s)")
            
        print(f"\n✅ Final Self-Consistent Answer: {most_common_answer} (with {votes}/{num_paths} votes)")
        return most_common_answer, reasoning_paths
    else:
        print("\n❌ Could not extract any valid answers to vote on.")
        return None, reasoning_paths

# --- Run the Execution ---
if __name__ == "__main__":
    target_question = "A train travels 60 miles per hour for 2.5 hours, then speeds up to 80 miles per hour for another 1.5 hours. What is the total distance traveled?"
    
    final_answer, paths = get_self_consistent_answer(target_question, num_paths=5)