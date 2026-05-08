def planner(user_input):
    tasks = []

    if "campaign" in user_input.lower():
        tasks = [
            "Analyze product",
            "Identify target audience",
            "Select marketing channels",
            "Generate ad content"
        ]
    elif "website" in user_input.lower():
        tasks = [
            "Design layout",
            "Create frontend",
            "Setup backend",
            "Deploy website"
        ]
    else:
        tasks = ["Understand requirement", "Generate basic solution"]

    return tasks