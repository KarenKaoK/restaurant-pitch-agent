"""T065: data-access boundary (constitution V, FR-002, research R13).

Two kinds of test:
- Imports (static): no module other than the entry point ``cli.py`` and the ``evaluation/``
  package imports ``pitch_agent.evaluation`` through an import statement, ``import_module`` or
  ``__import__`` (also under a ``from importlib import ... as`` name). A source scan cannot see
  every way to load a module (an import function kept in a variable, ``runpy``), so the next
  check covers what actually runs.
- Evaluation code (run time): the ``card`` command runs no function of ``pitch_agent.evaluation``.
- Data access (run time): the ``card`` command opens no file in ``data/raw/`` or ``data/eval/``,
  and ``eval`` opens no file in ``data/raw/`` and only the gold-label file in ``data/eval/``.
  Data access is a property of what the program does, so it is checked while the commands run,
  however the path was built.
"""

import ast
import importlib.util
import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from pitch_agent import cli
from pitch_agent.evaluation import labels, runner

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE = REPO_ROOT / "src" / "pitch_agent"
# Relative to PACKAGE: the entry point for both `card` and `eval` (plan.md), and the evaluation package.
ALLOWED_FILE = Path("cli.py")
EVALUATION_DIR = Path("evaluation")
IMPORT_CALLS = {"import_module", "__import__"}


# --- imports (static) ---------------------------------------------------------------------


def modules():
    return sorted(PACKAGE.rglob("*.py"))


def module_name(relative: Path) -> str:
    parts = ("pitch_agent", *relative.with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _call_name(node: ast.Call) -> str:
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")


def _argument(node: ast.Call, position: int, keyword: str):
    if len(node.args) > position:
        return node.args[position]
    return next((k.value for k in node.keywords if k.arg == keyword), None)


def _resolve(name: str, package: str) -> str | None:
    if not name.startswith("."):
        return name
    try:
        return importlib.util.resolve_name(name, package)
    except (ImportError, ValueError):
        return None


def _dynamic_imports(node: ast.Call, kind: str, package: str):
    """The modules named by ``import_module(name, package)`` or
    ``__import__(name, globals, locals, fromlist, level)``. A relative name is resolved against
    the given package (``__package__``, ``globals()`` or unknown: the module's own package); a
    name that cannot be resolved is ignored. Each ``fromlist`` entry may be a submodule."""
    first = _argument(node, 0, "name")
    if not isinstance(first, ast.Constant) or not isinstance(first.value, str):
        return
    name = first.value
    if kind == "__import__":
        level = _argument(node, 4, "level")
        if isinstance(level, ast.Constant) and isinstance(level.value, int) and level.value > 0:
            name = "." * level.value + name
        base = _resolve(name, package)
        if base is None:
            return
        yield base
        fromlist = _argument(node, 3, "fromlist")
        if isinstance(fromlist, (ast.List, ast.Tuple)):
            yield from (f"{base}.{e.value}" for e in fromlist.elts
                        if isinstance(e, ast.Constant) and isinstance(e.value, str))
        return
    anchor = _argument(node, 1, "package")
    if isinstance(anchor, ast.Constant) and isinstance(anchor.value, str):
        package = anchor.value
    target = _resolve(name, package)
    if target is not None:
        yield target


IMPORT_MODULES = ("importlib", "builtins")


def _import_call(node: ast.Call, aliases: dict[str, str], modules: set[str]) -> str | None:
    """``import_module`` or ``__import__`` if the call is one, else None. A bare name may be an
    alias; an attribute call counts only on ``importlib`` or ``builtins`` (or a name for them)."""
    func = node.func
    if isinstance(func, ast.Name):
        return aliases.get(func.id)
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.attr in IMPORT_CALLS:
        return func.attr if func.value.id in modules else None
    return None


def _import_call_aliases(tree) -> tuple[dict[str, str], set[str]]:
    """Local names for the import functions (``from importlib import import_module as load``)
    and for their modules (``import importlib as il``)."""
    aliases = {name: name for name in IMPORT_CALLS}
    modules = set(IMPORT_MODULES)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in IMPORT_MODULES:
            for alias in node.names:
                if alias.name in IMPORT_CALLS:
                    aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.Import):
            modules.update(alias.asname for alias in node.names if alias.name in IMPORT_MODULES and alias.asname)
    return aliases, modules


