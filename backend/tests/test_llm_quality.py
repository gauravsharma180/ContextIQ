"""Automated output-quality checks on LLM answers: server-side citation
validation, citation-to-page mapping, and the provider adapter."""
import pytest

from app.core.config import Settings, get_settings
from app.core.errors import DependencyUnavailableError
from app.main import app
from app.services.container import get_llm
from app.services.llm_service import (
    ExtractiveProvider,
    GeminiProvider,
    Passage,
    build_llm,
)
from app.services.rag_service import validate_citations

from tests.conftest import upload


# --- citation validator --------------------------------------------------------
@pytest.mark.parametrize(
    "raw, valid, expected_text, expected_cited",
    [
        ("Keys are stored [1].", {1, 2}, "Keys are stored [1].", {1}),
        ("Invented source [9].", {1, 2}, "Invented source.", set()),
        ("Mixed list [1, 9, 2].", {1, 2}, "Mixed list [1][2].", {1, 2}),
        ("Spaced list [1 , 2].", {1, 2}, "Spaced list [1][2].", {1, 2}),
        ("Zero is never a marker [0].", {1}, "Zero is never a marker.", set()),
        ("No citations at all.", {1}, "No citations at all.", set()),
        ("Only fakes [7][8], end.", {1}, "Only fakes, end.", set()),
    ],
    ids=["valid", "invented", "partial-list", "spaced-list", "zero", "none", "all-fake"],
)
def test_citation_validator(raw, valid, expected_text, expected_cited):
    text, cited = validate_citations(raw, valid)
    assert text == expected_text
    assert cited == expected_cited


@pytest.mark.parametrize(
    "raw",
    [
        "Use `items[0]` to get the first item [1].",
        "Use ``a ` b[0]`` here [1].",
        "A span can wrap `data[0]\nonto[9] two lines` [1].",
        "```python\nx = [1, 2, 3]\ny = data[0]\n```\n[1]",
        "~~~\ny = data[0]\n~~~\n[1]",
        "Example [1]:\n\n    y = data[0]  # indented block",
        "- Step [1]:\n\n  ```js\n  rows[0] .map(f)\n  ```",
        "> ```\n> q[0]\n> ```\n\n[1]",
        "| Call | Meaning |\n|---|---|\n| `argv[0]` | program name [1] |",
        "Windows newlines [1].\r\n\r\n```\r\ny = data[0]\r\n```",
        "Never closed [1]:\n\n```\ny = data[0]",
    ],
    ids=[
        "inline", "double-backtick", "multiline-span", "fenced", "tilde", "indented",
        "fence-in-list", "fence-in-quote", "table-cell", "crlf", "unclosed-fence",
    ],
)
def test_citation_cleanup_leaves_code_untouched(raw):
    text, cited = validate_citations(raw, {1})
    assert text == raw
    assert cited == {1}


def test_brackets_inside_code_are_not_citations():
    text, cited = validate_citations("Read `row[1]` and `row[2]`.", {1, 2})
    assert text == "Read `row[1]` and `row[2]`."
    assert cited == set()


def test_invented_markers_around_code_are_still_removed():
    raw = "Bad [9] before `a[9]` and after [8].\n\n```\nb[9]\n```\n\nEnd [7]."
    text, _ = validate_citations(raw, {1})
    assert text == "Bad before `a[9]` and after.\n\n```\nb[9]\n```\n\nEnd."


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("A stray ` backtick [9].", "A stray ` backtick."),
        ("- one ` tick [9]\n- another ` tick", "- one ` tick\n- another ` tick"),
        ("A stray ` here [9].\n\nAnd ` there.", "A stray ` here.\n\nAnd ` there."),
        (r"Escaped \`[9]\` ticks.", r"Escaped \`\` ticks."),
    ],
    ids=["unmatched", "across-list-items", "across-paragraphs", "escaped"],
)
def test_backticks_that_do_not_form_code_protect_nothing(raw, expected):
    assert validate_citations(raw, {1})[0] == expected


@pytest.mark.parametrize(
    "raw",
    [
        "Copy the .env file [1].",
        "It takes about .5 seconds, then ... retries [1].",
        "Run it in the folder with .dockerignore : the root [1].",
    ],
)
def test_citation_cleanup_does_not_respace_ordinary_text(raw):
    assert validate_citations(raw, {1})[0] == raw


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Keys [9] are stored.", "Keys are stored."),
        ("Edit [9] .env next.", "Edit .env next."),
        ("Really [9]? Yes [9]!", "Really? Yes!"),
        ("Kept apart [9]word.", "Kept apart word."),
    ],
)
def test_removing_a_marker_leaves_clean_spacing(raw, expected):
    assert validate_citations(raw, {1})[0] == expected


