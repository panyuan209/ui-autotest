import re
import subprocess
import threading

from ios_device.cli.base import InstrumentsBase
from ios_device.remote.remote_lockdown import RemoteLockdownClient

from core.config import ConfigLoader
from core.enums import ProjectPath
from core.logger import app_logger as logger


class TunnelManager(object):
    def __init__(self):
        self.start_event = threading.Event()
        self.tunnel_host = None
        self.tunnel_port = None
        self.tunnel_process = None

    def get_password(self) -> str:
        """
        获取密码

        Returns:
            str: 密码
        """
        config = ConfigLoader._instance
        return config.get("sudo_password.password")

    def get_tunnel(self) -> bool:
        """
        启动隧道服务并等待连接建立

        Returns:
            bool: 隧道是否成功建立
        """

        def start_tunnel():
            password = self.get_password()
            command = f"echo {password} | sudo -S pymobiledevice3 remote start-tunnel"
            self.tunnel_process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, shell=True
            )
            while not self.tunnel_process.poll():
                line = self.tunnel_process.stdout.readline().decode()
                line = line.strip()
                if line:
                    logger.debug(line)
                if "ERROR Device is not connected" in line:
                    logger.error("设备未连接")
                    self.start_event.set()
                    return
                if "--rsd" in line:
                    ipv6_pattern = r"--rsd\s+(\S+)\s+"
                    port_pattern = r"\s+(\d{1,5})\b"
                    try:
                        self.tunnel_host = re.search(ipv6_pattern, line).group(1)
                        # logger.info(f"隧道主机: {self.tunnel_host}")
                        self.tunnel_port = int(re.search(port_pattern, line).group(1))
                        # logger.info(f"隧道端口: {self.tunnel_port}")
                        self.start_event.set()
                    except Exception as e:
                        logger.error(f"解析隧道信息失败: {e}")
                        self.start_event.set()

        threading.Thread(target=start_tunnel).start()
        self.start_event.wait(timeout=30)

        # 检查隧道是否成功建立
        return self.tunnel_host is not None and self.tunnel_port is not None

    def close_tunnel(self) -> None:
        """
        关闭隧道连接，释放资源
        """
        if self.tunnel_process and self.tunnel_process.poll() is None:
            try:
                self.tunnel_process.terminate()
                self.tunnel_process.wait(timeout=5)
            except Exception as e:
                logger.error(f"关闭隧道进程时出错: {e}")
                try:
                    self.tunnel_process.kill()
                except Exception as e:
                    logger.error(f"无法强制终止隧道进程: {e}")
        self.tunnel_host = None
        self.tunnel_port = None
        self.tunnel_process = None


class PerformanceAnalyzer(object):
    def __init__(self, udid, host, port):
        self.udid = udid
        self.host = host
        self.port = port

    def ios17_proc_perf(self, bundle_id):
        """
        获取应用性能数据

        Args:
            bundle_id: 应用的包名

        Returns:
            list: 收集到的性能数据列表
        """
        import json
        import time
        import os
        import dataclasses
        from ios_device.util.utils import convertBytes

        # 确保性能数据存储目录存在
        performance_temp_dir = ProjectPath.PERFORMANCE_TEMP_PATH.value
        os.makedirs(performance_temp_dir, exist_ok=True)

        # 使用固定的性能数据文件
        output_file = os.path.join(performance_temp_dir, "performance_temp_data.txt")

        # 确保文件存在（如果不存在则创建，如果存在则清空）
        with open(output_file, "w") as f:
            pass  # 创建空文件或清空现有文件

        # 定义进程属性
        proc_filter = [
            "Pid",
            "Name",
            "CPU",
            "Memory",
            "DiskReads",
            "DiskWrites",
            "Threads",
        ]
        process_attributes = dataclasses.make_dataclass(
            "SystemProcessAttributes", proc_filter
        )

        collected_data = []
        name = None
        stop_collection = False

        # 创建输出文件
        with open(output_file, "w") as output_file_handle:
            try:
                with RemoteLockdownClient((self.host, self.port)) as rsd:
                    with InstrumentsBase(
                        udid=self.udid, network=False, lockdown=rsd
                    ) as rpc:
                        # 设置进程属性
                        rpc.process_attributes = [
                            "pid",
                            "name",
                            "cpuUsage",
                            "physFootprint",
                            "diskBytesRead",
                            "diskBytesWritten",
                            "threadCount",
                        ]

                        # 获取应用信息
                        if bundle_id:
                            app = rpc.application_listing(bundle_id)
                            if not app:
                                logger.error(f"找不到应用: {bundle_id}")
                                return collected_data
                            name = app.get("ExecutableName")

                        # 定义回调函数
                        def on_callback_proc_message(res):
                            nonlocal collected_data
                            if stop_collection:
                                return

                            if isinstance(res.selector, list):
                                for row in res.selector:
                                    if "Processes" in row:
                                        for _pid, process in row["Processes"].items():
                                            attrs = process_attributes(*process)
                                            if name and attrs.Name != name:
                                                continue
                                            if not attrs.CPU:
                                                attrs.CPU = 0
                                            attrs.CPU = f"{round(attrs.CPU, 2)} %"
                                            attrs.Memory = convertBytes(attrs.Memory)
                                            attrs.DiskReads = convertBytes(
                                                attrs.DiskReads
                                            )
                                            attrs.DiskWrites = convertBytes(
                                                attrs.DiskWrites
                                            )

                                            data_dict = attrs.__dict__
                                            collected_data.append(data_dict)

                                            # 将数据写入文件
                                            output_file_handle.write(
                                                json.dumps(data_dict) + "\n"
                                            )
                                            output_file_handle.flush()  # 确保数据立即写入文件

                                            logger.debug(f"收集到的数据: {data_dict}")

                        # 开始收集数据
                        # logger.info("开始收集性能数据，将持续 3 秒...")

                        # 创建一个线程来运行 sysmontap
                        def run_sysmontap():
                            try:
                                # 使用较短的间隔时间，确保能收集到足够的数据点
                                rpc.sysmontap(on_callback_proc_message, 500)
                            except Exception as e:
                                logger.error(f"数据收集过程中出错: {e}")

                        import threading

                        sysmontap_thread = threading.Thread(target=run_sysmontap)
                        sysmontap_thread.daemon = True
                        sysmontap_thread.start()

                        # 等待 3 秒
                        time.sleep(3)

                        # 标记停止收集
                        stop_collection = True

                        # 由于 sysmontap 可能会阻塞，我们不等待线程结束，而是直接退出 with 块
                        # 这会关闭连接，导致 sysmontap 抛出异常并结束

                        logger.debug("数据收集完成")

            except Exception as e:
                logger.error(f"收集性能数据时出错: {e}")

        # 检查数据文件是否存在且非空
        if os.path.exists(output_file) and os.path.getsize(output_file) > 0:
            logger.info(f"收集 {len(collected_data)} 条数据记录")
        else:
            logger.error(f"数据文件为空或不存在: {output_file}")

        return collected_data
