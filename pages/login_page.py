from core.base_page import BasePage
from core.element_loader import ElementLoader
from core.logger import app_logger as logger
from data.demo_test_data.user import User
from utils.utils import get_worker_id


class LoginPage(BasePage):
    """Demo 登录页"""

    def __init__(self, driver):
        super().__init__(driver)
        self.worker_id = get_worker_id()
        self.elements = ElementLoader.get_instance(self.worker_id).load_page_elements(
            "login"
        )

    def login(self, user: dict | None = None):
        logger.info("开始登录")
        if user is None:
            user = User().get_default_user()

        (
            self.input_text(self.elements["username_input"], user["username"])
            .input_text(self.elements["password_input"], user["password"])
            .click(self.elements["login_button"])
        )
        logger.info("登录完成")
        return self

    def agree_protocol(self):
        """勾选用户协议，返回 self 支持链式调用"""
        protocol, is_present = self.is_element_present(
            self.elements["protocol_checkbox"]
        )
        platform = self.driver.capabilities["platformName"]
        if is_present:
            checked = (
                protocol.get_attribute("checked")
                if platform == "Android"
                else protocol.get_attribute("value")
            )
            if checked in ("false", "0"):
                logger.info("协议未勾选，点击协议")
                protocol.click()
        return self

    def is_on_login_page(self) -> bool:
        """检查是否在登录页"""
        _, is_present = self.is_element_present(self.elements["title"])
        return is_present
