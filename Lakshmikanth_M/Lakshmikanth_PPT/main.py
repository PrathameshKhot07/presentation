from planner import planner
from executor import executor
from reviewer import reviewer

def dynamic_multi_agent_system():
    user_input = input("\nEnter your task: ")

    print("\n[Planner]")
    plan = planner(user_input)

    for i, step in enumerate(plan, 1):
        print(f"{i}. {step}")

    print("\n[Executor]")
    results = []
    for step in plan:
        output = executor(step)
        print(f"{step} → {output}")
        results.append(output)

    print("\n[Reviewer]")
    review = reviewer(results)
    print("Review:", review)

    print("\n[Final Output]")
    for res in results:
        print("-", res)

if __name__ == "__main__":
    dynamic_multi_agent_system()