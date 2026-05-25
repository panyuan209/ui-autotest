import pytest
from core.enums import Platform


def pytest_configure(config):
    config.addinivalue_line("markers", "demo: Demo 示例用例")


@pytest.fixture(scope="session")
def platform(request):
    return (
        Platform.ANDROID
        if request.config.getoption("--platform") == "android"
        else Platform.IOS
    )
