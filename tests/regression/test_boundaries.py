"""T065: data-access boundary (constitution V, research R13)."""

import ast

import pytest
from pathlib import Path

PACKAGE = Path(__file__).parents[2] / "src" / "pitch_agent"
# Relative to PACKAGE: the entry point for both `card` and `eval` (plan.md), and the evaluation package.
ALLOWED_FILE = Path("cli.py")
EVALUATION_DIR = Path("evaluation")
PATH_CALLS = {"Path", "PurePath", "PosixPath", "WindowsPath", "joinpath", "join"}
IMPORT_CALLS = {"import_module", "__import__"}


def modules():
    return sorted(PACKAGE.rglob("*.py"))


def module_name(relative: Path) -> str:
    parts = ("pitch_agent", *relative.with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imported_names(relative: Path, source: str):
    name = module_name(relative)
    package = name if relative.name == "__init__.py" else name.rpartition(".")[0]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                base = f"{parent}.{base}" if base else parent
            yield base
            yield from (f"{base}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Call) and _call_name(node) in IMPORT_CALLS and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                yield first.value


def may_use_evaluation(relative: Path) -> bool:
    """The entry point and the evaluation package may use the evaluation package and data/eval/."""
    return relative == ALLOWED_FILE or relative.parts[:1] == EVALUATION_DIR.parts


def imports_evaluation(relative: Path, source: str) -> bool:
    """True if a module that is not allowed to imports pitch_agent.evaluation."""
    if may_use_evaluation(relative):
        return False
    return any(n == "pitch_agent.evaluation" or n.startswith("pitch_agent.evaluation.")
               for n in imported_names(relative, source))


def _is_folder(node, folder: str) -> bool:
    return isinstance(node, ast.Constant) and node.value == folder


def _call_name(node: ast.Call) -> str:
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")


def _docstrings(tree) -> set[int]:
    """IDs of the docstring constants of the module, classes and functions (prose, not paths)."""
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str)
    }


def path_lines(source: str, folder: str):
    """Lines that build a path through ``folder``: ``"data/<folder>/..."``, ``... / "<folder>"``,
    ``Path(..., "<folder>")``, ``.joinpath("<folder>", ...)``, ``os.path.join(..., "<folder>")``,
    the folder name kept in a variable (``RAW = "raw"``) or in a list or tuple of path parts.
    Docstrings, sets and subscripts (``response["raw"]``) are not paths."""
    tree = ast.parse(source)
    docstrings = _docstrings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            parts = node.value.replace("\\", "/").split("/")
            if len(parts) > 1 and folder in parts:
                yield node.lineno
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if _is_folder(node.left, folder) or _is_folder(node.right, folder):
                yield node.lineno
        elif isinstance(node, ast.Call) and _call_name(node) in PATH_CALLS:
            if any(_is_folder(arg, folder) for arg in node.args):
                yield node.lineno
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and _is_folder(node.value, folder):
            yield node.lineno
        elif isinstance(node, (ast.List, ast.Tuple)) and any(_is_folder(e, folder) for e in node.elts):
            yield node.lineno


def raw_path_lines(source: str):
    return path_lines(source, "raw")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_agent_modules_do_not_import_the_evaluation_package():
    relative = [path.relative_to(PACKAGE) for path in modules()]
    assert [str(r) for r in relative if imports_evaluation(r, read(PACKAGE / r))] == []


def test_no_code_opens_the_raw_data_folder():
    offenders = [f"{path.relative_to(PACKAGE)}:{line}" for path in modules() for line in raw_path_lines(read(path))]
    assert offenders == []


def test_agent_modules_do_not_open_the_eval_data_folder():
    """Constitution V: only the entry point and the evaluation package may use data/eval/."""
    offenders = [
        f"{relative}:{line}"
        for relative in (path.relative_to(PACKAGE) for path in modules())
        if not may_use_evaluation(relative)
        for line in path_lines(read(PACKAGE / relative), "eval")
    ]
    assert offenders == []


# --- the checker itself (Codex review of Phase 7): counter-examples it must catch ---------


@pytest.mark.parametrize("relative, source", [
    ("llm/cli.py", "from pitch_agent.evaluation import runner"),
    ("llm/evaluation/worker.py", "import pitch_agent.evaluation.metrics"),
    ("agent.py", "from .evaluation import labels"),
    ("llm/factory.py", "from ..evaluation.runner import run_evaluation"),
    ("agent.py", 'labels = importlib.import_module("pitch_agent.evaluation.labels")'),
    ("agent.py", 'evaluation = __import__("pitch_agent.evaluation")'),
])
def test_checker_flags_evaluation_imports(relative, source):
    assert imports_evaluation(Path(relative), source)


@pytest.mark.parametrize("relative, source", [
    ("cli.py", "from pitch_agent.evaluation.runner import run_evaluation"),
    ("evaluation/report.py", "from pitch_agent.evaluation.metrics import case_result"),
    ("agent.py", "from pitch_agent.analysis import GenerationError"),
])
def test_checker_allows(relative, source):
    assert not imports_evaluation(Path(relative), source)


@pytest.mark.parametrize("source", [
    'X = "data/raw/duesseldorf_reviews.csv"',
    'X = Path("data") / "raw"',
    'X = data_dir.joinpath("raw", "duesseldorf_reviews.csv")',
    'X = Path("data", "raw")',
    'X = os.path.join(data_dir, "raw")',
    'RAW = "raw"\nX = data_dir / RAW',
    'X = "/".join(["data", "raw"])',
    'X = Path(*("data", "raw"))',
])
def test_checker_flags_raw_paths(source):
    assert list(raw_path_lines(source))


@pytest.mark.parametrize("source", [
    'if set(response) == {"raw"}: x = response["raw"]',
    'x = "raw answer text"',
    '"""Loads processed data; never touches data/raw/."""',
    'class Loader:\n    """Never reads data/raw/."""',
    'def load():\n    """Never reads data/raw/."""',
])
def test_checker_ignores_raw_that_is_not_a_path(source):
    assert not list(raw_path_lines(source))


@pytest.mark.parametrize("source", [
    'X = "data/eval/expected.csv"',
    'X = data_dir / "eval" / "expected.csv"',
    'EVAL = "eval"\nX = data_dir / EVAL',
])
def test_checker_flags_eval_paths(source):
    assert list(path_lines(source, "eval"))


@pytest.mark.parametrize("relative, allowed", [
    ("cli.py", True),
    ("evaluation/runner.py", True),
    ("loaders.py", False),
    ("llm/cli.py", False),
])
def test_checker_allows_eval_paths_only_in_cli_and_evaluation(relative, allowed):
    assert may_use_evaluation(Path(relative)) is allowed
