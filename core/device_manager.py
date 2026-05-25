from queue import Queue
import subprocess
import threading
from typing import Optional, Set
from core.logger import app_logger as logger
from pydantic import BaseModel


class DeviceInfo(BaseModel):
    udid: str
    provider: str
    platform: str
    os_version: Optional[float] = None
    remote_url: Optional[str] = None


class DevicePool:
    def __init__(self):
        self._available_devices = Queue()
        self._inuse_devices: Set[str] = set()
        self._lock = threading.Lock()

    def add_device(self, device_info: DeviceInfo) -> None:
        with self._lock:
            self._available_devices.put(device_info)

    def get_device(self) -> Optional[DeviceInfo]:
        with self._lock:
            # 遍历队列中的所有设备,找到一个未使用的设备
            available_devices = []
            try:
                while not self._available_devices.empty():
                    device = self._available_devices.get_nowait()
                    available_devices.append(device)

                # 找到第一个未被使用的设备
                for device in available_devices:
                    if device.udid not in self._inuse_devices:
                        self._inuse_devices.add(device.udid)
                        # 将其他设备放回队列
                        for other_device in available_devices:
                            if other_device != device:
                                self._available_devices.put(other_device)
                        return device

                # 如果所有设备都在使用中,将设备放回队列并返回None
                for device in available_devices:
                    self._available_devices.put(device)
                return None

            except Queue.Empty:
                return None

    def release_device(self, device_info: DeviceInfo) -> None:
        with self._lock:
            self._inuse_devices.remove(device_info.udid)
            self._available_devices.put(device_info)

    def get_device_count(self) -> tuple:
        return (self._available_devices.qsize(), len(self._inuse_devices))


