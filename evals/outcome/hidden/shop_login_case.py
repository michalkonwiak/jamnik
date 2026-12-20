from shop.auth import login, register


def test_login_ignores_email_case() -> None:
    users: dict[str, tuple[str, str]] = {}
    register(users, "Ann@Example.com", "pw", "s1")
    assert login(users, "ANN@example.COM", "pw")
    assert login(users, "ann@example.com", "pw")


def test_wrong_password_still_fails() -> None:
    users: dict[str, tuple[str, str]] = {}
    register(users, "ann@example.com", "pw", "s1")
    assert not login(users, "ANN@EXAMPLE.COM", "nope")
