import os
import time
import uuid
import base64
import difflib
import allure

from typing import List, Tuple
from datetime import datetime
from functools import wraps

from PIL import Image, ImageDraw

from appium.webdriver.webdriver import WebDriver
from appium.webdriver.webelement import WebElement
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.actions import interaction
from selenium.webdriver.common.actions.pointer_input import PointerInput
from selenium.webdriver.common.actions.action_builder import ActionBuilder
from selenium.common.exceptions import (
    TimeoutException,
    InvalidElementStateException,
    NoSuchElementException,
    StaleElementReferenceException,
)

from core.enums import ProjectPath
from core.logger import app_logger as logger
from core.exceptions import (
    PageOperationError,
    ElementNotFoundError,
    OperationFailedError,
)


def handle_popups(func):
    """自动处理弹窗 — 操作失败时尝试关闭弹窗并重试，最多 3 次"""

    @wraps(func)
    def wrapper(self, *args, **kwargs):
        last_exception = None
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                return func(self, *args, **kwargs)
            except (ElementNotFoundError, PageOperationError) as e:
                last_exception = e
                if attempt == max_attempts:
                    self._take_error_screenshot("popup_retry_failed")
                    raise OperationFailedError(
                        f"操作最终失败: 已重试 {max_attempts} 次. 最后错误: {last_exception}"
                    ) from last_exception
                logger.info("未定位到元素, 尝试关闭弹窗")
                if isinstance(e, ElementNotFoundError) and self.dismiss_known_popups():
                    logger.info(f"弹窗已关闭，重试 ({attempt}/{max_attempts})")
                    continue
                self._take_error_screenshot("popup_retry_failed")
                raise OperationFailedError(
                    f"操作失败且无法通过关闭弹窗恢复: {last_exception}"
                ) from last_exception

    return wrapper


