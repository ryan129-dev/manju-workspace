"""The prompt submitted for a storyboard generation.

The workbench no longer prepends a fixed style or appends a ratio sentence:
the authored prompt is submitted exactly as written.
"""


def submitted_prompt(kind, prompt, ratio="16:9"):
    return prompt.strip()
