from core.base_page import BasePage
from core.element_loader import ElementLoader
from core.logger import app_logger as logger
from utils.utils import get_worker_id


class SettingsPage(BasePage):
    """Demo 设置页"""

    def __init__(self, driver):
        super().__init__(driver)
        self.worker_id = get_worker_id()
        self.elements = ElementLoader.get_instance(self.worker_id).load_page_elements(
            "settings"
        )

    def is_on_settings_page(self) -> bool:
        """检查是否在设置页"""
        _, is_present = self.is_element_present(self.elements["page_title"])
        return is_present

    def toggle_dark_mode(self):
        """切换深色模式，返回 self 支持链式调用"""
        logger.info("切换深色模式开关")
        self.click(self.elements["theme_switch"])
        return self

    def go_to_language_settings(self):
        """进入语言设置，返回 self 支持链式调用"""
        logger.info("点击语言设置")
        self.click(self.elements["language_setting"])
        return self

    def go_to_about(self):
        """进入关于页面，返回 self 支持链式调用"""
        logger.info("点击关于")
        self.click(self.elements["about_button"])
        return self

    def logout(self):
        """退出登录，返回 self 支持链式调用"""
        logger.info("点击退出登录")
        self.click(self.elements["logout_button"])
        return self
