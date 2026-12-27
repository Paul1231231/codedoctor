from __future__ import annotations

import ast

BLOCKED_CALLS = {"eval", "exec", "__import__"}
BLOCKED_MODULES = {"subprocess", "socket", "urllib", "requests", "http"}


def validate_patch(
    original_files: dict[str, str],
    patched_files: dict[str, str],
) -> str | None:
    """Return an error string if the patch is invalid or unsafe, else None."""
    if not patched_files:
        return "Patch proposal contained no modified files."

    for path, code in patched_files.items():
        if path not in original_files:
            return f"Patch attempted to modify unknown file: {path}"

        try:
            tree = ast.parse(code, filename=path)
        except SyntaxError as exc:
            return f"SyntaxError in {path} line {exc.lineno}: {exc.msg}"

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in BLOCKED_CALLS:
                    return f"Blocked call '{node.func.id}' detected in {path}"
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    if root_mod in BLOCKED_MODULES:
                        return f"Blocked import '{root_mod}' detected in {path}"
            if isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".")[0]
                if root_mod in BLOCKED_MODULES:
                    return f"Blocked import '{root_mod}' detected in {path}"

    return None