class DeviceManager:
    _instances = {}
    _lock = threading.Lock()

    def __new__(
        cls,
        worker_id: str,
        config,
        devices: list[str] = ["default"],
        platform: str = "Android",
    ):
        with cls._lock:
            if worker_id not in cls._instances:
                cls._instances[worker_id] = super().__new__(cls)
            return cls._instances[worker_id]

    def __init__(
        self,
        worker_id: str,
        config,
        devices: list[str] = ["default"],
        platform: str = "Android",
    ):
        # 避免重复初始化
        if hasattr(self, "initialized") and self.initialized:
            return

        self.worker_id = worker_id
        self.config = config
        self.devices = devices
        self.platform = platform.value if hasattr(platform, "value") else platform
        self.device_pool = DevicePool()
        self.stf_client = None
        self._lock = threading.Lock()
        self.init_device_pool()
        self.initialized = True
        logger.info(
            f"DeviceManager初始化完成 - worker: {self.worker_id}, 平台: {self.platform}"
        )

    def _get_connected_android_devices(self) -> list[str]:
        try:
            result = subprocess.run(["adb", "devices"], capture_output=True, text=True)
            if result.returncode != 0:
                logger.error(f"Failed to execute adb devices: {result.stderr}")
                return []

            devices = []
            for line in result.stdout.strip().split("\n")[
                1:
            ]:  # Skip the first line (List of devices attached)
                if line.strip():
                    device_id = line.split()[0]
                    devices.append(device_id)
            return devices
        except Exception as e:
            logger.error(f"Error executing adb devices: {str(e)}")
            return []

    def _get_connected_ios_devices(self) -> list[str]:
        try:
            result = subprocess.run(
                ["idevice_id", "-l"], capture_output=True, text=True
            )
            if result.returncode != 0:
                logger.error(f"Failed to execute idevice_id -l: {result.stderr}")
                return []

            devices = result.stdout.strip().split("\n")
            return [d for d in devices if d.strip()]  # 过滤空行
        except Exception as e:
            logger.error(f"Error executing idevice_id -l: {str(e)}")
            return []

    def _get_ios_device_version(self, udid: str) -> Optional[float]:
        """
        获取iOS设备的系统版本

        Args:
            udid: 设备UDID

        Returns:
            Optional[float]: iOS系统版本，例如17.0, 18.3等
        """
        try:
            result = subprocess.run(
                ["ideviceinfo", "-u", udid, "-k", "ProductVersion"],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                logger.error(f"获取设备 {udid} 版本信息失败: {result.stderr}")
                return None

            version_str = result.stdout.strip()
            # 将版本字符串 (例如 "17.4.1") 转换为浮点数 (17.4)
            if version_str and "." in version_str:
                major_minor = ".".join(version_str.split(".")[:2])
                try:
                    return float(major_minor)
                except ValueError:
                    logger.error(f"无法解析iOS版本号: {version_str}")

            return None
        except Exception as e:
            logger.error(f"获取iOS设备版本时出错: {str(e)}")
            return None

    def _get_device_id_from_config(self, device_name: str) -> Optional[str]:
        """
        从配置文件中查找设备名称对应的设备ID

        Args:
            device_name: 设备名称，例如 "huawei", "iphone13" 等

        Returns:
            Optional[str]: 设备ID，如果没有找到则返回 None
        """
        try:
            device_id = self.config.get(f"devices.{device_name}")
            if device_id:
                logger.info(f"在配置中找到设备 {device_name} 的ID: {device_id}")
                return device_id
            else:
                logger.warning(f"未在配置中找到设备 {device_name} 的ID")
                return None
        except Exception as e:
            logger.error(f"获取设备 {device_name} ID时出错: {str(e)}")
            return None

    def _is_device_connected(self, device_id: str) -> bool:
        """
        检查指定设备ID是否已连接

        Args:
            device_id: 设备ID

        Returns:
            bool: 设备是否已连接
        """
        if self.platform.lower() == "android":
            connected_devices = self._get_connected_android_devices()
        elif self.platform.lower() == "ios":
            connected_devices = self._get_connected_ios_devices()
        else:
            logger.error(f"不支持的平台: {self.platform}")
            return False

        is_connected = device_id in connected_devices
        if is_connected:
            logger.info(f"设备 {device_id} 已连接")
        else:
            logger.warning(f"设备 {device_id} 未连接")
        return is_connected

    def init_device_pool(self) -> None:
        with self._lock:
            if self.config.get("global.local_mode"):
                # 首先检查是否有指定的设备
                specified_devices = []
                for device_name in self.devices:
                    if (
                        device_name.lower() == "default"
                        or device_name.lower() == "auto"
                    ):
                        break

                    device_id = self._get_device_id_from_config(device_name)
                    if device_id and self._is_device_connected(device_id):
                        os_version = None
                        if self.platform.lower() == "ios":
                            os_version = self._get_ios_device_version(device_id)
                            logger.info(f"iOS设备 {device_id} 系统版本: {os_version}")

                        device = DeviceInfo(
                            udid=device_id,
                            provider="local",
                            platform=self.platform,
                            os_version=os_version,
                        )
                        specified_devices.append(device)
                        logger.info(
                            f"添加指定的 {self.platform} 设备 {device_name}({device_id}) 到设备池"
                        )

                # 如果找到了指定的设备，直接使用
                if specified_devices:
                    for device in specified_devices:
                        self.device_pool.add_device(device)
                    return

                # 如果没有找到指定的设备，则使用所有连接的设备
                logger.warning("未找到指定的设备或指定的设备未连接，将使用所有可用设备")

                if self.platform.lower() == "android":
                    connected_devices = self._get_connected_android_devices()
                elif self.platform.lower() == "ios":
                    connected_devices = self._get_connected_ios_devices()
                else:
                    logger.error(f"不支持的平台: {self.platform}")
                    return

                if not connected_devices:
                    logger.error(f"未找到本地{self.platform}设备")
                    return

                for device_id in connected_devices:
                    os_version = None
                    if self.platform.lower() == "ios":
                        os_version = self._get_ios_device_version(device_id)
                        logger.info(f"iOS设备 {device_id} 系统版本: {os_version}")

                    device = DeviceInfo(
                        udid=device_id,
                        provider="local",
                        platform=self.platform,
                        os_version=os_version,
                    )
                    self.device_pool.add_device(device)
                    logger.info(f"添加 {self.platform} 设备 {device.udid} 到设备池")
            else:
                logger.error(f"没找到本地{self.platform}设备")

    @classmethod
    def get_instance(cls, worker_id: str):
        try:
            return cls._instances[worker_id]
        except KeyError:
            raise Exception(f"设备管理器 {worker_id} 未初始化")

    @classmethod
    def cleanup(cls, worker_id: str):
        with cls._lock:
            if worker_id in cls._instances:
                del cls._instances[worker_id]
                logger.info(f"清理设备管理器 {worker_id}")

    def get_device(self):
        with self._lock:
            # 获取所有可用设备
            available_devices = []
            while not self.device_pool._available_devices.empty():
                device = self.device_pool._available_devices.get_nowait()
                available_devices.append(device)

            if not available_devices:
                logger.error(f"{self.worker_id} 无法获取 {self.platform} 设备")
                return None

            # 检查是否有指定设备，并且已经被添加到设备池中
            selected_device = None
            for device_name in self.devices:
                if device_name.lower() == "default" or device_name.lower() == "auto":
                    break

                device_id = self._get_device_id_from_config(device_name)
                if device_id:
                    # 在可用设备中查找指定的设备
                    for device in available_devices:
                        if device.udid == device_id:
                            selected_device = device
                            logger.info(
                                f"{self.worker_id} 使用指定的 {self.platform} 设备 {device_name}({device_id})"
                            )
                            break

                if selected_device:
                    break

            # 如果没有找到指定设备，则按照原来的逻辑选择一个可用设备
            if not selected_device:
                # 根据 worker_id 选择设备
                # 从 worker_id 提取数字用于设备选择
                worker_num = 0
                if "_" in self.worker_id:  # 例如 "gw0_android"
                    prefix = self.worker_id.split("_")[0]
                    if prefix.startswith("gw") and prefix[2:].isdigit():
                        worker_num = int(prefix[2:])
                elif self.worker_id.startswith("gw") and self.worker_id[2:].isdigit():
                    worker_num = int(self.worker_id[2:])

                device_index = worker_num % len(available_devices)
                selected_device = available_devices[device_index]
                logger.info(
                    f"{self.worker_id} 使用 {self.platform} 设备: {selected_device.udid}"
                )

            # 将其他设备放回队列
            for device in available_devices:
                if device != selected_device:
                    self.device_pool._available_devices.put(device)

            return selected_device
