def executor(task):
    if "analyze" in task.lower():
        return "Product analysis completed"

    elif "audience" in task.lower():
        return "Target audience identified"

    elif "channels" in task.lower():
        return "Best channels: Instagram, YouTube"

    elif "content" in task.lower():
        return "Generated ad copy and creatives"

    elif "design" in task.lower():
        return "Website layout designed"

    else:
        return f"Executed task: {task}"