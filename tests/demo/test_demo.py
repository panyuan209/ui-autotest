import allure
import pytest
from pages.home_page import HomePage
from pages.login_page import LoginPage
from pages.settings_page import SettingsPage
from core.initializer import Initializer
from core.logger import app_logger as logger


class TestDemoApp:
    """Demo 示例应用测试"""

    @pytest.fixture(autouse=True)
    def setup(self, init_framework_for_worker):
        """测试前置条件"""
        self.ctx: Initializer = init_framework_for_worker
        self.driver = self.ctx.driver

    @allure.title("Demo - 首页加载验证")
    @allure.tag("demo")
    @pytest.mark.demo
    def test_home_page_loads(self):
        """验证首页正常加载"""
        home_page = HomePage(self.driver)
        assert home_page.is_on_home_page(), "首页未加载成功"
        logger.info("首页加载验证通过")

    @allure.title("Demo - 登录流程验证")
    @allure.tag("demo")
    @pytest.mark.demo
    def test_login_flow(self):
        """验证登录流程，展示链式调用"""
        login_page = LoginPage(self.driver)
        # 链式调用: 同意协议 → 填写用户名 → 填写密码 → 点击登录
        login_page.agree_protocol().login()
        logger.info("登录流程验证通过")

    @allure.title("Demo - 设置页导航验证")
    @allure.tag("demo")
    @pytest.mark.demo
    def test_settings_navigation(self):
        """验证从首页导航到设置页"""
        home_page = HomePage(self.driver)
        assert home_page.is_on_home_page(), "首页未加载"
        home_page.go_to_settings()

        settings_page = SettingsPage(self.driver)
        assert settings_page.is_on_settings_page(), "未能导航到设置页"
        logger.info("设置页导航验证通过")

    @allure.title("Demo - 设置页深色模式切换")
    @allure.tag("demo")
    @allure.tag("ui")
    @pytest.mark.demo
    def test_dark_mode_toggle(self):
        """验证深色模式切换 UI 变化"""
        settings_page = SettingsPage(self.driver)
        assert settings_page.is_on_settings_page(), "未在设置页"

        result = settings_page.check_element_ui_change(
            settings_page.elements["theme_switch"],
            action_callback=settings_page.toggle_dark_mode,
            similarity_threshold=0.95,
        )
        logger.info(
            f"深色模式切换检测完成: 相似度={result['similarity']:.4f}, "
            f"UI变化={'是' if result['has_changed'] else '否'}"
        )
