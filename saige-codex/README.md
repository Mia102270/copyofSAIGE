Here is a Template

```text
Here are two skills you should use.
name: progressive-task-decomposition (conditionally passed to sub-agents)
name: progressive-message-fetching (always passed to sub-agents)

Here's a simple task:

I need help analyzing disk usage on my user home directory. Please:

1. **Write a Python script** in current workspace that scans my user home directory: and lists all folders larger than 2GB, sorted by size.

2. **Run the script** and generate a report of the results.

3. **Based on the report**, recommend which large folders are safe to clean (temp files, cache, old updates, etc.) and estimate how much space I could recover.

Keep the script safe—no automatic deletions, just reporting. Provide clear recommendations in the `result.txt`.
```