from pathlib import Path

from jamnik.repo import scan, terms


def test_terms_split_identifiers_in_any_case_style() -> None:
    assert terms("getUserById") == terms("get_user_by_id") == ["get", "user", "by", "id"]


def test_commands_come_from_project_config_with_their_source(shop: Path) -> None:
    repo = scan(shop)
    test = repo.command("test")
    assert test is not None
    assert test.command == "uv run pytest"
    assert test.source == "pyproject.toml"
    lint = repo.command("lint")
    assert lint is not None
    assert lint.command == "uv run ruff check ."


def test_makefile_target_wins_over_inferred_command(shop: Path) -> None:
    (shop / "Makefile").write_text("test:\n\tuv run pytest -q\n")
    test = scan(shop).command("test")
    assert test is not None
    assert (test.command, test.source) == ("make test", "Makefile:1")


def test_secret_files_are_never_listed_or_read(shop_git: Path) -> None:
    repo = scan(shop_git)
    assert ".env" not in repo.files
    assert repo.text(".env") is None
    assert all("fake-value" not in f.claim for f in repo.facts())


def test_agent_docs_are_loaded_and_cited_as_facts(shop: Path) -> None:
    repo = scan(shop)
    assert "integer cents" in repo.agent_docs["AGENTS.md"]
    assert any(f.source == "AGENTS.md" for f in repo.facts())


def test_search_ranks_the_file_that_defines_the_matching_symbols(shop: Path) -> None:
    hits = [p for p, _ in scan(shop).search("discount is wrong in cart total")]
    assert hits[0] == "src/shop/cart.py"


def test_outline_lists_python_symbols_with_line_numbers(shop: Path) -> None:
    outline = scan(shop).outline("src/shop/cart.py")
    assert "class Cart [add, subtotal_cents] :12" in outline
    assert any(s.startswith("def apply_discount(total_cents: int, percent: int)") for s in outline)


def test_git_history_is_read_for_given_paths(shop_git: Path) -> None:
    assert scan(shop_git).history(["src/shop/cart.py"])[0].endswith("Add cart discount")


def test_scanning_a_subdirectory_scans_the_whole_work_tree(shop_git: Path) -> None:
    repo = scan(shop_git / "src" / "shop")
    assert repo.root == shop_git.resolve()
    assert "AGENTS.md" in repo.agent_docs


def test_outline_cache_never_hides_an_edit(shop: Path) -> None:
    scan(shop).search("discount")
    cart = shop / "src" / "shop" / "cart.py"
    cart.write_text(
        cart.read_text() + "\n\ndef loyalty_points(total_cents: int) -> int:\n    return 0\n"
    )
    hits = [p for p, _ in scan(shop).search("loyalty points")]
    assert hits[0] == "src/shop/cart.py"


def test_outlines_never_include_default_values(shop: Path) -> None:
    (shop / "src" / "shop" / "db.py").write_text(
        'def connect(host: str, password: str = "hunter2", *, retries=3, **opts) -> None:\n    pass\n'
    )
    outline = scan(shop).outline("src/shop/db.py")
    assert outline == ("def connect(host: str, password: str, *, retries, **opts) :1",)


def test_plural_query_words_match_singular_symbols() -> None:
    assert terms("cart totals and entries") == terms("cart total and entry")
