import subprocess
import time
import requests
import os
import threading
from typing import Optional, Dict, Any
from core.logger import app_logger as logger


class WDAManager:
    _instances: Dict[str, "WDAManager"] = {}
    _lock = threading.Lock()

    def __init__(
        self,
        device_udid: str,
        port: int = 8200,
    ):
        """
        初始化 WDA 管理器

        Args:
            device_udid: 设备 UDID
            port: WDA 端口号
            wda_project_path: WDA 项目路径
        """
        self.device_udid = device_udid
        self.wda_port = 8100
        self.iproxy_port = port
        self.wda_project_path = self._find_wda_project()

        self.wda_process: Optional[subprocess.Popen] = None
        self.iproxy_process: Optional[subprocess.Popen] = None
        self._is_running = False
        self._health_check_thread: Optional[threading.Thread] = None
        self._stop_health_check = threading.Event()
        self._wda_ready = threading.Event()

    @classmethod
    def get_instance(cls, device_udid: str, port: int = 8200) -> "WDAManager":
        """获取或创建 WDA 管理器实例"""
        key = f"{device_udid}_{port}"

        with cls._lock:
            if key not in cls._instances:
                cls._instances[key] = cls(device_udid, port)
            return cls._instances[key]

    @classmethod
    def cleanup_instance(cls, device_udid: str, port: int = 8200):
        """清理指定的 WDA 管理器实例"""
        key = f"{device_udid}_{port}"

        with cls._lock:
            if key in cls._instances:
                instance = cls._instances[key]
                instance.stop()
                del cls._instances[key]
                logger.info(f"已清理 WDA 实例: {key}")

    def _find_wda_project(self) -> str:
        """自动查找 WDA 项目路径"""
        possible_paths = [
            "~/.appium/node_modules/appium-xcuitest-driver/node_modules/appium-webdriveragent",
        ]
        try:
            for path in possible_paths:
                expanded_path = os.path.expanduser(path)
                project_file = os.path.join(expanded_path, "WebDriverAgent.xcodeproj")
                if os.path.exists(project_file):
                    logger.info(f"找到 WDA 项目: {project_file}")
                    return project_file
        except Exception as e:
            logger.error(f"查找 WDA 项目时出错: {e}")

    def cleanup_existing_processes(self) -> bool:
        """清理已存在的相关进程"""
        try:
            logger.info(
                f"清理设备 {self.device_udid} 端口 {self.iproxy_port} 的现有进程..."
            )

            # 清理指定端口的 iproxy 进程
            try:
                subprocess.run(
                    ["pkill", "-f", f"iproxy.*{self.device_udid}.*{self.iproxy_port}"],
                    capture_output=True,
                    timeout=10,
                )
            except subprocess.TimeoutExpired:
                logger.warning("清理 iproxy 进程超时")

            # 清理该设备的 WebDriverAgent 进程
            try:
                subprocess.run(
                    ["pkill", "-f", f"WebDriverAgentRunner.*{self.device_udid}"],
                    capture_output=True,
                    timeout=10,
                )
            except subprocess.TimeoutExpired:
                logger.warning("清理 WebDriverAgent 进程超时")

            # 强制清理占用端口的进程
            self._kill_port_process(self.iproxy_port)

            time.sleep(3)
            logger.info("进程清理完成")
            return True

        except Exception as e:
            logger.error(f"清理进程时出错: {e}")
            return False

    def _kill_port_process(self, port: int):
        """强制关闭占用指定端口的进程"""
        try:
            result = subprocess.run(
                ["lsof", "-ti", f":{port}"], capture_output=True, text=True, timeout=5
            )

            if result.stdout.strip():
                pids = result.stdout.strip().split("\n")
                for pid in pids:
                    try:
                        subprocess.run(
                            ["kill", "-9", pid], capture_output=True, timeout=5
                        )
                        logger.info(f"强制关闭进程 {pid} (端口 {port})")
                    except Exception:
                        pass
        except Exception as e:
            logger.debug(f"清理端口 {port} 时出错: {e}")

    def _build_wda_if_needed(self) -> bool:
        """如果需要，先构建 WDA 项目"""
        try:
            project_file = self.wda_project_path
            build_dir = os.path.join(os.path.dirname(project_file), "build")

            # 检查是否已经构建过
            if os.path.exists(build_dir):
                logger.debug("WDA 项目已构建")
                return True

            logger.info("首次构建 WDA 项目...")
            build_cmd = [
                "xcodebuild",
                "-project",
                project_file,
                "-scheme",
                "WebDriverAgentRunner",
                "-destination",
                f"id={self.device_udid}",
                "-allowProvisioningUpdates",
                "IPHONEOS_DEPLOYMENT_TARGET=12.0",
                "CODE_SIGN_IDENTITY=",
                "PROVISIONING_PROFILE=",
                "build-for-testing",
            ]

            result = subprocess.run(
                build_cmd, capture_output=True, text=True, timeout=300
            )

            if result.returncode == 0:
                logger.info("WDA 项目构建成功")
                return True
            else:
                logger.error(f"WDA 项目构建失败: {result.stderr}")
                return False

        except Exception as e:
            logger.error(f"构建 WDA 项目时出错: {e}")
            return False

    def _monitor_wda_output(self):
        """监控 WDA 输出日志"""
        if not self.wda_process:
            return

        wda_started = False  # 标记 WDA 是否已启动成功

        try:
            for line in iter(self.wda_process.stdout.readline, b""):
                if not line:
                    break

                line_str = line.decode("utf-8").strip()
                if line_str:
                    if "ServerURLHere" in line_str:
                        logger.debug(f"WDA: {line_str}")
                        logger.info("WDA 服务器启动成功")
                        self._wda_ready.set()  # 通知 WDA 已准备就绪
                        wda_started = True
                        # 继续监控一小段时间以捕获可能的错误
                        continue
                    elif not wda_started:
                        # 只在 WDA 未启动成功前输出日志
                        if "error" in line_str.lower() or "failed" in line_str.lower():
                            logger.warning(f"WDA 警告: {line_str}")
                        else:
                            logger.debug(f"WDA: {line_str}")
                    else:
                        # WDA 已启动成功，只输出错误相关的日志
                        if any(
                            keyword in line_str.lower()
                            for keyword in ["error", "failed", "exception", "crash"]
                        ):
                            logger.warning(f"WDA 运行时警告: {line_str}")

        except Exception as e:
            logger.debug(f"WDA 输出监控出错: {e}")

    def start_wda(self) -> bool:
        """启动 WebDriverAgent"""
        try:
            project_file = self.wda_project_path
            if not project_file:
                logger.error("未找到 WDA 项目路径，无法启动 WDA")
                return False

            # 先检查是否需要构建
            if not self._build_wda_if_needed():
                logger.error("WDA 项目构建失败")
                return False

            # 重置 WDA 就绪事件
            self._wda_ready.clear()

            cmd = [
                "xcodebuild",
                "-project",
                project_file,
                "-scheme",
                "WebDriverAgentRunner",
                "-destination",
                f"id={self.device_udid}",
                "-allowProvisioningUpdates",
                "IPHONEOS_DEPLOYMENT_TARGET=12.0",
                "CODE_SIGN_IDENTITY=",
                "PROVISIONING_PROFILE=",
                "test-without-building",
            ]

            logger.info(f"启动 WDA: {' '.join(cmd)}")

            self.wda_process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )

            # 启动输出监控线程
            monitor_thread = threading.Thread(
                target=self._monitor_wda_output, daemon=True
            )
            monitor_thread.start()

            success = self._test_connection()

            return success

        except Exception as e:
            logger.error(f"启动 WDA 失败: {e}")
            return False

    def start_iproxy(self) -> bool:
        """启动 iproxy 端口转发"""
        try:
            cmd = [
                "iproxy",
                "-u",
                self.device_udid,
                f"{self.iproxy_port}:{self.wda_port}",
            ]

            logger.info(f"启动端口转发: {' '.join(cmd)}")

            self.iproxy_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                preexec_fn=os.setsid,
            )

            # 等待端口转发建立
            time.sleep(3)

            # 检查连接是否成功
            if self.iproxy_process.poll() is None:
                logger.info(f"端口转发成功: {self.iproxy_port} -> {self.wda_port}")

                # 测试端口转发是否正常工作
                import socket

                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(5)
                try:
                    result = sock.connect_ex(("127.0.0.1", self.iproxy_port))
                    sock.close()
                    if result == 0:
                        logger.info("端口转发连接测试成功")
                        return True
                    else:
                        logger.warning("端口转发连接测试失败")
                        return False
                except Exception as e:
                    logger.debug(f"端口连接测试出错: {e}")
                    sock.close()
                    return True  # 继续尝试，可能是 WDA 还没启动
            else:
                logger.error("iproxy 进程启动失败")
                return False

        except Exception as e:
            logger.error(f"启动 iproxy 失败: {e}")
            return False

    def _test_connection(self, max_retries: int = 15) -> bool:
        """测试 WDA 连接"""
        logger.info("等待 WDA 启动...")

        # 先等待监控线程检测到 WDA 启动成功，或者超时
        if self._wda_ready.wait(timeout=120):  # 等待最多 120 秒
            logger.info("监控线程检测到 WDA 启动成功，开始连接测试...")
            # 给 WDA 一点时间完全启动
            time.sleep(3)
        else:
            logger.warning("未检测到 WDA 启动成功信号，继续尝试连接...")
            time.sleep(10)  # 如果没有检测到启动信号，等待一段时间再试

        logger.info("测试 WDA 连接...")

        for attempt in range(max_retries):
            try:
                response = requests.get(
                    f"http://127.0.0.1:{self.iproxy_port}/status", timeout=10
                )

                if response.status_code == 200:
                    logger.info(f"WDA 连接成功 (端口 {self.iproxy_port})")
                    logger.debug(f"状态响应: {response.text[:200]}...")
                    return True

            except requests.exceptions.ConnectionError as e:
                logger.debug(f"连接测试 {attempt + 1}/{max_retries}: 连接错误 - {e}")
                if "Connection reset by peer" in str(e):
                    logger.debug("检测到连接重置，WDA 可能还在启动中...")
            except requests.exceptions.RequestException as e:
                logger.debug(f"连接测试 {attempt + 1}/{max_retries}: {e}")

            # 检查 WDA 进程是否还在运行
            if self.wda_process and self.wda_process.poll() is not None:
                logger.error("WDA 进程已退出")
                return False

            time.sleep(5)

        logger.error(f"WDA 连接失败 (端口 {self.iproxy_port})")
        return False

    def health_check(self) -> bool:
        """健康检查"""
        try:
            response = requests.get(
                f"http://127.0.0.1:{self.iproxy_port}/status", timeout=5
            )
            return response.status_code == 200
        except Exception:
            return False

    def _health_monitor(self):
        """健康监控线程"""
        logger.info("启动 WDA 健康监控")

        while not self._stop_health_check.is_set():
            try:
                if not self.health_check():
                    logger.warning("WDA 健康检查失败，尝试重启...")
                    if self.restart():
                        logger.info("WDA 重启成功")
                    else:
                        logger.error("WDA 重启失败")
                        break

                # 每30秒检查一次
                self._stop_health_check.wait(30)

            except Exception as e:
                logger.error(f"健康监控出错: {e}")
                break

        logger.info("WDA 健康监控已停止")

    def start(self, enable_health_check: bool = True, max_retries: int = 2) -> bool:
        """启动完整的 WDA 服务"""
        if self._is_running:
            logger.info("WDA 已在运行")
            return True

        for attempt in range(max_retries):
            logger.info(
                f"启动设备 {self.device_udid} 的 WDA 服务 (端口 {self.iproxy_port}) - 尝试 {attempt + 1}/{max_retries}"
            )

            try:
                # 1. 清理现有进程
                if not self.cleanup_existing_processes():
                    logger.warning(f"第 {attempt + 1} 次尝试：进程清理失败")
                    if attempt == max_retries - 1:
                        logger.error("进程清理失败，已达到最大重试次数")
                        return False
                    time.sleep(3)
                    continue

                # 2. 启动端口转发
                if not self.start_iproxy():
                    logger.error(f"第 {attempt + 1} 次尝试：端口转发启动失败")
                    self.stop()
                    if attempt == max_retries - 1:
                        logger.error("端口转发启动失败，已达到最大重试次数")
                        return False
                    logger.info("准备重试...")
                    time.sleep(5)
                    continue

                # 3. 启动 WDA
                if not self.start_wda():
                    logger.error(f"第 {attempt + 1} 次尝试：WDA 启动失败")
                    self.stop()
                    if attempt == max_retries - 1:
                        logger.error("WDA 启动失败，已达到最大重试次数")
                        return False
                    logger.info("准备重试...")
                    time.sleep(5)
                    continue

                self._is_running = True

                # 4. 启动健康监控
                if enable_health_check:
                    self._stop_health_check.clear()
                    self._health_check_thread = threading.Thread(
                        target=self._health_monitor, daemon=True
                    )
                    self._health_check_thread.start()

                logger.info(f"🎉 WDA 服务启动成功！(第 {attempt + 1} 次尝试)")
                return True

            except Exception as e:
                logger.error(f"第 {attempt + 1} 次尝试：启动 WDA 服务时出错: {e}")
                self.stop()
                if attempt == max_retries - 1:
                    logger.error("启动失败，已达到最大重试次数")
                    return False
                logger.info("发生异常，准备重试...")
                time.sleep(5)
                continue

        return False

    def stop(self):
        """停止 WDA 服务"""
        if not self._is_running:
            return

        logger.info(f"停止设备 {self.device_udid} 的 WDA 服务...")

        # 停止健康监控
        if self._health_check_thread:
            self._stop_health_check.set()
            self._health_check_thread.join(timeout=5)
            self._health_check_thread = None

        # 停止进程
        processes = [("iproxy", self.iproxy_process), ("WDA", self.wda_process)]

        for name, process in processes:
            if process:
                try:
                    # 先尝试优雅关闭
                    process.terminate()
                    process.wait(timeout=10)
                    logger.info(f"{name} 进程已停止")
                except subprocess.TimeoutExpired:
                    # 强制关闭
                    process.kill()
                    logger.warning(f"强制关闭 {name} 进程")
                except Exception as e:
                    logger.error(f"停止 {name} 进程时出错: {e}")

        # 清理进程引用
        self.iproxy_process = None
        self.wda_process = None

        # 重置事件状态
        self._wda_ready.clear()

        # 最终清理
        self.cleanup_existing_processes()

        self._is_running = False
        logger.info("WDA 服务已停止")

    def restart(self, max_retries: int = 2) -> bool:
        """重启 WDA 服务"""
        logger.info("重启 WDA 服务...")
        self.stop()
        time.sleep(5)
        return self.start(enable_health_check=True, max_retries=max_retries)

    def get_status(self) -> Dict[str, Any]:
        """获取 WDA 状态"""
        try:
            response = requests.get(
                f"http://127.0.0.1:{self.iproxy_port}/status", timeout=5
            )

            if response.status_code == 200:
                return {
                    "running": True,
                    "port": self.iproxy_port,
                    "device_udid": self.device_udid,
                    "response": response.json(),
                }
        except Exception as e:
            logger.debug(f"获取状态失败: {e}")

        return {
            "running": False,
            "port": self.iproxy_port,
            "device_udid": self.device_udid,
            "error": "无法连接到 WDA",
        }

    @property
    def is_running(self) -> bool:
        """检查 WDA 是否正在运行"""
        return self._is_running and self.health_check()
