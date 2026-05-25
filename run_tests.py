import pytest
import click


@click.command()
@click.option("-m", "--mark", help="运行指定标签的测试用例", default=None)
@click.option(
    "-e",
    "--env",
    type=click.Choice(["test", "dev", "prod"]),
    default="test",
    help="指定测试运行环境",
)
@click.option(
    "--platform",
    type=click.Choice(["android", "ios"]),
    default="android",
    help="指定测试平台",
)
@click.option(
    "--app",
    type=click.Choice(["demo"]),
    default="demo",
    help="指定测试应用",
)
@click.option(
    "--app_package",
    default="",
    help="指定测试应用包名, 如果传入了该参数，则会覆盖 app 参数",
)
@click.option(
    "--app_version",
    default="latest",
    help="指定测试应用版本",
)
def run(mark, env, platform, app, app_version, app_package):
    """测试用例执行脚本"""
    pytest_args = []
    if env:
        pytest_args.extend(["--env", env])
    if platform:
        pytest_args.extend(["--platform", platform])
    if app:
        pytest_args.extend(["--app", app])
    if app_version:
        pytest_args.extend(["--app_version", app_version])
    if app_package:
        pytest_args.extend(["--app_package", app_package])
    if mark:
        pytest_args.extend(["-m", mark])

    pytest.main(pytest_args)


if __name__ == "__main__":
    run()
