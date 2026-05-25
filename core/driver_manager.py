import threading
from appium import webdriver
from appium.options.android import UiAutomator2Options
from appium.options.ios import XCUITestOptions
from core.logger import app_logger as logger


class DriverManager:
    _instances = {}
    _lock = threading.Lock()

    def __init__(
        self, worker_id: str, config, platform, app, device, port, app_package
    ):
        """初始化 DriverManager 实例"""
        self.worker_id = worker_id
        self.config = config
        self.platform = platform.value
        self.app = app.value
        self.device = device
        self.port = port
        self.app_package = app_package
        self.driver = None
        self.wda_manager = None

    @classmethod
    def get_instance(cls, worker_id: str):
        try:
            return cls._instances[worker_id]
        except KeyError:
            raise Exception(f"Worker {worker_id} 未初始化 Driver，请先初始化框架")

    @classmethod
    def initialize(
        cls, worker_id: str, config, platform, app, device, port, app_package
    ):
        """初始化并返回 driver manager 实例"""
        with cls._lock:
            if worker_id in cls._instances:
                logger.info(f"Worker {worker_id} 的 Driver 已存在")
                return cls._instances[worker_id]

            logger.info(f"Worker {worker_id} 开始初始化 Driver")
            instance = cls(worker_id, config, platform, app, device, port, app_package)
            instance.driver = instance.create_driver()
            cls._instances[worker_id] = instance
            logger.info(f"Worker {worker_id} 初始化 Driver 成功")
            return instance

    @classmethod
    def cleanup(cls, worker_id: str):
        with cls._lock:
            if worker_id in cls._instances:
                logger.info(f"清理 Worker {worker_id} 的 Driver")
                instance = cls._instances[worker_id]
                instance.quit()
                del cls._instances[worker_id]

    def desired_caps(self):
        if self.platform.lower() == "android":
            desired_caps = {
                "platformName": self.config.get(f"{self.platform}.platformName"),
                "automationName": self.config.get(f"{self.platform}.automationName"),
                "udid": self.device.udid,
                "deviceName": self.device.udid,
                # "deviceName": self.config.get(f"device.{self.device}"),
                "appPackage": self.config.get(f"{self.app}.android.appPackage")
                if self.app_package == ""
                else self.app_package,
                "locale": self.config.get("appium.locale"),
                "timeout": self.config.get("appium.timeout"),
                "autoGrantPermissions": self.config.get("appium.autoGrantPermissions"),
                "noReset": self.config.get("appium.noReset"),
                "autoAcceptAlerts": True,
                "appWaitActivity": "*",  # 等待任何活动，而不是特定活动
                # "unlockType": "password",
                # "unlockKey": "111111",
            }
        elif self.platform.lower() == "ios":
            desired_caps = {
                "platformName": self.config.get(f"{self.platform}.platformName"),
                "automationName": self.config.get(f"{self.platform}.automationName"),
                "udid": self.device.udid,
                "deviceName": self.device.udid,
                "platformVersion": "18.6.0",
                "bundleId": self.config.get(f"{self.app}.ios.bundleId"),
                "autoAcceptAlerts": True,
                "webDriverAgentUrl": "http://127.0.0.1:8200",
                "preventWDAAttachments": True,
                # "showXcodeLog": True,
                # "autoDismissAlerts": True,
                # "noReset": self.config.get("appium.noReset"),
                # "usePrebuiltWDA": True,
                # "wdaLocalPort": 8200,
            }
        return desired_caps

    def create_driver(self):
        """创建并返回 WebDriver 实例"""
        try:
            appium_server_url = (
                self.config.get("appium.server_url") + ":" + str(self.port)
            )
            logger.info(
                f"Worker {self.worker_id} 连接到 Appium Server: {appium_server_url}"
            )

            options_dict = {
                "android": UiAutomator2Options,
                "ios": XCUITestOptions,
            }

            if self.platform.lower() == "ios":
                self._setup_wda()

            desired_caps = self.desired_caps()

            options = options_dict[self.platform]().load_capabilities(desired_caps)
            driver = webdriver.Remote(
                appium_server_url,
                options=options,
            )
            driver.implicitly_wait(6)

            return driver

        except Exception as e:
            logger.error(f"Worker {self.worker_id} 创建 WebDriver 实例失败: {str(e)}")
            raise

    def _setup_wda(self):
        """设置和启动 WDA"""
        from core.wda_manager import WDAManager

        port = 8200

        try:

            logger.info(
                f"Worker {self.worker_id} 设置 WDA - 设备: {self.device.udid}, 端口: {port}"
            )

            # 获取或创建 WDA 管理器
            self.wda_manager = WDAManager.get_instance(
                device_udid=self.device.udid, port=port
            )

            logger.info(f"Worker {self.worker_id} 启动 WDA...")
            if not self.wda_manager.start(enable_health_check=True):
                logger.error(f"Worker {self.worker_id} WDA 启动失败")
                return False

            return True

        except Exception as e:
            logger.error(f"Worker {self.worker_id} 设置 WDA 失败: {e}")
            return False

    def quit(self):
        self.driver.quit()
