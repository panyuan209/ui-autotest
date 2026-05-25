import threading

from core.logger import app_logger as logger
from core.enums import Env, Platform, App
from core.config import ConfigLoader
from core.device_manager import DeviceManager
from core.appium_server import AppiumServer
from core.driver_manager import DriverManager
from core.element_loader import ElementLoader
from utils.db_client import DBClient


class Initializer:
    _instances = {}
    _lock = threading.Lock()

    def __new__(cls, worker_id: str, *args, **kwargs):
        if cls._instances.get(worker_id):
            return cls._instances[worker_id]
        with cls._lock:
            if cls._instances.get(worker_id):
                return cls._instances[worker_id]
            cls._instances[worker_id] = super().__new__(cls)
            return cls._instances[worker_id]

    def __init__(
        self,
        worker_id: str,
        env: Env = Env.TEST,
        app: App = App.DEMO,
        app_package: str = "",
        app_version: str = "",
        platform: Platform = Platform.ANDROID,
        devices: list[str] = ["default"],
    ):
        # 避免重复初始化
        if hasattr(self, "initialized") and self.initialized:
            return

        self.worker_id = worker_id
        self.env = env
        self.platform = platform
        self.app = app
        self.app_version = app_version
        self.devices = devices
        self.app_package = app_package

        self.config = None
        self.device = None
        self.appium_server = None
        self.driver = None
        self.element_loader = None
        self.data_factory = None

        self.initialize()
        self.initialized = True

    def initialize(self):
        self.config = self._get_config()

        self.device = self._get_device()
        self.appium_server = self._get_appium_server()
        self.driver = self._get_driver()
        self.element_loader = self._get_element_loader()

        if self.platform.value.lower() == "android" and self.app_package == "":
            self.app_package = self.config.get(f"{self.app.value}.android.appPackage")
        elif self.platform.value.lower() == "android" and self.app_package:
            # 如果传入了 app_package，则不使用配置文件中的包名
            logger.info(
                f"{self.worker_id} 使用传入的 app_package: {self.app_package}，而不是配置文件中的包名"
            )
        else:
            self.app_package = self.config.get(f"{self.app.value}.ios.bundleId")
            self.tunnel_manager = (
                self._open_ios_tunnel() if self.device.os_version >= 17 else None
            )

        self._set_execute_msg()

        return self

    @classmethod
    def get_instance(cls, worker_id: str):
        try:
            return cls._instances[worker_id]
        except KeyError:
            raise Exception("未初始化, 请先初始化框架")

    def _get_config(self):
        """获取配置信息"""
        config = ConfigLoader(self.env)
        logger.info(f"{self.worker_id} 加载 [{self.env}] 环境配置")
        return config

    def _set_execute_msg(self):
        """设置执行信息"""
        self.config["execute_msg"] = {
            "worker_id": self.worker_id,
            "platform": self.platform.value,
            "app": self.app.value,
            "app_version": self.app_version,
            "devices": self.device,
            "env": self.env.value,
            "app_package": self.app_package,
            "tunnel_host": None
            if self.platform != Platform.IOS or self.device.os_version < 17
            else self.tunnel_manager.tunnel_host,
            "tunnel_port": None
            if self.platform != Platform.IOS or self.device.os_version < 17
            else self.tunnel_manager.tunnel_port,
        }
        logger.info("设置执行信息完成")

    def _open_ios_tunnel(self):
        """打开 iOS 隧道"""

        try:
            from utils.ios17_perf import (
                TunnelManager,
            )

            tunnel_manager = TunnelManager()
            # logger.debug("正在建立隧道连接...")
            tunnel_success = tunnel_manager.get_tunnel()

            if not tunnel_success:
                logger.error("无法建立隧道连接")
                return None

            logger.debug(
                f"ios 隧道连接成功建立: {tunnel_manager.tunnel_host}:{tunnel_manager.tunnel_port}"
            )
            return tunnel_manager
        except Exception as e:
            logger.error(f"打开 iOS 隧道失败: {str(e)}")

    def _get_device(self):
        """获取设备管理器实例"""
        device_manager = DeviceManager(
            self.worker_id, self.config, self.devices, self.platform
        )
        device_info = device_manager.get_device()
        return device_info

    def _get_appium_server(self):
        """为当前 worker 启动独立的 Appium Server"""
        port = AppiumServer.get_unused_port()
        appium_server = AppiumServer.initialize(self.worker_id, port)
        if not appium_server.start():
            raise Exception(
                f"Worker {self.worker_id} 启动 Appium Server 失败，端口: {port}"
            )
        return appium_server

    def _get_driver(self):
        """初始化并获取 driver 实例"""
        driver_manager = DriverManager.initialize(
            self.worker_id,
            self.config,
            self.platform,
            self.app,
            self.device,
            self.appium_server.port,
            self.app_package,
        )

        return driver_manager.driver

    def _get_element_loader(self):
        """初始化并获取元素加载器"""
        element_loader = ElementLoader(
            self.worker_id,
            self.app,
            self.platform,
            self.app_version,
        )
        logger.info(f"{self.worker_id} 进程 初始化 元素加载器完成")
        return element_loader

    def cleanup(self):
        """清理资源"""
        try:
            DriverManager.cleanup(self.worker_id)
        except Exception as e:
            logger.error(f"清理 Worker {self.worker_id} 的 Driver 失败: {str(e)}")

        try:
            AppiumServer.cleanup(self.worker_id)
        except Exception as e:
            logger.error(
                f"停止 Worker {self.worker_id} 的 Appium Server 失败: {str(e)}"
            )

        try:
            # 清理设备管理器
            DeviceManager.cleanup(self.worker_id)
        except Exception as e:
            logger.error(f"清理 Worker {self.worker_id} 的设备管理器失败: {str(e)}")

        try:
            DBClient.cleanup_all()
        except Exception as e:
            logger.error(f"清理 Worker {self.worker_id} 的数据库连接失败: {str(e)}")

        try:
            ElementLoader.cleanup(self.worker_id)
        except Exception as e:
            logger.error(f"清理 Worker {self.worker_id} 的元素加载器失败: {str(e)}")

        with self._lock:
            if self.worker_id in self._instances:
                del self._instances[self.worker_id]

        if self.platform == Platform.IOS and self.tunnel_manager:
            try:
                self.tunnel_manager.close_tunnel()
                logger.info(f"Worker {self.worker_id} 的 iOS 隧道已关闭")
            except Exception as e:
                logger.error(f"关闭 iOS 隧道失败: {str(e)}")

        logger.info(f"清理 Worker {self.worker_id} 的资源完成")
