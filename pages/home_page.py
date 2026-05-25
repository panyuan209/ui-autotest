from core.base_page import BasePage
from core.element_loader import ElementLoader
from core.logger import app_logger as logger
from utils.utils import get_worker_id


class HomePage(BasePage):
    """Demo 首页"""

    def __init__(self, driver):
        super().__init__(driver)
        self.worker_id = get_worker_id()
        self.elements = ElementLoader.get_instance(self.worker_id).load_page_elements(
            "home"
        )

    def get_greeting_text(self) -> str:
        """获取欢迎语文本"""
        return self.get_text(self.elements["greeting_text"])

    def is_on_home_page(self) -> bool:
        """检查是否在首页"""
        _, is_present = self.is_element_present(self.elements["title"])
        return is_present

    def go_to_settings(self):
        """跳转到设置页，返回 self 支持链式调用"""
        logger.info("点击设置按钮")
        self.click(self.elements["settings_button"])
        return self

    def go_to_profile(self):
        """跳转到个人页，返回 self 支持链式调用"""
        logger.info("点击头像")
        self.click(self.elements["profile_avatar"])
        return self