class BasePage:
    """页面基类，提供通用操作和封装"""

    ANDROID = "android"
    IOS = "ios"
    DEFAULT_LOAD_TIMEOUT = 3

    COMMON_POPUPS = {
        ANDROID: [
            (AppiumBy.ID, "com.android.package:id/btn_close"),
            (AppiumBy.XPATH, "//*[contains(@text, '跳过')]"),
            (AppiumBy.XPATH, "//*[contains(@text, '关闭')]"),
        ],
        IOS: [
            (AppiumBy.ACCESSIBILITY_ID, "CloseButton"),
            (AppiumBy.IOS_PREDICATE, "name CONTAINS '跳过'"),
        ],
    }

    def __init__(
        self,
        driver: WebDriver,
        timeout: int = 10,
        poll_frequency: float = 0.5,
        enable_element_highlight: bool = False,
    ):
        """
        初始化基类
        :param driver: Appium WebDriver实例
        :param platform: 平台类型 (android/ios)
        :param timeout: 默认等待超时时间
        :param poll_frequency: 轮询间隔
        :param enable_element_highlight: 是否启用元素高亮
        """
        self.driver = driver

        self.platform = self._detect_platform()
        self.default_timeout = timeout

        self.poll_frequency = poll_frequency
        self.highlight_color = (255, 0, 0)
        self.enable_highlight = enable_element_highlight
        self._init_platform_specific()

        from core.image_analyzer import ImageAnalyzer

        self.image = ImageAnalyzer()

    def _init_platform_specific(self):
        """初始化平台相关配置"""
        self.popup_locators = self.COMMON_POPUPS.get(self.platform, [])
        self.swipe_direction = "down" if self.platform == self.ANDROID else "up"

    def _detect_platform(self):
        """自动检测平台类型"""
        # 尝试从 driver 的 capabilities 中获取平台信息
        caps = self.driver.capabilities
        platform_name = caps.get("platformName", "").lower()
        if platform_name in ["ios", "android"]:
            return platform_name
        else:
            return self.ANDROID

    @handle_popups
    def find_element(
        self,
        locators: List[Tuple[str, str]],
        timeout: int = None,
        retry: int = 2,
        scrollable: bool = True,
        context: str = "native",
    ) -> WebElement:
        """
        :param locators: 定位器列表
        :param timeout: 超时时间
        :param retry: 重试次数
        :param scrollable: 是否允许滚动查找
        :param context: 查找上下文（native/webview）
        """
        original_context = self.driver.context
        if context != "native":
            self.switch_context(context)

        timeout = timeout or self.default_timeout
        element = None

        try:
            for locator in locators[:-1]:
                for attempt in range(1, retry + 1):
                    try:
                        element = WebDriverWait(
                            self.driver, timeout / len(locators)
                        ).until(EC.presence_of_element_located(locator))
                        if self.enable_highlight:
                            self._highlight_element(element)
                        return element
                    except (TimeoutException, StaleElementReferenceException) as e:
                        error_type = (
                            "元素过期"
                            if isinstance(e, StaleElementReferenceException)
                            else "元素查找失败"
                        )
                        logger.info(f"{error_type}: {locator}, 错误: {str(e)}")

                        # 对于元素过期异常，增加额外处理
                        if isinstance(e, StaleElementReferenceException):
                            logger.info("检测到元素过期，等待页面稳定后重试")
                            time.sleep(1)  # 给页面更多时间稳定

                        # 如果是最后一次重试失败，则跳出内层循环，尝试下一个定位器
                        if attempt == retry:
                            logger.info(
                                f"定位器 {locator} 在 {retry} 次重试后仍然失败，尝试下一个定位器"
                            )
                            break

                        # 如果不是最后一次重试且允许滚动，则尝试滚动后重试
                        if scrollable:
                            self._scroll_to_find(locator)
                            logger.info(f"向下滑动，重新定位 ({attempt}/{retry})")
                            time.sleep(1)

            # 所有定位器都尝试失败
            self._take_error_screenshot(locators[0])  # 使用第一个定位器作为标识
            error_msg = (
                f"元素最终未找到: 尝试了 {len(locators)} 个定位器, 每个重试 {retry} 次"
            )
            logger.info(error_msg)
            raise ElementNotFoundError(error_msg, page=self, element=element)

        finally:
            self.switch_context(original_context)

    def find_elements(
        self,
        locators: List[Tuple[str, str]],
        min_count: int = 1,
        timeout: int = None,
        scrollable: bool = False,
        retry: int = 2,
    ) -> List[WebElement]:
        """
        查找多个元素
        :param locators: 定位器列表
        :param min_count: 预期最小数量
        :param timeout: 超时时间
        :param scrollable: 是否可滚动
        :param retry: 重试次数
        """
        elements = []

        # 添加重试机制，在原有逻辑外层包装
        for retry_attempt in range(retry + 1):
            try:
                end_time = time.time() + (timeout or self.default_timeout)

                for locator in locators[:-1]:
                    while time.time() < end_time:
                        try:
                            current_elements = self.driver.find_elements(*locator)
                            if len(current_elements) >= min_count:
                                elements = current_elements
                                break
                        except StaleElementReferenceException as e:
                            logger.info(f"元素过期: {locator}, 错误: {str(e)}")
                            time.sleep(0.5)  # 短暂等待后重试
                            continue

                        if scrollable:
                            self._perform_scroll()
                    if elements:
                        break

                # 如果找到元素，退出重试循环
                if elements:
                    break

                # 如果没找到元素且还有重试机会，等待后重试
                if retry_attempt < retry:
                    logger.info(f"未找到元素，重试 {retry_attempt + 1}/{retry}")
                    time.sleep(1)

            except Exception as e:
                if retry_attempt < retry:
                    logger.warning(
                        f"查找元素异常，重试 {retry_attempt + 1}/{retry}: {str(e)}"
                    )
                    time.sleep(1)
                else:
                    raise

        if not elements:
            raise ElementNotFoundError(
                f"未找到足够元素，预期至少 {min_count} 个，实际找到 {len(elements)} 个"
            )

        if self.enable_highlight:
            for element in elements[:3]:  # 最多高亮前三个元素
                try:
                    self._highlight_element(element)
                except StaleElementReferenceException:
                    logger.info("高亮元素时发生元素过期异常，跳过高亮")
                    continue
        self.take_screenshot(identifier=locators[-1])
        return elements

    def find_element_by_image(
        self,
        locators: List[Tuple[str, str]],
        timeout: int = 5,
    ) -> WebElement:
        """
        封装Appium原生图像定位方法
        :param locators: 定位器列表
        :return: WebElement对象
        """

        try:
            for locator in locators[:-1]:
                image_path = os.path.join(ProjectPath.ROOTPATH.value, locator[1])

                template_base64 = self._image_to_base64(image_path)
                # 设置图像匹配阈值 (默认0.4，值越小匹配越严格)
                self.driver.update_settings({"imageMatchThreshold": 0.4})

                # 显式等待元素出现
                element = WebDriverWait(self.driver, timeout).until(
                    lambda x: x.find_element(AppiumBy.IMAGE, template_base64)
                )

                self.take_screenshot(identifier=locators[-1])
                logger.info(f"成功通过图像定位元素: {image_path}")
                return element

        except TimeoutException:
            error_msg = f"图像定位超时: {image_path} (等待{timeout}秒)"
            logger.error(error_msg)
            self._take_error_screenshot("image_locator_timeout")
            raise TimeoutException(error_msg)

        except NoSuchElementException:
            error_msg = f"未找到匹配图像元素: {image_path}"
            logger.error(error_msg)
            self._take_error_screenshot("image_locator_failed")
            raise NoSuchElementException(error_msg)

    def click(
        self,
        locators: List[Tuple[str, str]],
        timeout: int = 5,
        scroll_to_visible: bool = True,
    ):
        """
        点击元素，返回 self 支持链式调用
        :param locators: 定位器列表
        """
        logger.info(f"尝试点击元素: {locators[-1]}")

        max_retries = 3
        for retry in range(max_retries):
            try:
                element = self.find_element(
                    locators, timeout=timeout, scrollable=scroll_to_visible
                )

                if scroll_to_visible and not element.is_displayed():
                    self._scroll_to_element(element)

                self.take_screenshot(identifier=locators[-1])
                element.click()
                logger.info("点击完成")
                return self
            except StaleElementReferenceException:
                if retry < max_retries - 1:
                    logger.info(
                        f"元素已过期，重新定位后点击 (重试 {retry + 1}/{max_retries})"
                    )
                    time.sleep(0.5)
                else:
                    logger.error("元素持续过期，点击操作失败")
                    self._take_error_screenshot(locators[0])
                    raise OperationFailedError("元素持续过期，点击操作失败")
            except Exception as e:
                logger.info("点击失败")
                self._take_error_screenshot(locators[0])
                raise OperationFailedError(f"点击操作失败: {str(e)}")

    def double_click(
        self,
        locators: List[Tuple[str, str]],
        timeout: int = 5,
        scroll_to_visible: bool = True,
    ):
        """
        双击元素，返回 self 支持链式调用
        :param locators: 定位器列表
        :param timeout: 超时时间
        :param scroll_to_visible: 是否滚动到元素可见位置
        """
        logger.info(f"尝试双击元素: {locators[-1]}")

        max_retries = 3
        for retry in range(max_retries):
            try:
                element = self.find_element(
                    locators, timeout=timeout, scrollable=scroll_to_visible
                )

                if scroll_to_visible:
                    self._scroll_to_visible(locators[0])

                self._execute_double_click(element)
                logger.info("双击完成")
                return self
            except StaleElementReferenceException:
                if retry < max_retries - 1:
                    logger.info(
                        f"元素已过期，重新定位后双击 (重试 {retry + 1}/{max_retries})"
                    )
                    time.sleep(0.5)
                else:
                    logger.error("元素持续过期，双击操作失败")
                    self._take_error_screenshot(locators[0])
                    raise OperationFailedError("元素持续过期，双击操作失败")
            except Exception as e:
                logger.info("双击失败")
                self._take_error_screenshot(locators[0])
                raise OperationFailedError(f"双击操作失败: {str(e)}")

    def _execute_double_click(self, element: WebElement) -> None:
        """执行双击操作"""
        location = element.location
        size = element.size
        center_x = location["x"] + size["width"] // 2
        center_y = location["y"] + size["height"] // 2

        pointer_action, perform = self._build_w3c_gesture()

        pointer_action.move_to_location(center_x, center_y)
        pointer_action.pointer_down()
        pointer_action.pause(0.05)
        pointer_action.pointer_up()
        pointer_action.pause(0.1)
        pointer_action.pointer_down()
        pointer_action.pause(0.05)
        pointer_action.pointer_up()

        perform()

    def input_text(
        self,
        locators: List[Tuple[str, str]],
        text: str,
        timeout: int = None,
        clear_method: str = "default",
        is_varify=False,
    ):
        """
        文本输入，返回 self 支持链式调用
        :param locators: 定位器列表
        :param text: 要输入的文本
        :param timeout: 超时时间
        :param clear_method: 清除方式 (default | backspace | select_all)
        """
        logger.info(f"输入文本: {text} -> {locators[-1]}")
        element = self.find_element(locators, timeout=timeout)
        self._scroll_to_find(locators[0])

        try:
            self._clear_field(element, method=clear_method)
            self.take_screenshot(identifier=locators[-1])
            element.send_keys(text)
            if is_varify:
                self._verify_input(element, text)
            logger.info("输入完成")
            return self
        except StaleElementReferenceException:
            logger.info("元素已过期，重新定位后输入")
            for retry in range(3):
                try:
                    element = self.find_element(locators, timeout=timeout)
                    self._clear_field(element, method=clear_method)
                    element.send_keys(text)
                    if is_varify:
                        self._verify_input(element, text)
                    logger.info("重新定位后输入成功")
                    return self
                except StaleElementReferenceException:
                    if retry < 2:
                        logger.info(f"元素再次过期，继续重试 ({retry + 1}/3)")
                        time.sleep(0.5)
                    else:
                        self._take_error_screenshot(locators[0])
                        raise OperationFailedError("元素持续过期，输入操作失败")
        except Exception as e:
            logger.info("输入失败")
            self._take_error_screenshot(locators[0])
            raise OperationFailedError(f"输入失败: {str(e)}")

    def _get_element_attribute(
        self, locator: Tuple[str, str], attribute: str, timeout: int = 5, index=0
    ) -> str:
        """
        获取元素属性值
        :param locator: 元素定位器元组 (strategy, locator_value)
        :param attribute: 要获取的属性名
        :param timeout: 超时时间（秒）
        :param index: 元素索引（仅在定位器返回多个元素时使用）
        :return: 元素属性值
        """
        if index == 0:
            element = self.find_element(locator, timeout=timeout, scrollable=True)
        else:
            elements = self.find_elements(
                [locator], min_count=index + 1, timeout=timeout, scrollable=True
            )
            if len(elements) <= index:
                raise ElementNotFoundError(
                    f"未找到索引为 {index} 的元素，实际找到 {len(elements)} 个"
                )
            element = elements[index]
        try:
            attribute_value = element.get_attribute(attribute)
            if attribute_value is None:
                raise ElementNotFoundError(f"元素 {locator[-1]} 没有属性 '{attribute}'")
            logger.info(f"获取到元素属性: {attribute} = {attribute_value}")
            return attribute_value
        except StaleElementReferenceException:
            logger.info(f"元素 {locator[-1]} 已过期，重新定位后获取属性")
            # 重新查找元素并获取属性
            if index == 0:
                element = self.find_element(locator, timeout=timeout, scrollable=True)
            else:
                elements = self.find_elements(
                    [locator], min_count=index + 1, timeout=timeout, scrollable=True
                )
                if len(elements) <= index:
                    raise ElementNotFoundError(
                        f"未找到索引为 {index} 的元素，实际找到 {len(elements)} 个"
                    )
                element = elements[index]
            attribute_value = element.get_attribute(attribute)
            if attribute_value is None:
                raise ElementNotFoundError(
                    f"元素 {locator} 重新定位后没有属性 '{attribute}'"
                )
            logger.info(f"重新获取到元素属性: {attribute} = {attribute_value}")
            return attribute_value
        except Exception as e:
            logger.error(f"获取元素属性失败: {str(e)}")
            self._take_error_screenshot(locator)
            raise OperationFailedError(f"获取元素属性失败: {str(e)}") from e

    def get_text(
        self,
        locators: List[Tuple[str, str]],
        timeout: int = 5,
        index=0,
    ) -> str:
        """
        获取元素文本
        :param locators: 定位器列表
        :param timeout: 超时时间
        :param scrollable: 是否允许滚动查找
        :return: 元素文本
        """
        return self._get_element_attribute(
            locator=locators, attribute="text", timeout=timeout, index=index
        )

    def get_element_is_selected(
        self, locators: List[Tuple[str, str]], timeout: int = 5, index=0
    ) -> bool:
        """
        获取元素是否被选中状态
        :param locators: 定位器列表
        :param timeout: 超时时间
        :return: 元素是否被选中
        """
        selected_status = self._get_element_attribute(
            locator=locators, attribute="selected", timeout=timeout, index=index
        )
        if selected_status == "true":
            logger.info(f"元素 {locators[-1]} 被选中")
            return True
        else:
            logger.info(f"元素 {locators[-1]} 未被选中")
            return False

    def dismiss_known_popups(self, max_attempts=1):
        """处理已知类型的弹窗/广告"""
        for _ in range(max_attempts):
            for locator in self.popup_locators:
                try:
                    element = self.driver.find_element(*locator)
                    if element:
                        element.click()
                        logger.info(f"成功关闭弹窗: {locator}")
                        return True
                except Exception:
                    continue
        return False

    def reset_to_index(
        self, index_name="首页", retry_count=3, is_back=True, is_click=True
    ):
        for _ in range(retry_count):
            try:
                element = WebDriverWait(self.driver, 5).until(
                    EC.presence_of_element_located(
                        (
                            AppiumBy.ACCESSIBILITY_ID,
                            index_name,
                        )
                    )
                )
                if is_click:
                    element.click()
                if index_name == "首页" and is_back:
                    self.back()
                break
            except Exception:
                logger.error(f" 未返回到 {index_name} 页面, 返回后继续尝试")
                self.back()
        logger.info(f"返回到 {index_name} 页面")

    def _ios_gesture_back(self):
        """iOS手势返回，使用优化的滑动方法"""
        logger.info("执行iOS手势返回")
        try:
            # 使用优化后的 _perform_scroll 方法实现向右滑动返回
            self._perform_scroll(
                direction="right",  # 向右滑动（内容向左移动）
                distance=0.7,  # 较大的滑动距离确保能触发返回
                duration=100,  # 更短的持续时间使滑动更快
            )
        except Exception as e:
            logger.error(f"iOS手势返回失败，尝试备用方法: {str(e)}")

            # 备用方法：使用原始的边缘滑动
            try:
                screen_size = self.driver.get_window_size()
                screen_width = screen_size["width"]
                screen_height = screen_size["height"]

                start_x = 3
                start_y = screen_height * 0.5
                end_x = screen_width * 0.75
                end_y = start_y

                self._swipe_with_w3c(start_x, start_y, end_x, end_y, steps=3)

            except Exception as e:
                logger.error(f"iOS备用手势返回也失败: {str(e)}")

                # 最后的兜底方法：通过查找并点击返回按钮
                try:
                    self.driver.find_element(AppiumBy.NAME, "返回").click()
                except Exception:
                    pass

    def back(self, is_gesture=False):
        """返回，返回 self 支持链式调用"""
        logger.info("返回")
        if self.platform == self.ANDROID:
            self.driver.back()
            return self

        if is_gesture:
            try:
                self._ios_gesture_back()
            except Exception as e:
                logger.error(f"手势返回失败: {str(e)}")
        else:
            element, is_present = self.is_element_present(
                [
                    (AppiumBy.NAME, "返回"),
                    (AppiumBy.ACCESSIBILITY_ID, "返回"),
                ]
            )
            if is_present:
                element.click()
        return self

    def get_toast(self, timeout=5):
        """获取 Toast 提示文本"""
        try:
            toast = WebDriverWait(self.driver, timeout).until(
                EC.presence_of_element_located(
                    (AppiumBy.XPATH, '//*[@class="android.widget.Toast"]')
                )
            )
            toast_text = toast.get_attribute("text")
            logger.info(f"获取到 Toast 提示: {toast_text}")
            return toast_text
        except (
            TimeoutException,
            NoSuchElementException,
            StaleElementReferenceException,
        ):
            return ""

    def _image_to_base64(self, image_path: str) -> str:
        """将本地图像转换为Base64字符串"""
        if not os.path.exists(image_path):
            logger.error(f"图像文件不存在: {image_path}")
            raise FileNotFoundError(f"Template image not found: {image_path}")

        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode("utf-8")

    def _attach_screenshot_to_allure(self, screenshot_path: str, name: str = None):
        """
        将截图附加到 Allure 报告中
        :param screenshot_path: 截图文件的完整路径
        :param name: 在报告中显示的名称，默认为文件名
        """
        try:
            from allure_commons.types import AttachmentType

            if not os.path.exists(screenshot_path):
                logger.error(f"截图文件不存在，无法添加到报告: {screenshot_path}")
                return

            # 如果没有提供名称，则使用文件名
            if name is None:
                name = os.path.basename(screenshot_path)

            # 读取图片内容并附加到 allure 报告
            with open(screenshot_path, "rb") as image_file:
                allure.attach(
                    image_file.read(), name=name, attachment_type=AttachmentType.PNG
                )
            # logger.info(f"已将截图 {name} 添加到 Allure 报告")
        except Exception as e:
            logger.error(f"添加截图到 Allure 报告失败: {str(e)}")

    def take_screenshot(
        self, name_prefix="screenshot", identifier=None, add_to_allure=True
    ):
        """
        通用的截图方法，可选择是否添加到 allure 报告
        :param name_prefix: 截图文件名前缀
        :param identifier: 可选的标识符，用于区分不同截图
        :param add_to_allure: 是否将截图添加到 allure 报告
        :return: 截图文件的完整路径
        """
        # 构造文件名
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        identifier_str = ""

        if identifier:
            if isinstance(identifier, tuple) and len(identifier) > 1:
                identifier_str = f"_{identifier[1]}"
            else:
                identifier_str = f"_{identifier}"

            # 替换特殊字符，确保文件名安全
            identifier_str = (
                identifier_str.replace("/", "_").replace("\\", "_").replace(":", "_")
            )

        filename = f"{name_prefix}_{timestamp}{identifier_str}.png"

        # 确保截图目录存在
        os.makedirs(ProjectPath.SCREENSHOT_PATH.value, exist_ok=True)

        # 文件完整路径
        screenshot_path = os.path.join(ProjectPath.SCREENSHOT_PATH.value, filename)

        # 获取并保存截图
        screenshot = self.driver.get_screenshot_as_png()
        with open(screenshot_path, "wb") as f:
            f.write(screenshot)

        # logger.info(f"已保存截图: {filename}")

        # 可选择添加到 allure 报告
        if add_to_allure:
            self._attach_screenshot_to_allure(
                screenshot_path,
                f"{name_prefix}_{self.__class__.__name__}{identifier_str}",
            )

        return screenshot_path

    def _take_error_screenshot(self, identifier):
        """带高亮的错误截图"""
        try:
            # 首先获取基本截图
            screenshot_path = self.take_screenshot(
                "error", identifier, add_to_allure=False
            )

            # 添加调试信息到截图
            img = Image.open(screenshot_path)
            draw = ImageDraw.Draw(img)
            draw.text((10, 10), f"Page: {self.__class__.__name__}", fill=(255, 0, 0))
            draw.text((10, 30), f"Time: {datetime.now()}", fill=(255, 0, 0))
            img.save(screenshot_path)

            # 将带有调试信息的截图添加到 allure 报告
            self._attach_screenshot_to_allure(
                screenshot_path,
                f"错误截图_{self.__class__.__name__}_{identifier[1] if isinstance(identifier, tuple) else identifier}",
            )

            return screenshot_path
        except Exception as e:
            logger.error(f"截图处理失败: {str(e)}")
            return None

    def _highlight_element(self, element: WebElement):
        """在元素周围绘制高亮框"""
        try:
            location = element.location
            size = element.size

            # 截图并绘制矩形
            self.driver.save_screenshot("temp.png")
            img = Image.open("temp.png")
            draw = ImageDraw.Draw(img)

            # 计算坐标
            x1 = location["x"]
            y1 = location["y"]
            x2 = x1 + size["width"]
            y2 = y1 + size["height"]

            draw.rectangle((x1, y1, x2, y2), outline=self.highlight_color, width=3)
            highlight_filename = f"highlight_{uuid.uuid4().hex[:8]}.png"
            screenshot_path = os.path.join(
                ProjectPath.SCREENSHOT_PATH.value, highlight_filename
            )
            img.save(screenshot_path)
            os.remove("temp.png")

            logger.debug(f"元素高亮截图已保存: {highlight_filename}")

            # 可选地将高亮元素的截图也添加到 allure 报告
            if self.enable_highlight:
                self._attach_screenshot_to_allure(
                    screenshot_path,
                    f"元素高亮_{self.__class__.__name__}_{element.tag_name}",
                )
        except Exception as e:
            logger.warning(f"元素高亮失败: {str(e)}")

    def switch_context(self, context: str):
        """上下文切换"""
        current = self.driver.current_context
        if current == context:
            return

        available = self.driver.contexts
        if context not in available:
            raise ValueError(f"无效上下文: {context} (可用: {available})")

        self.driver.switch_to.context(context)
        logger.info(f"上下文切换: {current} → {context}")

    def _scroll_to_find(
        self,
        locator: Tuple[str, str],
        max_swipes=2,
        direction="down",
        distance=0.2,
        duration=200,
    ):
        """滚动查找元素"""
        for _ in range(max_swipes):
            try:
                ele = self.driver.find_element(*locator)
                logger.info(f"滚动查找找到元素: {locator}")
                return ele
            except NoSuchElementException:
                self._perform_scroll(
                    direction=direction, distance=distance, duration=duration
                )
        return None  # 返回 None 而不是抛出异常，让调用者决定如何处理

    def _perform_scroll(self, direction="down", distance=0.3, duration=200):
        """
        执行平台特定的滚动操作(Android/iOS)，此方式为整个屏幕滚动，非特定区域
        :param direction: 滚动方向 'up', 'down', 'left', 'right'
        :param distance: 滚动距离比例 (0.0-1.0)
        :param duration: 滚动持续时间(毫秒)，仅适用于Android
        """
        window_size = self.driver.get_window_size()
        width, height = window_size["width"], window_size["height"]

        # 计算滚动坐标
        if direction == "down":  # 向下滚动（内容向上移动）
            start_x, end_x = width * 0.5, width * 0.5
            start_y, end_y = height * 0.7, height * (0.7 - distance)
        elif direction == "up":  # 向上滚动（内容向下移动）
            start_x, end_x = width * 0.5, width * 0.5
            start_y, end_y = height * 0.3, height * (0.3 + distance)
        elif direction == "left":  # 向左滚动（内容向右移动）
            start_x, end_x = width * 0.7, width * (0.7 - distance)
            start_y, end_y = height * 0.5, height * 0.5
        elif direction == "right":  # 向右滚动（内容向左移动）
            start_x, end_x = width * 0.3, width * (0.3 + distance)
            start_y, end_y = height * 0.5, height * 0.5
        else:
            raise ValueError(f"不支持的滚动方向: {direction}")

        if self.platform == self.ANDROID:
            # Android 使用 swipe 命令
            self.driver.swipe(
                start_x=start_x,
                start_y=start_y,
                end_x=end_x,
                end_y=end_y,
                duration=duration,
            )
        else:
            try:
                self._swipe_with_w3c(start_x, start_y, end_x, end_y, steps=5)
            except Exception as e:
                logger.warning(f"W3C滚动操作失败: {str(e)}，尝试备用方法")
                try:
                    self.driver.execute_script(
                        "mobile: scroll",
                        {
                            "direction": direction,
                            "distance": distance * 100,
                            "velocity": 5000,
                        },
                    )
                except Exception:
                    self.driver.execute_script(
                        "mobile: swipe", {"direction": direction, "velocity": 5000}
                    )

    def _scroll_to_visible(self, locator: Tuple[str, str]):
        """确保元素在可视区域内"""
        element = self.driver.find_element(*locator)
        if not element.is_displayed():
            self._scroll_to_element(element)

    def _scroll_to_element(self, element: WebElement):
        """滚动到指定元素"""
        self.driver.execute_script(
            "mobile: scrollToElement",
            {
                "element": element.id,
                "strategy": "automatic",  # 根据平台自动选择滚动策略
            },
        )

    def _clear_field(self, element: WebElement, method="default"):
        """多种清除文本方式"""
        if method == "backspace":
            element.send_keys("\b" * 20)
        elif method == "select_all":
            if self.platform == self.ANDROID:
                element.set_text("")
            else:
                element.click()
                self.driver.execute_script(
                    "mobile: performEditorAction", {"action": "selectAll"}
                )
                time.sleep(0.5)
                element.send_keys("\b")
        else:
            try:
                element.clear()
            except InvalidElementStateException:
                self.driver.back()  # 关闭可能弹出的键盘

    def _verify_input(self, element: WebElement, expected: str):
        """验证输入是否成功"""
        actual = element.text
        if actual != expected:
            raise OperationFailedError(
                f"输入验证失败: 预期 '{expected}', 实际 '{actual}'"
            )

    def wait_for_layout_stable(
        self,
        similarity_threshold=0.9,
        check_interval=0.5,
        stable_duration=1.5,
        timeout=30,
    ):
        """
        等待页面布局稳定，通过计算页面源码的相似度来判断
        :param similarity_threshold: 相似度阈值，范围 0-1，默认 0.9 表示 90% 相似就认为稳定
        :param check_interval: 检查间隔（秒）
        :param stable_duration: 需要保持稳定的时间（秒）
        :param timeout: 最大等待时间（秒）
        """

        def get_layout_hierarchy():
            return self.driver.page_source

        def calculate_similarity(text1, text2):
            """计算两个文本的相似度"""
            matcher = difflib.SequenceMatcher(None, text1, text2)
            return matcher.ratio()

        start_time = time.time()
        last_layout = get_layout_hierarchy()
        stable_start = None

        while True:
            time.sleep(check_interval)
            current_layout = get_layout_hierarchy()

            similarity = calculate_similarity(last_layout, current_layout)
            logger.debug(f"当前页面相似度: {similarity:.2%}")

            if similarity >= similarity_threshold:
                if stable_start is None:
                    stable_start = time.time()
                elif time.time() - stable_start >= stable_duration:
                    logger.info(f"页面布局已稳定，最终相似度: {similarity:.2%}")
                    return True
            else:
                stable_start = None
                logger.debug(f"页面布局变化较大，相似度: {similarity:.2%}")

            last_layout = current_layout

            if time.time() - start_time > timeout:
                logger.warning(
                    f"等待页面布局稳定超时，最后一次相似度: {similarity:.2%}"
                )
                return False

    def is_element_clickable(self, ele: WebElement, timeout: int = 5) -> bool:
        """
        检查元素是否可点击
        :param ele: WebElement 对象
        :param timeout: 超时时间（秒）
        :return: 如果元素可点击返回 True，否则返回 False
        """
        try:
            WebDriverWait(self.driver, timeout).until(EC.element_to_be_clickable(ele))
            logger.info(f"元素可点击: {ele}")
            return True
        except (TimeoutException, StaleElementReferenceException):
            logger.info(f"元素不可点击: {ele}")
            return False

    def is_element_present(
        self,
        locators: List[Tuple[str, str]],
    ):
        """
        快速判断元素是否存在于页面，不进行重试或滚动查找
        :param locators: 定位器列表，会依次尝试每个定位器
        :return: (element, is_present) 元组，其中 element 是 WebElement 对象，is_present 是布尔值
        """

        try:
            for locator in locators[:-1]:
                try:
                    element = self.driver.find_element(*locator)
                    if element:
                        logger.debug(f"元素存在: {locators[-1]}")
                        return element, True
                except StaleElementReferenceException:
                    # logger.debug(f"元素已过期: {locator}，继续尝试下一个定位器")
                    continue
                except (TimeoutException, NoSuchElementException):
                    # logger.debug(f"元素不存在: {locator}，继续尝试下一个定位器")
                    continue

            # logger.debug(f"所有定位器都未找到元素: {locators}")
            return None, False

        except Exception as e:
            logger.debug(f"检查元素存在时发生未预期异常: {str(e)}")
            return None, False

    def wait_for_page_load(self, feature_elements=None, timeout=5):
        """
        通过特征元素定位来判断页面是否加载完成

        :param feature_elements: 页面特征元素定位器列表
        :param timeout: 等待超时时间(秒)
        :return: True 表示页面已加载，False 表示超时未加载
        """
        logger.info("等待页面加载完成...")

        start_time = time.time()
        while time.time() - start_time < timeout:
            element, is_present = self.is_element_present(feature_elements)
            if is_present:
                logger.info("页面加载完成")
                return True
            time.sleep(0.5)

        return False

    def take_screenshot_by_system_android(self):
        """
        使用系统命令截图并保存到系统相册,仅限安卓
        """
        logger.info("截图并保存到系统相册")
        try:
            self.driver.execute_script(
                "mobile: shell",
                {
                    "command": "input keyevent 120"  # KEYCODE_SCREENSHOT
                },
            )
            logger.info("截图成功")
        except Exception as e:
            logger.error(f"截图失败: {str(e)}")
            raise OperationFailedError(f"截图失败: {str(e)}")

    def reset_to_element(self, retry_times, locators, is_click=False):
        """
        重置到指定元素
        :param retry_times: 重试次数
        :param locators: 定位器列表
        :param is_click: 是否点击元素
        """
        for attempt in range(retry_times):
            ele, is_present = self.is_element_present(locators)
            if is_present:
                logger.info(f"已返回到元素: {locators[-1]} 所在页面")
                if is_click:
                    # 增加点击重试机制
                    click_success = False
                    for click_attempt in range(3):  # 最多重试3次点击
                        try:
                            # 每次点击前重新确认元素是否仍然有效
                            if click_attempt > 0:
                                time.sleep(0.5)  # 短暂等待后重试
                                ele, is_present = self.is_element_present(locators)
                                if not is_present:
                                    logger.warning(
                                        f"重试第{click_attempt + 1}次时元素不存在"
                                    )
                                    break

                            ele.click()
                            logger.info(f"已点击元素: {locators[-1]}")
                            click_success = True
                            break
                        except StaleElementReferenceException:
                            logger.warning(
                                f"第{click_attempt + 1}次点击时元素已过期，重新定位"
                            )
                            try:
                                # 重新查找元素并点击
                                fresh_element = self.find_element(
                                    locators, timeout=3, retry=1
                                )
                                if fresh_element:
                                    fresh_element.click()
                                    logger.info("重新定位后点击成功")
                                    click_success = True
                                    break
                            except Exception as e:
                                logger.warning(f"重新定位点击失败: {str(e)}")
                        except Exception as e:
                            logger.warning(f"第{click_attempt + 1}次点击失败: {str(e)}")

                    if click_success:
                        return  # 点击成功，退出整个方法
                    else:
                        logger.warning("所有点击尝试都失败，继续下一轮重试")
                        continue
                break
            else:
                logger.info(f"未返回到元素: {locators[-1]} 所在页面, 返回后继续尝试")
                self.back()

    def swipe_in_area(self, locators, direction="up", distance=0.5, duration=200):
        """
        在指定区域内滑动，使用 W3C Actions API 提高跨平台兼容性
        :param locators: 定位器列表
        :param direction: 滑动方向 (up, down, left, right)
        :param distance: 滑动距离比例 (0.0-1.0)
        :param duration: 滑动持续时间(毫秒)，仅适用于Android原生滑动
        """
        element = self.find_element(locators)
        if element:
            location = element.location
            size = element.size

            # 计算滑动起始和结束坐标
            start_x = location["x"] + size["width"] / 2
            start_y = location["y"] + size["height"] / 2

            if direction == "up":
                end_x = start_x
                end_y = start_y - size["height"] * distance
            elif direction == "down":
                end_x = start_x
                end_y = start_y + size["height"] * distance
            elif direction == "left":
                end_x = start_x - size["width"] * distance
                end_y = start_y
            elif direction == "right":
                end_x = start_x + size["width"] * distance
                end_y = start_y
            else:
                raise ValueError(f"不支持的滑动方向: {direction}")

            logger.info(f"在元素区域内执行 {direction} 方向滑动")

            if self.platform == self.ANDROID:
                try:
                    # Android 优先使用 W3C Actions API
                    self._swipe_with_w3c(start_x, start_y, end_x, end_y)
                except Exception as e:
                    logger.warning(f"W3C滑动失败: {str(e)}，使用传统swipe方法")
                    # 回退到传统方法
                    self.driver.swipe(start_x, start_y, end_x, end_y, duration)
            else:
                # iOS 平台使用 W3C Actions API，失败则使用iOS特有的脚本
                try:
                    self._swipe_with_w3c(start_x, start_y, end_x, end_y)
                except Exception as e:
                    logger.warning(f"W3C滑动失败: {str(e)}，尝试iOS专用方法")
                    try:
                        # iOS专用方法
                        self.driver.execute_script(
                            "mobile: dragFromToForDuration",
                            {
                                "fromX": start_x,
                                "fromY": start_y,
                                "toX": end_x,
                                "toY": end_y,
                                "duration": duration / 1000,  # 转换为秒
                            },
                        )
                    except Exception as e2:
                        logger.error(f"iOS专用滑动也失败: {str(e2)}")
                        # 最后的兜底方法
                        self.driver.swipe(start_x, start_y, end_x, end_y, duration)

    def scroll_to_top(
        self,
        locators,
        target_locators,
        direction="up",
        distance=0.8,
        duration=100,
        times=10,
    ):
        """
        向上滑动直到无法继续滑动（到达顶部）
        """
        is_in_top = False
        while not is_in_top and times > 0:
            ele, is_present = self.is_element_present(target_locators)
            if is_present:
                is_in_top = True
                logger.info("已到达页面顶部")
                break
            else:
                logger.info("未到达页面顶部，向上滑动")
                for _ in range(5):
                    self.swipe_in_area(locators, direction, distance, duration)
            times -= 1
        return is_in_top

    def _build_w3c_gesture(self):
        """构建 W3C Actions 手势，返回 (pointer_action, perform) 元组

        使用方式:
            pointer_action, perform = self._build_w3c_gesture()
            pointer_action.move_to_location(x, y)
            pointer_action.pointer_down()
            pointer_action.release()
            perform()
        """
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.actions import interaction
        from selenium.webdriver.common.actions.pointer_input import PointerInput
        from selenium.webdriver.common.actions.action_builder import ActionBuilder

        pointer = PointerInput(interaction.POINTER_TOUCH, "finger")
        actions = ActionChains(self.driver)
        actions.w3c_actions = ActionBuilder(self.driver, mouse=pointer)

        def perform():
            actions.perform()

        return actions.w3c_actions.pointer_action, perform

    def _swipe_with_w3c(self, start_x, start_y, end_x, end_y, steps=5):
        """
        使用 W3C Actions API 执行滑动
        :param start_x: 起始X坐标
        :param start_y: 起始Y坐标
        :param end_x: 结束X坐标
        :param end_y: 结束Y坐标
        :param steps: 分几步完成滑动，越多越平滑
        """
        pointer_action, perform = self._build_w3c_gesture()

        pointer_action.move_to_location(start_x, start_y)
        pointer_action.pointer_down()
        pointer_action.pause(0.1)

        for i in range(1, steps + 1):
            pointer_action.move_to_location(
                start_x + (end_x - start_x) * i / steps,
                start_y + (end_y - start_y) * i / steps,
            )
            pointer_action.pause(0.01)

        pointer_action.release()
        perform()

    def switch_android_network_mode(self, mode: int = 4):
        """
        切换安卓网络模式
        :param mode: 网络模式 0=无网络, 4=WiFi, 6=全部
        """
        mode_map = {
            0: "无网络",
            1: "飞行模式",
            2: "仅 WiFi",
            4: "仅数据",
            6: "全部开启",
        }
        if mode not in mode_map:
            raise ValueError(f"无效的网络模式: {mode} (可用: {list(mode_map.keys())})")
        mode_name = mode_map[mode]
        logger.info(f"切换安卓网络模式: {mode_name}")
        if self.platform != self.ANDROID:
            raise OperationFailedError("仅支持安卓平台")

        try:
            self.driver.set_network_connection(connection_type=mode)
            logger.info(f"成功切换到 {mode_name} 模式")
        except Exception as e:
            logger.error(f"切换网络模式失败: {str(e)}")
            raise OperationFailedError(f"切换网络模式失败: {str(e)}")

    def switch_android_screen_rotation_mode(self, mode: str = "顺时针横屏"):
        """切换安卓屏幕旋转模式，委托给 utils 工具函数"""
        if self.platform != self.ANDROID:
            raise OperationFailedError("仅支持安卓平台")
        from utils.utils import switch_android_screen_rotation_mode

        switch_android_screen_rotation_mode(self.driver, mode)

    def check_color_mode_change(
        self,
        action_callback=None,
        brightness_threshold=30,
        wait_time=2,
        analysis_region=None,
    ):
        """
        检查页面整体颜色是否发生变化，用于验证日夜模式切换

        :param action_callback: 执行模式切换的回调函数（如切换日夜模式的操作）
        :param brightness_threshold: 亮度变化阈值，超过此值认为发生了模式切换
        :param wait_time: 操作后等待时间（秒）
        :param analysis_region: 分析区域，格式为(x, y, width, height)，None表示全屏
        :return: True表示颜色发生了显著变化，False表示没有变化
        """
        logger.info("开始检查页面颜色模式变化")

        try:
            # 获取操作前的截图
            before_screenshot = self._take_screenshot_for_analysis("before_mode_change")
            if not before_screenshot:
                logger.error("获取操作前截图失败")
                return False

            # 分析操作前的亮度
            before_brightness = self._analyze_image_brightness(
                before_screenshot, analysis_region
            )
            logger.info(f"操作前页面平均亮度: {before_brightness:.2f}")

            # 执行模式切换操作
            if action_callback and callable(action_callback):
                logger.info("执行模式切换操作")
                action_callback()
            else:
                logger.warning("未提供模式切换操作回调函数")

            # 等待页面更新
            time.sleep(wait_time)

            # 获取操作后的截图
            after_screenshot = self._take_screenshot_for_analysis("after_mode_change")
            if not after_screenshot:
                logger.error("获取操作后截图失败")
                return False

            # 分析操作后的亮度
            after_brightness = self._analyze_image_brightness(
                after_screenshot, analysis_region
            )
            logger.info(f"操作后页面平均亮度: {after_brightness:.2f}")

            # 计算亮度变化
            brightness_change = abs(after_brightness - before_brightness)
            logger.info(f"亮度变化幅度: {brightness_change:.2f}")

            # 判断是否发生了显著变化
            if brightness_change >= brightness_threshold:
                logger.info(
                    f"检测到显著的颜色模式变化 (变化幅度: {brightness_change:.2f} >= {brightness_threshold})"
                )
                return True
            else:
                logger.info(
                    f"未检测到显著的颜色模式变化 (变化幅度: {brightness_change:.2f} < {brightness_threshold})"
                )
                return False

        except Exception as e:
            logger.error(f"检查颜色模式变化时出错: {str(e)}")
            return False
        finally:
            # 清理临时截图文件
            self._cleanup_analysis_screenshots()

    def _take_screenshot_for_analysis(self, identifier):
        """
        为颜色分析取截图

        :param identifier: 截图标识符
        :return: 截图文件路径，失败返回None
        """
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"color_analysis_{identifier}_{timestamp}.png"

            # 确保截图目录存在
            os.makedirs(ProjectPath.SCREENSHOT_PATH.value, exist_ok=True)

            # 文件完整路径
            screenshot_path = os.path.join(ProjectPath.SCREENSHOT_PATH.value, filename)

            # 获取并保存截图
            screenshot = self.driver.get_screenshot_as_png()
            with open(screenshot_path, "wb") as f:
                f.write(screenshot)

            logger.debug(f"已保存分析用截图: {filename}")
            return screenshot_path

        except Exception as e:
            logger.error(f"获取分析用截图失败: {str(e)}")
            return None

    def _analyze_image_brightness(self, image_path, analysis_region=None):
        """分析图像的平均亮度"""
        return self.image.analyze_brightness(image_path, analysis_region)

    def _analyze_image_color_distribution(self, image_path, analysis_region=None):
        """分析图像的颜色分布"""
        return self.image.analyze_color_distribution(image_path, analysis_region)

    def _cleanup_analysis_screenshots(self):
        """
        清理分析用的临时截图文件
        """
        try:
            screenshot_dir = ProjectPath.SCREENSHOT_PATH.value
            if os.path.exists(screenshot_dir):
                # 删除所有color_analysis开头的截图文件
                for filename in os.listdir(screenshot_dir):
                    if filename.startswith("color_analysis_"):
                        file_path = os.path.join(screenshot_dir, filename)
                        os.remove(file_path)
                        logger.debug(f"已删除临时截图文件: {filename}")
        except Exception as e:
            logger.warning(f"清理临时截图文件失败: {str(e)}")

    def check_day_night_mode_change(
        self, mode_switch_callback, current_mode="白天模式"
    ):
        """
        专门检查日夜模式切换的便捷方法

        :param mode_switch_callback: 模式切换回调函数
        :param current_mode: 当前模式，用于确定预期的变化方向
        :return: True表示模式切换成功，False表示切换失败
        """
        logger.info(f"检查日夜模式切换，当前模式: {current_mode}")

        # 根据当前模式设置不同的阈值
        # 从白天模式切换到夜间模式，亮度应该显著降低
        # 从夜间模式切换到白天模式，亮度应该显著提高
        if current_mode == "白天模式":
            threshold = 25  # 白天到夜间的阈值可以稍低
            logger.info("预期从白天模式切换到夜间模式，亮度应该降低")
        elif current_mode == "夜间模式":
            threshold = 25  # 夜间到白天的阈值
            logger.info("预期从夜间模式切换到白天模式，亮度应该提高")
        else:
            threshold = 30  # 默认阈值
            logger.info(f"未知的当前模式: {current_mode}，使用默认阈值")

        return self.check_color_mode_change(
            action_callback=mode_switch_callback,
            brightness_threshold=threshold,
            wait_time=3,  # 日夜模式切换可能需要更长的等待时间
        )

    def android_back_to_home(self):
        """
        安卓设备返回到主屏幕
        """
        try:
            self.driver.execute_script(
                "mobile: shell",
                {"command": "input keyevent 3"},  # KEYCODE_HOME
            )
            logger.info("返回到主屏幕")
        except Exception as e:
            logger.error(f"返回到主屏幕失败: {str(e)}")
            raise OperationFailedError(f"返回到主屏幕失败: {str(e)}")

    def android_input_keyevent(self, keyevent: str):
        """
        安卓设备输入按键事件
        :param keyevent: 按键名称或按键代码
        """
        keycode_map = {
            "播放/暂停": 85,
            "播放下一首": 87,
            "播放上一首": 88,
            "恢复播放": 126,
            "暂停播放": 127,
            "静音": 164,
        }

        # 如果是字符串，从映射表中获取对应的keycode
        if isinstance(keyevent, str):
            keycode = keycode_map.get(keyevent)
            if keycode is None:
                raise ValueError(f"无效的按键名称: {keyevent}")
        else:
            # 如果是数字，直接使用
            keycode = keyevent

        try:
            self.driver.execute_script(
                "mobile: shell", {"command": f"input keyevent {keycode}"}
            )
            logger.info(f"已发送按键事件: {keyevent}, keycode: {keycode}")
        except Exception as e:
            logger.error(f"发送按键事件失败: {str(e)}")
            raise OperationFailedError(f"发送按键事件失败: {str(e)}")

    def android_grant_permission_to_show_on_other_apps(self, app_package: str):
        """
        安卓设备授予显示在其他应用上权限
        :param app_package: 应用包名，如 com.example.app
        """
        if self.platform != self.ANDROID:
            logger.warning("仅支持安卓平台授予显示在其他应用上权限")
            return

        logger.info(f"为应用 {app_package} 授予显示在其他应用上的权限")

        try:
            # 使用 appops 命令授予 SYSTEM_ALERT_WINDOW 权限
            command = f"appops set {app_package} SYSTEM_ALERT_WINDOW allow"
            self.driver.execute_script("mobile: shell", {"command": command})
            logger.info(f"成功为 {app_package} 授予显示在其他应用上的权限")

        except Exception as e:
            logger.error(f"授予显示在其他应用上权限失败: {str(e)}")
            raise OperationFailedError(f"授予显示在其他应用上权限失败: {str(e)}")

    def page_elements_replace_package_names(
        self,
        elements_dict: dict,
        target_package_name: str = None,
        source_package_name: str = "com.example.demo",
    ) -> dict:
        """
        为定制测试包替换元素定位中包含的包名

        :param elements_dict: 页面元素字典，格式为 {element_name: [(strategy, locator), ...]}
        :param target_package_name: 目标包名，如果为 None 则从 Initializer 上下文中获取
        :param source_package_name: 源包名，默认为 "com.example.demo"
        :return: 替换后的元素字典
        """
        if not elements_dict:
            return elements_dict

        # 获取目标包名
        if target_package_name is None:
            from core.initializer import Initializer
            from utils.utils import get_worker_id

            try:
                worker_id = get_worker_id()
                initializer = Initializer.get_instance(worker_id)
                target_package_name = initializer.app_package
            except Exception as e:
                logger.warning(f"无法从Initializer获取包名: {str(e)}")
                target_package_name = None

            if not target_package_name:
                raise ValueError(
                    "无法获取目标包名，请确保已正确初始化框架或手动提供包名"
                )

        # 如果目标包名与源包名相同，则不需要替换
        if target_package_name == source_package_name:
            return elements_dict

        logger.info(
            f"开始为定制器中测试包替换元素定位器中的包名: {source_package_name} -> {target_package_name}"
        )

        replaced_elements = {}
        replacement_count = 0

        for element_name, locators in elements_dict.items():
            replaced_locators = []

            for strategy, locator_value in locators[:-1]:
                # 检查定位器值中是否包含源包名
                if (
                    isinstance(locator_value, str)
                    and source_package_name in locator_value
                ):
                    # 替换包名
                    new_locator_value = locator_value.replace(
                        source_package_name, target_package_name
                    )
                    replaced_locators.append((strategy, new_locator_value))
                    replacement_count += 1
                    logger.debug(
                        f"替换元素 {element_name}: {locator_value} -> {new_locator_value}"
                    )
                else:
                    # 保持原值
                    replaced_locators.append((strategy, locator_value))

            replaced_elements[element_name] = replaced_locators + locators[-1:]

        logger.info(f"包名替换完成，共替换了 {replacement_count} 个定位器")
        return replaced_elements

    def take_element_screenshot(
        self,
        locators: List[Tuple[str, str]],
        timeout: int = 5,
        save_path: str = None,
        identifier: str = None,
    ) -> str:
        """
        对指定元素进行截图
        :param locators: 定位器列表
        :param timeout: 超时时间
        :param save_path: 保存路径，如果为None则保存到默认截图目录
        :param identifier: 截图标识符
        :return: 截图文件路径
        """
        logger.info(f"开始对元素进行截图: {locators[-1]}")

        try:
            # 定位元素
            element = self.find_element(locators, timeout=timeout)

            # 生成文件名
            timestamp = datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )  # 添加微秒确保唯一性
            identifier_str = f"_{identifier}" if identifier else ""
            filename = f"element_screenshot_{timestamp}{identifier_str}.png"

            # 确定保存路径并确保使用绝对路径
            if save_path and os.path.exists(save_path):
                screenshot_dir = os.path.abspath(save_path)
            else:
                screenshot_dir = os.path.abspath(ProjectPath.SCREENSHOT_PATH.value)

            # 确保目录存在，使用更安全的方式
            try:
                os.makedirs(screenshot_dir, exist_ok=True)
            except OSError as dir_error:
                logger.warning(f"创建目录失败，尝试备用方案: {dir_error}")
                # 备用目录方案
                screenshot_dir = os.path.abspath("./temp_screenshots")
                os.makedirs(screenshot_dir, exist_ok=True)

            screenshot_path = os.path.join(screenshot_dir, filename)

            # 获取元素截图
            element_screenshot = element.screenshot_as_png

            # 使用重试机制保存截图
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    # 再次确保目录存在
                    os.makedirs(os.path.dirname(screenshot_path), exist_ok=True)

                    # 保存截图
                    with open(screenshot_path, "wb") as f:
                        f.write(element_screenshot)

                    # 验证文件是否真的被创建
                    if (
                        os.path.exists(screenshot_path)
                        and os.path.getsize(screenshot_path) > 0
                    ):
                        logger.info(f"元素截图已保存: {filename}")
                        return screenshot_path
                    else:
                        raise IOError(
                            f"截图文件创建失败或文件大小为0: {screenshot_path}"
                        )

                except (OSError, IOError) as save_error:
                    if attempt < max_retries - 1:
                        logger.warning(
                            f"保存截图失败，重试 {attempt + 1}/{max_retries}: {save_error}"
                        )
                        time.sleep(0.1 * (attempt + 1))  # 递增等待时间
                        # 生成新的文件名避免冲突
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                        filename = f"element_screenshot_{timestamp}{identifier_str}.png"
                        screenshot_path = os.path.join(screenshot_dir, filename)
                    else:
                        raise save_error

        except Exception as e:
            logger.error(f"元素截图失败: {str(e)}")
            self._take_error_screenshot(locators[0])
            raise OperationFailedError(f"元素截图失败: {str(e)}") from e

    def compare_images_ssim(self, img1_path: str, img2_path: str) -> float:
        """使用结构相似性指数比较两张图片"""
        try:
            return self.image.compare_ssim(img1_path, img2_path)
        except Exception as e:
            logger.error(f"比较图像相似度失败: {str(e)}")
            raise OperationFailedError(f"比较图像相似度失败: {str(e)}")

    def compare_element_screenshots(
        self,
        image_path1: str,
        image_path2: str,
        method: str = "ssim",
        threshold: float = 0.95,
    ) -> dict:
        """比较两个元素截图的相似度"""
        try:
            return self.image.compare_screenshots(
                image_path1, image_path2, method, threshold
            )
        except Exception as e:
            logger.error(f"比较截图相似度失败: {str(e)}")
            raise OperationFailedError(f"比较截图相似度失败: {str(e)}") from e

    def _calculate_image_hash(self, image) -> int:
        """计算图像的感知哈希值"""
        return self.image.calculate_hash(image)

    def check_element_ui_change(
        self,
        locators: List[Tuple[str, str]],
        action_callback=None,
        comparison_method: str = "ssim",
        similarity_threshold: float = 0.95,
        wait_time: float = 1.0,
        timeout: int = 5,
    ) -> dict:
        """
        检查元素UI变化的便捷方法
        :param locators: 定位器列表
        :param action_callback: 触发变化的操作回调函数
        :param comparison_method: 比较方法
        :param similarity_threshold: 相似度阈值
        :param wait_time: 操作后等待时间
        :param timeout: 元素查找超时时间
        :return: 包含变化检测结果的字典
        """
        logger.info(f"开始检查元素UI变化: {locators[-1]}")

        try:
            # 获取操作前的元素截图
            before_screenshot = self.take_element_screenshot(
                locators, timeout=timeout, identifier="before_change"
            )

            # 执行触发变化的操作
            if action_callback and callable(action_callback):
                logger.info("执行触发变化的操作")
                action_callback()
            else:
                logger.warning("未提供操作回调函数")

            # 等待UI更新
            if wait_time > 0:
                time.sleep(wait_time)

            # 获取操作后的元素截图
            after_screenshot = self.take_element_screenshot(
                locators, timeout=timeout, identifier="after_change"
            )

            # 比较截图相似度
            comparison_result = self.compare_element_screenshots(
                before_screenshot,
                after_screenshot,
                method=comparison_method,
                threshold=similarity_threshold,
            )

            # 构建结果
            result = {
                "element_locator": locators[-1],
                "before_screenshot": before_screenshot,
                "after_screenshot": after_screenshot,
                "comparison_result": comparison_result,
                "has_changed": not comparison_result["is_similar"],
                "similarity": comparison_result["similarity"],
            }

            if result["has_changed"]:
                logger.info(f"检测到元素UI变化，相似度: {result['similarity']:.4f}")
            else:
                logger.info(f"未检测到元素UI变化，相似度: {result['similarity']:.4f}")

            return result

        except Exception as e:
            logger.error(f"检查元素UI变化失败: {str(e)}")
            raise OperationFailedError(f"检查元素UI变化失败: {str(e)}") from e
