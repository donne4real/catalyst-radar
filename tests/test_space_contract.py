"""The contract between the Space and the provider that calls it.

The provider talks to a live endpoint that costs GPU minutes, and it talks to it
twice: once in the pilot, then over the full sample. A mismatch between the two
halves — the endpoint name, the argument order — would not show up until the
first paid call, and by then the Space has been built and the quota is gone.

So the Space's own source is read here, with `ast`, and checked against the
provider. Nothing is imported from `space/` — it needs a GPU, the Hub and the
`spaces` package to import at all, and this test must run on a laptop with
neither.

The two bugs this guards against are both real and both already happened once:
Gradio stores an `api_name` verbatim and the client asks for `"/" + name`, so a
leading slash in the Space makes the client look for `//predict`; and
gradio_client renamed `hf_token` to `token` between versions.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

from catalyst_radar.extract.providers.hf_zero import HFZeroGPUExtractor

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "space" / "app.py"
SPACE_README = ROOT / "space" / "README.md"
REQUIREMENTS = ROOT / "space" / "requirements.txt"


def _app_tree() -> ast.Module:
    return ast.parse(APP.read_text(encoding="utf-8"))


def _predict_function(tree: ast.Module) -> ast.FunctionDef:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "predict":
            return node
    raise AssertionError("space/app.py has no module-level `predict` function")


def _click_call(tree: ast.Module) -> ast.Call:
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "click"
        ):
            return node
    raise AssertionError("space/app.py has no `.click(...)` call to bind the API")


def _keyword(call: ast.Call, name: str):
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    raise AssertionError(f"the click call has no `{name}` keyword")


def test_the_space_declares_one_endpoint() -> None:
    """The endpoint the client will ask for has to be the one the Space declares."""
    tree = _app_tree()
    api_name = _keyword(_click_call(tree), "api_name")

    assert isinstance(api_name, ast.Constant)
    declared = api_name.value
    # Bare, never with a leading slash: Gradio stores the name verbatim and
    # the client asks for "/" + name, so "/predict" here would become
    # "//predict" and the client would find nothing.
    assert declared == "predict", (
        f"the Space declares {declared!r}; it must be the bare name 'predict' "
        "because the client prepends the slash"
    )


def test_the_provider_asks_for_the_endpoint_the_space_declares() -> None:
    """The two halves must agree on the name, read from each side's source."""
    tree = _app_tree()
    declared = _keyword(_click_call(tree), "api_name").value

    default = inspect.signature(HFZeroGPUExtractor.__init__).parameters[
        "endpoint"
    ].default

    assert default == "/" + declared, (
        f"the provider asks for {default!r} but the Space declares {declared!r}"
    )


def test_the_endpoint_takes_a_prompt_and_a_system_prompt() -> None:
    """The Space gives the model a real system role, as extractor A gets."""
    params = [arg.arg for arg in _predict_function(_app_tree()).args.args]

    assert params == ["prompt", "system"], (
        f"predict takes {params}; the provider passes a prompt and a system "
        "prompt positionally, so their names and order are the contract"
    )


def test_the_click_inputs_line_up_with_the_endpoint_parameters() -> None:
    """The order the components are wired in is the order the client sends."""
    tree = _app_tree()
    params = [arg.arg for arg in _predict_function(tree).args.args]
    inputs = _keyword(_click_call(tree), "inputs")

    assert isinstance(inputs, ast.List)
    names = [
        element.id for element in inputs.elts if isinstance(element, ast.Name)
    ]

    assert len(names) == len(params), (
        f"the click call wires {len(names)} components but predict takes "
        f"{len(params)} parameters"
    )
    for name, param in zip(names, params):
        assert param in name.lower(), (
            f"the component {name!r} does not correspond to the parameter "
            f"{param!r}; the client sends positionally, so the order is the "
            "contract"
        )


