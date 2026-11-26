import re
from collections.abc import Iterable


def clean_lines(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for value in values:
        line = re.sub(r"\s+", " ", value).strip()
        if line and line.lower() not in seen:
            seen.add(line.lower())
            result.append(line)
    return result


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def compact_content(parts: Iterable[str], max_tokens: int) -> str:
    budget = max_tokens * 4
    output: list[str] = []
    used = 0
    for part in clean_lines(parts):
        if used + len(part) > budget:
            remaining = budget - used
            if remaining > 80:
                output.append(part[:remaining])
            break
        output.append(part)
        used += len(part)
    return "\n".join(output)