# --- end-to-end quality checks -------------------------------------------------
class ScriptedLLM:
    """Returns a fixed answer (formatted with the passage count) and records calls."""

    name = "scripted"

    def __init__(self, template: str):
        self.template = template
        self.calls = []

    def generate(self, question, passages, history):
        self.calls.append((question, passages, history))
        return self.template.format(n=len(passages), over=len(passages) + 3)


@pytest.fixture
def scripted():
    holder = {}

    def install(template: str) -> ScriptedLLM:
        llm = ScriptedLLM(template)
        app.dependency_overrides[get_llm] = lambda: llm
        holder["llm"] = llm
        return llm

    yield install
    app.dependency_overrides.pop(get_llm, None)


def _ask(client, question="How does checkout avoid duplicate orders?", **extra):
    r = client.post("/api/v1/chat/ask", json={"question": question, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_answer_with_only_hallucinated_citations_cites_nothing(client, foodflow_pdf, scripted):
    upload(client, foodflow_pdf)
    scripted("Duplicates are avoided with a key [{over}].")
    body = _ask(client)
    assert "[" not in body["answer"]
    assert body["sources"]  # evidence is still shown...
    assert not any(s["cited"] for s in body["sources"])  # ...but none is marked as cited


def test_code_in_an_answer_is_returned_and_stored_unchanged(client, foodflow_pdf, scripted):
    upload(client, foodflow_pdf)
    answer = "Read the key from `headers[0]` [1].\n\n```python\nkeys = [1, 2, 3]\nfirst = keys[0]\n```"
    scripted(answer)
    body = _ask(client)
    assert body["answer"] == answer
    stored = client.get(f"/api/v1/conversations/{body['conversation_id']}/messages").json()
    assert stored["messages"][1]["content"] == answer


def test_comma_citations_are_normalised_end_to_end(client, foodflow_pdf, scripted):
    upload(client, foodflow_pdf)
    scripted("Idempotency keys [1, {over}] prevent duplicates [{n}].")
    body = _ask(client)
    assert "[1]" in body["answer"]
    assert "," not in body["answer"].split("keys")[1].split("]")[0]
    cited = {s["marker"] for s in body["sources"] if s["cited"]}
    assert 1 in cited
    assert all(m <= len(body["sources"]) for m in cited)


def test_cited_marker_points_at_the_page_containing_the_fact(client, foodflow_pdf, scripted):
    upload(client, foodflow_pdf)
    scripted("A unique constraint on the idempotency key stops double charges [1].")
    body = _ask(client, question="idempotency key unique constraint charging the card twice")
    first = next(s for s in body["sources"] if s["marker"] == 1)
    assert first["cited"] is True
    assert first["filename"] == "FoodFlow_Architecture.pdf"
    assert first["page_number"] == 2
    assert "idempotency key" in first["excerpt"]


def test_previous_turns_reach_the_llm_as_history(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    first = _ask(client)
    _ask(client, question="And what about payments?", conversation_id=first["conversation_id"])
    history = fake_llm.calls[-1][2]
    assert [t.role for t in history] == ["user", "assistant"]
    assert history[0].content == "How does checkout avoid duplicate orders?"


# --- provider adapter ----------------------------------------------------------
def test_build_llm_selects_adapter_from_settings():
    assert isinstance(build_llm(Settings(llm_provider="gemini")), GeminiProvider)
    assert isinstance(build_llm(Settings(llm_provider="extractive")), ExtractiveProvider)


def test_gemini_adapter_builds_langchain_chain_from_settings():
    settings = Settings(gemini_api_key="test-key", gemini_model="gemini-test", llm_temperature=0.1)
    chain = GeminiProvider(settings)._get_chain()
    model = chain.steps[1]
    assert type(model).__name__ == "ChatGoogleGenerativeAI"
    assert model.model.endswith("gemini-test")
    assert model.temperature == 0.1
    assert type(chain.steps[-1]).__name__ == "StrOutputParser"


def test_generic_llm_failure_is_503():
    from langchain_core.runnables import RunnableLambda

    def boom(_):
        raise ConnectionError("network unreachable")

    provider = GeminiProvider(get_settings(), chat_model=RunnableLambda(boom))
    with pytest.raises(DependencyUnavailableError, match="request failed"):
        provider.generate("q?", [Passage(1, "a.pdf", 1, "t")], [])


def test_extractive_provider_dedupes_and_caps_at_three():
    repeated = "Orders use an idempotency key."
    passages = [
        Passage(1, "a.pdf", 1, f"{repeated} Orders retry safely. Orders are batched."),
        Passage(2, "a.pdf", 2, f"{repeated} Orders reach riders. Orders get receipts."),
    ]
    out = ExtractiveProvider().generate("How are orders handled?", passages, [])
    bullets = [line for line in out.splitlines() if line.startswith("- ")]
    assert len(bullets) == 3
    assert sum(repeated in b for b in bullets) <= 1
