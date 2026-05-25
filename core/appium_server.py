import subprocess
import time
import socket
import requests
from typing import Optional
from core.logger import app_logger as logger
import threading


class AppiumServer:
    _instances = {}
    _lock = threading.Lock()

    def __init__(self, worker_id: str, port: int = 4723):
        self.worker_id = worker_id
        self.port = port
        self.process: Optional[subprocess.Popen] = None
        self._instance_lock = threading.Lock()

    @classmethod
    def get_instance(cls, worker_id: str):
        if worker_id not in cls._instances:
            raise Exception(f"Worker {worker_id} 未初始化 Appium Server")
        return cls._instances[worker_id]

    @classmethod
    def initialize(cls, worker_id: str, port: int = None):
        with cls._lock:
            if worker_id in cls._instances:
                return cls._instances[worker_id]
            if port is None:
                port = cls.get_unused_port()
            instance = cls(worker_id, port)
            cls._instances[worker_id] = instance
            return instance

    @classmethod
    def cleanup(cls, worker_id: str):
        with cls._lock:
            if worker_id in cls._instances:
                instance = cls._instances[worker_id]
                instance.stop()
                del cls._instances[worker_id]

    def start(self) -> bool:
        """启动 Appium Server"""
        with self._instance_lock:
            if self.is_running():
                logger.warning(
                    f"Worker {self.worker_id} 的 Appium Server 已经在 {self.host}:{self.port} 运行"
                )
                return True

            try:
                command = f"appium -p {self.port} --use-plugins=images --allow-cors --allow-insecure adb_shell"
                self.process = subprocess.Popen(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    shell=True,
                )

                retry_count = 5
                retry_interval = 2
                for i in range(retry_count):
                    time.sleep(retry_interval)
                    if self.is_running():
                        logger.info(
                            f"Worker {self.worker_id} 的 Appium Server 成功启动在 {self.host}:{self.port}"
                        )
                        return True
                    logger.warning(
                        f"等待 Worker {self.worker_id} 的 Appium Server 启动，重试 {i + 1}/{retry_count}"
                    )

                logger.error(f"Worker {self.worker_id} 的 Appium Server 启动超时")
                return False
            except Exception as e:
                logger.error(
                    f"Worker {self.worker_id} 启动 Appium Server 失败: {str(e)}"
                )
                return False

    def stop(self) -> None:
        """停止 Appium Server"""
        with self._instance_lock:
            if self.process:
                try:
                    self.process.terminate()
                    self.process.wait(timeout=5)  # 等待进程终止，最多5秒
                except subprocess.TimeoutExpired:
                    self.process.kill()  # 如果进程没有及时终止，强制结束
                self.process = None
                logger.info(
                    f"Worker {self.worker_id} 的 Appium Server 在 {self.host}:{self.port} 已停止"
                )
            else:
                logger.info(
                    f"Worker {self.worker_id} 使用外部 Appium 服务，不执行停止操作"
                )

    def is_running(self) -> bool:
        """检查 Appium Server 是否正在运行"""
        try:
            # 首先检查默认端口 4723 是否有 Appium 服务运行
            if self.port != 4723:
                try:
                    response = requests.get(f"http://{self.host}:4723/status", timeout=2)
                    if response.status_code == 200:
                        self.port = 4723  # 切换到默认端口
                        return True
                except requests.RequestException:
                    pass
            
            # 检查当前端口的服务器状态
            response = requests.get(f"http://{self.host}:{self.port}/status", timeout=2)
            return response.status_code == 200
        except requests.RequestException:
            return False
        except Exception as e:
            logger.error(
                f"检查 Worker {self.worker_id} 的 Appium Server 状态失败: {str(e)}"
            )
            return False

    @property
    def host(self) -> str:
        """返回服务器主机地址"""
        return "127.0.0.1"

    @staticmethod
    def get_unused_port() -> int:
        """获取一个未使用的端口"""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("", 0))
            s.listen(1)
            port = s.getsockname()[1]
            return port