def test_the_model_is_a_space_variable_rather_than_a_constant() -> None:
    """The pilot chooses the model, and a Space variable changes without a rebuild."""
    tree = _app_tree()
    assignment = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(getattr(t, "id", None) == "MODEL_ID" for t in node.targets)
    )

    call = assignment.value
    assert isinstance(call, ast.Call)
    assert isinstance(call.func, ast.Attribute)
    assert ast.unparse(call.func) == "os.environ.get"

    default = call.args[1].value
    assert default == "Qwen/Qwen2.5-7B-Instruct", (
        "the default model changed; the reasoning is recorded in the app's "
        "docstring and in the README, and they must agree"
    )


def test_the_space_readme_names_the_model_the_code_defaults_to() -> None:
    """The docs must not drift from the code."""
    tree = _app_tree()
    assignment = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(getattr(t, "id", None) == "MODEL_ID" for t in node.targets)
    )
    default = assignment.value.args[1].value

    assert default in SPACE_README.read_text(encoding="utf-8")


def test_the_gradio_version_is_pinned_to_the_one_the_front_matter_declares() -> None:
    """Gradio 5.x renamed the client argument; the pin is what keeps it steady."""
    text = SPACE_README.read_text(encoding="utf-8")
    assert "sdk: gradio" in text

    declared = next(
        line.split(":", 1)[1].strip()
        for line in text.splitlines()
        if line.startswith("sdk_version:")
    )
    pinned = next(
        line.split("==", 1)[1].strip()
        for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if line.startswith("gradio==")
    )

    assert declared == pinned, (
        f"the front matter says gradio {declared} but the requirements pin "
        f"{pinned}; the Space would install a different one"
    )


def test_the_python_version_is_pinned_to_one_zerogpu_supports() -> None:
    """ZeroGPU runs on Python 3.10.13 and 3.12.12; the default is left to it."""
    text = SPACE_README.read_text(encoding="utf-8")

    assert "python_version:" in text, (
        "the Space does not pin a Python version, so it inherits whatever the "
        "Hub defaults to"
    )
    version = next(
        line.split(":", 1)[1].strip().strip('"')
        for line in text.splitlines()
        if line.startswith("python_version:")
    )

    assert version in {"3.10", "3.12"}


def _gpu_functions(tree: ast.Module) -> list[ast.FunctionDef]:
    """Every function the ZeroGPU decorator guards."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        for decorator in node.decorator_list:
            text = ast.unparse(decorator)
            if text.startswith("spaces.GPU"):
                found.append(node)
    return found


def _loads_a_model(node: ast.AST) -> bool:
    return any(
        isinstance(child, ast.Call)
        and ast.unparse(child.func).endswith("from_pretrained")
        for child in ast.walk(node)
    )


def test_the_model_is_put_on_the_gpu_at_module_level() -> None:
    """Loading the model inside the GPU call is the slow path.

    ZeroGPU only has a real GPU inside a `@spaces.GPU` call, and it runs
    PyTorch in an emulation mode outside one. A model moved to the device at
    import time is transferred the optimised way; one loaded inside the
    decorated function spends the quota moving weights instead of answering.
    """
    tree = _app_tree()

    gpu_calls = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(getattr(t, "id", None) == "model" for t in node.targets)
    ]
    assert gpu_calls, "the model is never assigned"

    moved = any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "to"
        and ast.unparse(node.args[0]) == "'cuda'"
        for assignment in gpu_calls
        for node in ast.walk(assignment.value)
    )
    assert moved, "the model is never moved to cuda"


def test_no_gpu_function_loads_the_model() -> None:
    """The load happens once, at import, and never inside a GPU call.

    A load inside `@spaces.GPU` is the slow path: the quota pays for moving
    weights instead of answering, and the pilot would then measure the
    transfer rather than the model.
    """
    tree = _app_tree()

    gpu_functions = _gpu_functions(tree)
    assert gpu_functions, "no function is guarded by @spaces.GPU"

    for func in gpu_functions:
        body = ast.Module(body=func.body, type_ignores=[])
        assert not _loads_a_model(body), (
            f"{func.name}() loads the model inside the GPU call; move it to "
            "module level"
        )

    # And the load does happen at module level, so the weights are resident
    # before the first request arrives.
    assert any(_loads_a_model(statement) for statement in tree.body), (
        "the model is never loaded at module level either"
    )
