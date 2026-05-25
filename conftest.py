import os
import shutil
import uuid

import allure
import pytest

from core.enums import App, Env, Platform, ProjectPath
from core.initializer import Initializer
from core.logger import app_logger as logger
from utils.utils import extract_case_logs


def pytest_configure(config):
    config.addinivalue_line("markers", "p0: p0 用例")
    config.addinivalue_line("markers", "p1: p1 用例")
    config.addinivalue_line("markers", "p2: p2 用例")
    config.addinivalue_line("markers", "case_id(android_id, ios_id): 平台特定的用例ID")
    config.addinivalue_line("markers", "metrics(metric_type): 性能指标类型")
    config.addinivalue_line("markers", "android: 在Android平台运行的用例")
    config.addinivalue_line("markers", "ios: 在iOS平台运行的用例")

    worker_id = getattr(config, "workerinput", {}).get("workerid", None)
    if worker_id is None:
        return

    app_test_dir = os.environ.get("APP_TEST_DIR")
    if app_test_dir and os.path.exists(app_test_dir):
        logger.info(f"根据 APP_TEST_DIR 环境变量过滤测试目录: {app_test_dir}")
        original_args = list(config.args)
        if not any(arg.startswith("tests/") for arg in original_args):
            config.args = [app_test_dir] + original_args
            logger.info(f"已更新测试运行参数: {config.args}")


def pytest_addoption(parser):
    parser.addoption("--env", action="store", default=Env.TEST.value, help="测试环境")
    parser.addoption(
        "--platform",
        action="store",
        default=Platform.ANDROID.value,
        help="测试平台",
    )
    parser.addoption(
        "--app", action="store", default=App.DEMO.value, help="测试应用"
    )
    parser.addoption(
        "--app_version", action="store", default="1.0.0", help="测试应用版本"
    )
    parser.addoption(
        "--app_package",
        action="store",
        default="",
        help="测试应用包名, 如果传入了该参数，则会覆盖 app 参数",
    )
    parser.addoption(
        "--devices",
        action="store",
        default=["auto"],
        help="测试设备",
    )


@pytest.fixture(scope="session", autouse=True)
def init_framework_for_worker(request):
    """为每个 pytest-xdist worker 进程初始化框架实例"""
    worker_id = getattr(request.config, "workerinput", {}).get("workerid", "master")
    env_value = request.config.getoption("--env")
    env = (
        Env.TEST if env_value == Env.TEST.value
        else Env.DEV if env_value == Env.DEV.value
        else Env.PROD
    )
    platform = (
        Platform.ANDROID
        if request.config.getoption("--platform") == "android"
        else Platform.IOS
    )
    app = App.DEMO
    app_package = request.config.getoption("--app_package")
    app_version = request.config.getoption("--app_version")
    devices = request.config.getoption("--devices")

    ctx = Initializer(
        worker_id=worker_id,
        env=env,
        app=app,
        platform=platform,
        app_version=app_version,
        devices=devices,
        app_package=app_package,
    )

    yield ctx

    ctx.cleanup()


def pytest_unconfigure(config):
    """测试结束后生成报告"""
    worker_id = getattr(config, "workerinput", {}).get("workerid", "gw0")
    if worker_id != "gw0":
        return

    allure_result_dir = ProjectPath.ALLURE_RESULT_PATH.value
    allure_report_dir = ProjectPath.ALLURE_REPORT_PATH.value

    if not os.path.exists(allure_result_dir):
        os.makedirs(allure_result_dir)
    if not os.path.exists(allure_report_dir):
        os.makedirs(allure_report_dir)

    screenshot_dir = ProjectPath.SCREENSHOT_PATH.value
    if os.path.exists(screenshot_dir):
        shutil.rmtree(screenshot_dir)


@pytest.fixture(autouse=True)
def bind_case_info(request):
    """绑定用例ID和用例名称"""
    case_name = request.node.name
    case_id = f"case_{uuid.uuid4().hex[:8]}"
    logger.set_case_info(case_name, case_id)
    allure.dynamic.tag(f"用例ID: {case_id}")
    yield
    logger.clear_case_info()


def pytest_runtest_teardown(item, nextitem):
    """在每个测试用例执行完成后添加日志附件"""
    case_id = logger._case_id.get()
    if case_id and case_id != "N/A":
        try:
            case_logs = extract_case_logs(case_id)
            if case_logs:
                allure.attach(
                    case_logs,
                    name="测试执行日志",
                    attachment_type=allure.attachment_type.TEXT,
                )
        except Exception as e:
            logger.warning(f"收集用例日志失败: {e}")
