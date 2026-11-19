import pytest


def pytest_configure(config: pytest.Config) -> None:
    for number in range(1, 16):
        config.addinivalue_line(
            "markers",
            f"AC_{number}: acceptance scenario AC-{number}",
        )


@pytest.hookimpl(tryfirst=True)
def pytest_bdd_apply_tag(tag, function):
    """Keep @AC-n tags in the feature files without a hyphenated pytest marker."""
    safe = tag.replace("-", "_")
    if safe.isidentifier():
        getattr(pytest.mark, safe)(function)
    return True
