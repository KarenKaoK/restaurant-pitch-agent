"""T065: data-access boundary (constitution V, research R13)."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).parents[2] / "src" / "pitch_agent"
ALLOWED_TO_IMPORT_EVALUATION = {"cli.py"}  # the entry point for both `card` and `eval` (plan.md)


def modules():
    return sorted(PACKAGE.rglob("*.py"))


def tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def module_name(path):
    parts = path.relative_to(PACKAGE.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imported_names(path):
    package = module_name(path) if path.name == "__init__.py" else module_name(path).rpartition(".")[0]
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                base = f"{parent}.{base}" if base else parent
            yield base
            yield from (f"{base}.{alias.name}" for alias in node.names)


def is_evaluation(name):
    return name == "pitch_agent.evaluation" or name.startswith("pitch_agent.evaluation.")


def test_agent_modules_do_not_import_the_evaluation_package():
    offenders = [
        module_name(path) for path in modules()
        if "evaluation" not in path.relative_to(PACKAGE).parts
        and path.name not in ALLOWED_TO_IMPORT_EVALUATION
        and any(map(is_evaluation, imported_names(path)))
    ]
    assert offenders == []


def raw_path_lines(path):
    """Lines that build a path through a ``raw`` folder: ``"data/raw/..."`` or ``... / "raw"``."""
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            parts = node.value.replace("\\", "/").split("/")
            if len(parts) > 1 and "raw" in parts:
                yield node.lineno
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if any(isinstance(side, ast.Constant) and side.value == "raw" for side in (node.left, node.right)):
                yield node.lineno


def test_no_code_opens_the_raw_data_folder():
    offenders = [f"{module_name(path)}:{line}" for path in modules() for line in raw_path_lines(path)]
    assert offenders == []
