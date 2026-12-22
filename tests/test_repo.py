import subprocess
from pathlib import Path

import pytest

from jamnik.repo import SECRET, scan, terms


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


@pytest.mark.parametrize(
    ("raw", "path"),
    [
        ("dodaj kody rabatowe", "src/shop/cart.py"),
        ("dodaj darmową dostawę dla większych zamówień", "src/shop/orders.py"),
        ("hasła są hashowane zwykłym sha256", "src/shop/auth.py"),
        ("nie mogę się zalogować", "src/shop/auth.py"),
    ],
)
def test_search_finds_english_code_from_a_polish_request(shop: Path, raw: str, path: str) -> None:
    assert path in [p for p, _ in scan(shop).search(raw)[:2]]


def test_search_ranks_files_that_use_an_identifier_named_in_the_request(shop: Path) -> None:
    (shop / "src" / "shop" / "report.py").write_text(
        "def monthly(cart):\n    return cart.subtotal_cents()\n"
    )
    hits = [p for p, _ in scan(shop).search("rename subtotal_cents everywhere")]
    assert "src/shop/report.py" in hits[:4]


def test_tests_are_found_by_name_and_by_import(shop: Path) -> None:
    (shop / "tests" / "test_checkout.py").write_text("from shop.orders import order_total_cents\n")
    (shop / "tests" / "test_misc.py").write_text("def test_nothing():\n    pass\n")
    repo = scan(shop)

    assert repo.tests_for("src/shop/cart.py") == ["tests/test_cart.py"]
    assert repo.tests_for("src/shop/orders.py") == ["tests/test_checkout.py"]
    assert repo.tests_for("src/shop/auth.py") == []


def test_typescript_tests_reach_code_through_an_index_file(shop: Path) -> None:
    (shop / "web").mkdir()
    (shop / "web" / "money.ts").write_text("export function formatMoney(c: number) {}\n")
    (shop / "web" / "index.ts").write_text('export { formatMoney } from "./money.ts";\n')
    (shop / "web" / "app.test.ts").write_text('import { formatMoney } from "./index";\n')

    assert scan(shop).tests_for("web/money.ts") == ["web/app.test.ts"]


