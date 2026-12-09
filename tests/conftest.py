import pytest

from sandbox.generate import Renewal


def make(
    account, segment, quarter, start, outcome="flat", churn=0, contraction=0, expansion=0, health=70
):
    return Renewal(
        account, segment, quarter, start, health, 0.0, 2, outcome, churn, contraction, expansion
    )


@pytest.fixture
def tiny_book():
    """Hand-made quarter: 1000 start, 100 churn, 50 contraction, 200 expansion."""
    return [
        make("A", "SMB", 1, 100, "churn", churn=100, health=20),
        make("B", "SMB", 1, 200, "contraction", contraction=50, health=50),
        make("C", "Mid-Market", 1, 300, "flat", health=70),
        make("D", "Enterprise", 1, 400, "expansion", expansion=200, health=90),
    ]
