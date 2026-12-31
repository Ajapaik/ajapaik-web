from ajapaik.ajapaik.utils import get_pagination_parameters


def test_get_pagination_parameters() -> None:
    assert get_pagination_parameters(1, 500, 50) == (0, 50, 10, 1)
    assert get_pagination_parameters(5, 500, 50) == (200, 250, 10, 5)
    assert get_pagination_parameters(27, 500, 5) == (130, 135, 100, 27)
    assert get_pagination_parameters(10, 495, 50) == (450, 495, 10, 10)


def test_get_pagination_parameters_clamps_the_page() -> None:
    assert get_pagination_parameters(0, 500, 50) == (0, 50, 10, 1)
    assert get_pagination_parameters(5, 500, 500) == (0, 500, 1, 1)
    assert get_pagination_parameters(3, 0, 50) == (0, 0, 0, 1)