def test_a_capped_scan_keeps_code_before_assets(
    shop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (shop / "assets").mkdir()
    for i in range(20):
        (shop / "assets" / f"img{i}.png").write_bytes(b"x")
    (shop / "zz_tests").mkdir()
    (shop / "zz_tests" / "test_late.py").write_text("def test_it():\n    pass\n")
    monkeypatch.setattr("jamnik.repo.MAX_FILES", 12)

    files = scan(shop).files

    assert len(files) == 12
    assert "zz_tests/test_late.py" in files
    assert "src/shop/cart.py" in files


def test_a_capped_scan_keeps_every_code_directory(
    shop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (shop / "aaa").mkdir()
    for i in range(30):
        (shop / "aaa" / f"m{i}.py").write_text("x = 1\n")
    monkeypatch.setattr("jamnik.repo.MAX_FILES", 10)

    files = scan(shop).files

    assert len(files) == 10
    assert {"tests/test_cart.py", "src/shop/cart.py"} <= set(files)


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


@pytest.mark.parametrize(
    "path",
    [
        ".envrc",
        "id_ed25519",
        ".ssh/id_ecdsa",
        "certs/client.p12",
        "prod.tfvars",
        "terraform.tfstate",
        ".pgpass",
        ".pypirc",
        "app.keystore",
        ".htpasswd",
        "kubeconfig",
        "config/secrets.yaml",
        "client_secret.json",
        "aws/credentials",
    ],
)
def test_secret_paths_are_recognized(path: str) -> None:
    assert SECRET.search(path)


@pytest.mark.parametrize("path", ["src/secretary.py", "docs/credentialing.md", "keyboard.py"])
def test_ordinary_paths_are_not_treated_as_secrets(path: str) -> None:
    assert not SECRET.search(path)


def test_links_out_of_the_repository_are_never_read(shop: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("# leaked\n")
    (shop / "CLAUDE.md").symlink_to(outside)
    repo = scan(shop)
    assert "CLAUDE.md" not in repo.files
    assert "CLAUDE.md" not in repo.agent_docs


def test_uncommitted_secrets_never_appear_in_facts(shop_git: Path) -> None:
    (shop_git / ".envrc").write_text("export TOKEN=x\n")
    (shop_git / "src" / "shop" / "new.py").write_text("x = 1\n")
    claims = " ".join(f.claim for f in scan(shop_git).facts())
    assert "src/shop/new.py" in claims
    assert ".envrc" not in claims


def test_non_ascii_paths_are_listed_in_git_repos(shop_git: Path) -> None:
    (shop_git / "src" / "shop" / "koszyk_zażółć.py").write_text(
        "def rabat() -> int:\n    return 0\n"
    )
    assert "src/shop/koszyk_zażółć.py" in scan(shop_git).files


def test_a_file_deleted_after_scan_does_not_crash_search(shop: Path) -> None:
    repo = scan(shop)
    (shop / "src" / "shop" / "orders.py").unlink()
    assert "src/shop/cart.py" in [p for p, _ in repo.search("discount")]


def test_skipped_directories_are_not_walked_outside_git(shop: Path) -> None:
    deps = shop / "node_modules" / "pkg"
    deps.mkdir(parents=True)
    (deps / "index.js").write_text("function discount() {}\n")
    assert not any(f.startswith("node_modules") for f in scan(shop).files)


DOMAIN = """# Shop rules

## Shipping

Orders with a subtotal of 20000 cents or more ship free.

```
# not a heading
```

## Returns

Customers may return items within 30 days.

## Empty
"""


def test_a_request_in_another_language_finds_the_business_rule_through_code_symbols(
    shop: Path,
) -> None:
    (shop / "docs").mkdir()
    (shop / "docs" / "domain.md").write_text(DOMAIN)
    hits = scan(shop).doc_search("dodaj darmową dostawę w order_total_cents")
    assert [(h.path, h.line, h.heading) for h in hits] == [
        ("docs/domain.md", 3, "Shipping"),
        ("docs/domain.md", 11, "Returns"),
    ]
    body = hits[0].body
    assert body is not None
    assert "20000 cents" in body
    assert "# not a heading" in body


def test_doc_sections_skip_empty_headings_licenses_and_agent_docs(shop: Path) -> None:
    (shop / "docs").mkdir()
    (shop / "docs" / "domain.md").write_text(DOMAIN)
    (shop / "LICENSE.md").write_text("# MIT\n\nPermission is hereby granted")
    headings = [(s.path, s.heading) for s in scan(shop).doc_sections]
    assert headings == [("docs/domain.md", "Shipping"), ("docs/domain.md", "Returns")]


def test_doc_headings_inside_a_longer_code_fence_stay_literal(shop: Path) -> None:
    (shop / "docs").mkdir()
    (shop / "docs/domain.md").write_text(
        "## Examples\n\n````markdown\n```\n## Literal heading\n"
        "```\n````\n\n## Shipping\n\nUse the configured tariff.\n"
    )
    assert [s.heading for s in scan(shop).doc_sections] == ["Examples", "Shipping"]


def test_changed_paths_keep_leading_dots_spaces_and_renames(shop_git: Path) -> None:
    (shop_git / "AGENTS.md").write_text("changed\n")
    (shop_git / "my notes.txt").write_text("x")
    subprocess.run(["git", "mv", "pyproject.toml", "project.toml"], cwd=shop_git, check=True)
    (shop_git / ".env").write_text("TOKEN=x")
    repo = scan(shop_git)
    assert repo.changed() == [".env", "AGENTS.md", "my notes.txt", "project.toml", "pyproject.toml"]
    assert repo.dirty() == ["AGENTS.md", "my notes.txt", "project.toml", "pyproject.toml"]