def imported_names(relative: Path, source: str):
    name = module_name(relative)
    package = name if relative.name == "__init__.py" else name.rpartition(".")[0]
    tree = ast.parse(source)
    aliases, import_modules = _import_call_aliases(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = _resolve("." * node.level + (node.module or ""), package)
            if base is None:
                continue
            yield base
            yield from (f"{base}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Call) and _import_call(node, aliases, import_modules):
            yield from _dynamic_imports(node, _import_call(node, aliases, import_modules), package)


def may_import_evaluation(relative: Path) -> bool:
    return relative == ALLOWED_FILE or relative.parts[:1] == EVALUATION_DIR.parts


def imports_evaluation(relative: Path, source: str) -> bool:
    """True if a module that is not allowed to imports pitch_agent.evaluation."""
    if may_import_evaluation(relative):
        return False
    return any(n == "pitch_agent.evaluation" or n.startswith("pitch_agent.evaluation.")
               for n in imported_names(relative, source))


def test_agent_modules_do_not_import_the_evaluation_package():
    relative = [path.relative_to(PACKAGE) for path in modules()]
    assert [str(r) for r in relative if imports_evaluation(r, (PACKAGE / r).read_text(encoding="utf-8"))] == []


@pytest.mark.parametrize("relative, source", [
    ("llm/cli.py", "from pitch_agent.evaluation import runner"),
    ("llm/evaluation/worker.py", "import pitch_agent.evaluation.metrics"),
    ("agent.py", "from .evaluation import labels"),
    ("llm/factory.py", "from ..evaluation.runner import run_evaluation"),
    ("agent.py", 'labels = importlib.import_module("pitch_agent.evaluation.labels")'),
    ("agent.py", 'evaluation = __import__("pitch_agent.evaluation")'),
    ("agent.py", 'labels = importlib.import_module(".evaluation", package="pitch_agent")'),
    ("agent.py", 'labels = importlib.import_module(".evaluation.labels", "pitch_agent")'),
    ("llm/factory.py", 'labels = importlib.import_module("..evaluation", __package__)'),
    ("agent.py", 'e = __import__("evaluation", globals(), locals(), [], 1)'),
    ("agent.py", 'e = __import__("evaluation", level=1)'),
    ("agent.py", 'from importlib import import_module as load\nload("pitch_agent.evaluation")'),
    ("agent.py", '__import__("pitch_agent", fromlist=["evaluation"])'),
    ("agent.py", '__import__("pitch_agent", globals(), locals(), ["evaluation"])'),
    ("agent.py", 'import importlib as il\nil.import_module("pitch_agent.evaluation")'),
])
def test_checker_flags_evaluation_imports(relative, source):
    assert imports_evaluation(Path(relative), source)


def agent_module_names() -> list[str]:
    return [module_name(r) for r in (p.relative_to(PACKAGE) for p in modules()) if not may_import_evaluation(r)]


def evaluation_loaded_by(module_names: list[str]) -> list[str]:
    """Evaluation modules present after importing ``module_names`` in a fresh interpreter, so
    an import made while a module loads is seen however it is written."""
    code = ("import importlib, sys\n"
            f"for name in {module_names!r}: importlib.import_module(name)\n"
            "print('\\n'.join(m for m in sys.modules if m.startswith('pitch_agent.evaluation')))")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return result.stdout.split()


def test_agent_modules_load_without_the_evaluation_package():
    assert evaluation_loaded_by(agent_module_names()) == []


def test_fresh_interpreter_check_sees_an_evaluation_import():
    """Counter-example: cli.py imports the evaluation package while it loads."""
    assert "pitch_agent.evaluation" in evaluation_loaded_by(["pitch_agent.cli"])


@pytest.mark.parametrize("relative, source", [
    ("cli.py", "from pitch_agent.evaluation.runner import run_evaluation"),
    ("evaluation/report.py", "from pitch_agent.evaluation.metrics import case_result"),
    ("agent.py", "from pitch_agent.analysis import GenerationError"),
    ("agent.py", 'models = importlib.import_module(".models", package="pitch_agent")'),
    ("agent.py", 'x = importlib.import_module("...x", "pitch_agent")'),  # unresolvable: no crash
    ("agent.py", '__import__("pitch_agent", fromlist=["models"])'),
    ("agent.py", 'from importlib import import_module as load\nimport json\njson.load("pitch_agent.evaluation")'),
    ("agent.py", 'from ...evaluation import x'),  # beyond the top-level package: not an import of it
])
def test_checker_allows(relative, source):
    assert not imports_evaluation(Path(relative), source)


# --- data access (run time) ---------------------------------------------------------------
# Every file the process opens raises the "open" audit event. An audit hook cannot be removed,
# so it stays installed and records only inside opened_files().

DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
EVAL_DIR = DATA_DIR / "eval"
GOLD_LABELS = EVAL_DIR / "expected.csv"
RAW_FILE = RAW_DIR / "duesseldorf_reviews.csv"
MOCK_RESPONSES = REPO_ROOT / "tests" / "fixtures" / "mock_responses"
LABEL_READER = labels.read_gold_labels.__code__
_recordings: list[list] = []


@dataclass(frozen=True)
class Opened:
    path: Path  # absolute, taken when the file was opened (a later chdir does not matter)
    by_label_reader: bool  # opened while evaluation/labels.py read_gold_labels was running


def _label_reader_running() -> bool:
    frame = sys._getframe(2)
    while frame is not None:
        if frame.f_code is LABEL_READER:
            return True
        frame = frame.f_back
    return False


def _record_open(event, args):
    if event == "open" and _recordings and isinstance(args[0], (str, bytes, os.PathLike)):
        _recordings[-1].append(Opened(Path(os.path.abspath(os.fsdecode(args[0]))), _label_reader_running()))


sys.addaudithook(_record_open)


@contextmanager
def opened_files():
    """Collect every file opened inside the block. (A file opened relative to a ``dir_fd`` is
    not visible: the audit event carries only the name.)"""
    opened: list[Opened] = []
    _recordings.append(opened)
    try:
        yield opened
    finally:
        _recordings.pop()


@contextmanager
def evaluation_code_run():
    """Collect every function of pitch_agent.evaluation called inside the block, identified by
    the module it belongs to (not by its file path)."""
    functions: list[str] = []

    def profile(frame, event, arg):
        module = frame.f_globals.get("__name__", "")
        if event == "call" and (module == "pitch_agent.evaluation" or module.startswith("pitch_agent.evaluation.")):
            functions.append(f"{module}.{frame.f_code.co_name}")

    previous = sys.getprofile()
    sys.setprofile(profile)
    try:
        yield functions
    finally:
        sys.setprofile(previous)


def _inside(path: Path, folder: Path) -> bool:
    """True if ``path`` is ``folder`` or below it, compared as files on disk, so a different
    letter case on a case-insensitive file system or a symlink still matches."""
    path = path.resolve()
    return any(candidate.exists() and os.path.samefile(candidate, folder) for candidate in (path, *path.parents))


def opened_below(folder: Path, opened) -> list[Path]:
    return [o.path for o in opened if _inside(o.path, folder)]


def eval_opens_outside_the_label_reader(opened) -> list[Path]:
    """Files in data/eval/ other than the gold labels, or opened outside read_gold_labels."""
    return [o.path for o in opened if _inside(o.path, EVAL_DIR)
            and not (o.by_label_reader and os.path.samefile(o.path, GOLD_LABELS))]


def run_card(restaurant_id: str, tmp_path: Path) -> int:
    return cli.main(["card", restaurant_id, "--data-dir", str(DATA_DIR), "--provider", "mock",
                     "--mock-responses", str(MOCK_RESPONSES / "r03.json"),
                     "--output", str(tmp_path / f"{restaurant_id}.txt")])


def run_eval(tmp_path: Path) -> int:
    return cli.main(["eval", "--data-dir", str(DATA_DIR), "--labels", str(GOLD_LABELS),
                     "--out-dir", str(tmp_path), "--provider", "mock",
                     "--mock-responses", str(MOCK_RESPONSES / "all.json")])


@pytest.mark.parametrize("restaurant_id", ["R03", "R10"])  # eligible card, short card
def test_card_opens_nothing_in_raw_or_eval(restaurant_id, tmp_path):
    with opened_files() as opened:
        assert run_card(restaurant_id, tmp_path) == 0
    assert opened_below(DATA_DIR / "processed", opened), "the recorder saw no data file at all"
    assert opened_below(RAW_DIR, opened) == []
    assert opened_below(EVAL_DIR, opened) == []


def test_eval_opens_nothing_in_raw_and_only_the_gold_labels_in_eval(tmp_path):
    with opened_files() as opened:
        assert run_eval(tmp_path) == 0
    assert opened_below(RAW_DIR, opened) == []
    assert opened_below(EVAL_DIR, opened), "the recorder did not see the gold labels"
    assert eval_opens_outside_the_label_reader(opened) == []


# --- the recorder itself: counter-examples it must catch ----------------------------------


@pytest.mark.parametrize("planted", [GOLD_LABELS, RAW_FILE])
def test_recorder_catches_a_file_opened_by_the_card_command(planted, monkeypatch, tmp_path):
    load = cli.load_agent_data

    def load_and_peek(data_dir):
        planted.read_bytes()
        return load(data_dir)

    monkeypatch.setattr(cli, "load_agent_data", load_and_peek)
    with opened_files() as opened:
        assert run_card("R03", tmp_path) == 0
    assert opened_below(planted.parent, opened)


def test_card_runs_no_evaluation_code(tmp_path):
    with evaluation_code_run() as functions:
        assert run_card("R03", tmp_path) == 0
    assert functions == []


def test_recorder_catches_evaluation_code_run_by_the_card_command(monkeypatch, tmp_path):
    """However the module is loaded (here: an import function kept in a variable)."""
    load = cli.load_agent_data

    def load_and_use_evaluation(data_dir):
        load_module = importlib.import_module
        load_module("pitch_agent.evaluation.metrics").compute_metrics([], {})
        return load(data_dir)

    monkeypatch.setattr(cli, "load_agent_data", load_and_use_evaluation)
    with evaluation_code_run() as functions:
        assert run_card("R03", tmp_path) == 0
    assert "pitch_agent.evaluation.metrics.compute_metrics" in functions


def test_recorder_catches_gold_labels_read_by_the_agent_during_eval(monkeypatch, tmp_path):
    generate = runner.generate_card

    def generate_and_peek(restaurant_id, data, llm):
        GOLD_LABELS.read_bytes()
        return generate(restaurant_id, data, llm)

    monkeypatch.setattr(runner, "generate_card", generate_and_peek)
    with opened_files() as opened:
        assert run_eval(tmp_path) == 0
    assert eval_opens_outside_the_label_reader(opened)


def test_recorder_catches_a_path_in_different_letter_case():
    other_case = RAW_DIR.parent / RAW_DIR.name.upper() / RAW_FILE.name
    if not other_case.exists():
        pytest.skip("case-sensitive file system")
    with opened_files() as opened:
        other_case.read_bytes()
    assert opened_below(RAW_DIR, opened)


def test_recorder_catches_a_relative_path_opened_after_chdir(monkeypatch):
    with opened_files() as opened:
        monkeypatch.chdir(RAW_DIR)
        Path(RAW_FILE.name).read_bytes()
        monkeypatch.chdir(REPO_ROOT)
    assert opened_below(RAW_DIR, opened)
