# gsd.py

from collections import defaultdict, deque

# TASK GRAPH
tasks = {
    "T1": [],
    "T2": ["T1"],
    "T3": ["T1"],
    "T4": ["T2", "T3"]
}

# BUILD GRAPH
graph = defaultdict(list)
in_degree = defaultdict(int)

for task, deps in tasks.items():
    for d in deps:
        graph[d].append(task)
        in_degree[task] += 1

# TOPOLOGICAL SORT (Execution Order)
queue = deque([t for t in tasks if in_degree[t] == 0])

execution_order = []

while queue:
    current = queue.popleft()
    execution_order.append(current)

    for neighbor in graph[current]:
        in_degree[neighbor] -= 1
        if in_degree[neighbor] == 0:
            queue.append(neighbor)

print("Execution Order:", execution_order)