import time
import uuid
from typing import Optional, Dict, Literal, List
from pydantic import BaseModel
from appium.webdriver.webdriver import WebDriver

from core.logger import app_logger as logger
from utils.utils import (
    run_appmonitor,
    parse_performance_data,
    calculate_average_with_outliers_removed,
    extract_numeric_value,
)
from utils.ios17_perf import (
    PerformanceAnalyzer,
)


class MemoryMetrics(BaseModel):
    start_memory: float
    end_memory: float
    memory_increase: float
    duration: float
    session_id: str
    operation_name: str
    platform: str

    def __str__(self):
        return (
            f"监控会话 [{self.operation_name}] (ID: {self.session_id}, 平台: {self.platform}):\n"
            f"- 起始内存: {self.start_memory:.2f}MB\n"
            f"- 结束内存: {self.end_memory:.2f}MB\n"
            f"- 内存增量: {self.memory_increase:.2f}MB\n"
            f"- 执行时长: {self.duration:.2f}s"
        )


class AverageMemoryMetrics(BaseModel):
    """平均内存监控结果"""

    session_id: str
    operation_name: str
    platform: str
    duration: float
    interval: float
    memory_samples: List[float]
    average_memory: float
    min_memory: float
    max_memory: float
    memory_variance: float
    sample_count: int

    def __str__(self):
        return (
            f"平均内存监控 [{self.operation_name}] (ID: {self.session_id}, 平台: {self.platform}):\n"
            f"- 监控时长: {self.duration:.2f}s\n"
            f"- 采样间隔: {self.interval:.2f}s\n"
            f"- 采样次数: {self.sample_count}\n"
            f"- 平均内存: {self.average_memory:.2f}MB\n"
            f"- 最小内存: {self.min_memory:.2f}MB\n"
            f"- 最大内存: {self.max_memory:.2f}MB\n"
            f"- 内存方差: {self.memory_variance:.2f}MB²"
        )


class MemoryMonitorStore:
    """存储所有监控会话的数据"""

    _instance = None
    _monitors: Dict[str, MemoryMetrics] = {}
    _average_monitors: Dict[str, AverageMemoryMetrics] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def save_metrics(cls, session_id: str, metrics: MemoryMetrics):
        cls._monitors[session_id] = metrics

    @classmethod
    def save_average_metrics(cls, session_id: str, metrics: AverageMemoryMetrics):
        cls._average_monitors[session_id] = metrics

    @classmethod
    def get_metrics(cls, session_id: str) -> Optional[MemoryMetrics]:
        return cls._monitors.get(session_id)

    @classmethod
    def get_average_metrics(cls, session_id: str) -> Optional[AverageMemoryMetrics]:
        return cls._average_monitors.get(session_id)

    @classmethod
    def get_all_metrics(cls) -> Dict[str, MemoryMetrics]:
        return cls._monitors.copy()

    @classmethod
    def get_all_average_metrics(cls) -> Dict[str, AverageMemoryMetrics]:
        return cls._average_monitors.copy()

    @classmethod
    def clear_metrics(cls):
        cls._monitors.clear()
        cls._average_monitors.clear()


class MemoryMonitor:
    def __init__(
        self,
        driver: WebDriver,
        operation_name: str = "未命名操作",
        app_package: str = "com.example.demo",
        platform: Literal["android", "ios"] = "android",
    ):
        self.driver = driver
        self.operation_name = operation_name
        self.session_id = str(uuid.uuid4())
        self.start_time: float = 0
        self.end_time: float = 0
        self.start_memory: float = 0
        self.end_memory: float = 0
        self.metrics: Optional[MemoryMetrics] = None
        self.app_package = app_package
        self.platform = platform.lower()

    def __enter__(self):
        self.start_time = time.time()
        self.start_memory = self._get_memory_usage()
        logger.info(
            f"开始监控 [{self.operation_name}] (会话ID: {self.session_id}, 平台: {self.platform})"
        )
        logger.info(f"初始内存: {self.start_memory:.2f}MB")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.end_time = time.time()
        self.end_memory = self._get_memory_usage()
        duration = self.end_time - self.start_time
        memory_increase = round(self.end_memory - self.start_memory, 2)

        self.metrics = MemoryMetrics(
            session_id=self.session_id,
            operation_name=self.operation_name,
            start_memory=self.start_memory,
            end_memory=self.end_memory,
            memory_increase=memory_increase,
            duration=duration,
            platform=self.platform,
        )

        # 保存到全局存储
        MemoryMonitorStore.save_metrics(self.session_id, self.metrics)

        logger.info(f"完成 [{self.operation_name}] 的内存监控")
        logger.info(str(self.metrics))

    def _get_memory_usage(self) -> float:
        """获取当前内存使用量(MB)"""
        if self.platform == "android":
            return self._get_android_memory_usage()
        elif self.platform == "ios":
            # return self._get_ios16_memory_usage()
            return self._get_ios_memory_usage()
        else:
            logger.error(f"不支持的平台: {self.platform}")
            return 0.0

    def _get_android_memory_usage(self) -> float:
        """获取 Android 设备的内存使用量(MB)"""
        try:
            mem_data = self.driver.get_performance_data(
                self.app_package, "memoryinfo", 5
            )
            total_pss_kb = float(mem_data[1][0])
            return round(total_pss_kb / 1024, 2)
        except Exception as e:
            logger.error(f"获取 Android 内存数据失败: {str(e)}")
            return 0.0

    def _get_ios_memory_usage(self) -> float:
        """获取 iOS 设备的内存使用量(MB)"""
        device_info = self._get_ios_device_msg()
        device_version = device_info["devices"].os_version
        # 获取 iOS 设备的内存使用量
        if device_version >= 17:
            return self._get_ios17_memory_usage()
        else:
            return self._get_ios16_memory_usage()

    def _get_ios17_memory_usage(self) -> Optional[float]:
        """
        获取 iOS17 及以上版本 应用的平均内存使用量，独立运行收集和处理数据

        Returns:
            Optional[float]: 平均内存使用量（MiB），如果没有有效数据则返回 None
        """
        device_info = self._get_ios_device_msg()
        udid = device_info["devices"].udid
        bundle_id = device_info["app_package"]

        try:
            from utils.utils import get_tunnel_msg

            tunnel_host, tunnel_port = get_tunnel_msg()

            performance_analyzer = PerformanceAnalyzer(
                udid,
                tunnel_host,
                tunnel_port,
            )

            # logger.debug(f"开始收集 iOS17 性能数据，应用: {bundle_id}")
            performance_analyzer.ios17_proc_perf(bundle_id)

            # 解析性能数据
            # logger.debug("开始解析性能数据...")
            performance_data = parse_performance_data()

            # 提取内存值
            memory_values = []
            for data in performance_data:
                if "Memory" in data:
                    memory_str = data["Memory"]
                    memory_value = extract_numeric_value(memory_str)
                    if memory_value is not None:
                        memory_values.append(memory_value)

            # 检查是否有足够的数据
            if not memory_values:
                logger.error("未找到任何内存数据")
                return None

            # logger.debug(f"收集到 {len(memory_values)} 个内存数据点")
            # logger.debug(f"原始数据: {memory_values}")

            # 计算平均值
            average, info = calculate_average_with_outliers_removed(memory_values)
            logger.debug(f"内存使用量: {info} MiB")

            return round(average, 2)

        except Exception as e:
            logger.error(f"获取 iOS17 内存使用量时出错: {e}")
            return None

    def _get_ios16_memory_usage(self) -> Optional[float]:
        """
        获取 iOS16 及以下版本 应用的平均内存使用量，独立运行收集和处理数据

        Returns:
            Optional[float]: 平均内存使用量（MiB），如果没有有效数据则返回 None
        """
        # 运行 appmonitor 收集数据
        run_appmonitor(bundle_id=self.app_package)

        # 解析性能数据
        performance_data = parse_performance_data()

        # 提取内存值
        memory_values = []
        for data in performance_data:
            if "Memory" in data:
                memory_str = data["Memory"]
                memory_value = extract_numeric_value(memory_str)
                if memory_value is not None:
                    memory_values.append(memory_value)

        # 检查是否有足够的数据
        if not memory_values:
            logger.error("未找到任何内存数据")
            return None

        logger.info(f"收集到 {len(memory_values)} 个内存数据点")
        logger.info(f"原始数据: {memory_values}")

        # 计算平均值
        average, info = calculate_average_with_outliers_removed(memory_values)
        logger.info(f"{info} MiB")

        return round(average, 2)

    def _get_ios_device_msg(self):
        from core.config import ConfigLoader

        config = ConfigLoader._instance
        return config.get("execute_msg")

    def get_metrics(self) -> Optional[MemoryMetrics]:
        """获取当前监控会话的内存指标"""
        return self.metrics

    @classmethod
    def get_operation_metrics(cls, session_id: str) -> Optional[MemoryMetrics]:
        """获取指定会话ID的内存指标"""
        return MemoryMonitorStore.get_metrics(session_id)

    @classmethod
    def get_all_metrics(cls) -> Dict[str, MemoryMetrics]:
        """获取所有监控会话的内存指标"""
        return MemoryMonitorStore.get_all_metrics()

    @classmethod
    def clear_all_metrics(cls):
        """清除所有监控数据"""
        MemoryMonitorStore.clear_metrics()

    def monitor_average_memory(
        self,
        duration: float,
        interval: float = 1.0,
        operation_name: Optional[str] = None,
    ) -> Optional[AverageMemoryMetrics]:
        """
        监控一段时间内的平均内存使用量

        Args:
            duration: 监控持续时间（秒）
            interval: 采样间隔（秒），默认1秒
            operation_name: 操作名称，如果不指定则使用当前实例的操作名称

        Returns:
            Optional[AverageMemoryMetrics]: 平均内存监控结果，如果监控失败则返回None
        """
        if operation_name is None:
            operation_name = self.operation_name

        session_id = str(uuid.uuid4())
        memory_samples = []
        start_time = time.time()

        logger.info(
            f"开始平均内存监控 [{operation_name}] (会话ID: {session_id}, 平台: {self.platform})"
        )
        logger.info(f"监控时长: {duration}s, 采样间隔: {interval}s")

        try:
            while time.time() - start_time < duration:
                memory_usage = self._get_memory_usage()
                if memory_usage > 0:
                    memory_samples.append(memory_usage)
                    logger.debug(f"采样 {len(memory_samples)}: {memory_usage:.2f}MB")

                # 等待指定的间隔时间
                time.sleep(interval)

            # 检查是否有足够的数据
            if not memory_samples:
                logger.error("未收集到任何内存数据")
                return None

            # 计算统计数据
            average_memory = sum(memory_samples) / len(memory_samples)
            min_memory = min(memory_samples)
            max_memory = max(memory_samples)

            # 计算方差
            variance = sum((x - average_memory) ** 2 for x in memory_samples) / len(
                memory_samples
            )

            actual_duration = time.time() - start_time

            # 创建结果对象
            metrics = AverageMemoryMetrics(
                session_id=session_id,
                operation_name=operation_name,
                platform=self.platform,
                duration=round(actual_duration, 2),
                interval=interval,
                memory_samples=memory_samples,
                average_memory=round(average_memory, 2),
                min_memory=round(min_memory, 2),
                max_memory=round(max_memory, 2),
                memory_variance=round(variance, 2),
                sample_count=len(memory_samples),
            )

            # 保存到存储
            MemoryMonitorStore.save_average_metrics(session_id, metrics)

            logger.info(f"完成平均内存监控 [{operation_name}]")
            logger.info(str(metrics))

            return metrics

        except Exception as e:
            logger.error(f"平均内存监控失败: {str(e)}")
            return None

    @classmethod
    def get_average_metrics(cls, session_id: str) -> Optional[AverageMemoryMetrics]:
        """获取指定会话ID的平均内存指标"""
        return MemoryMonitorStore.get_average_metrics(session_id)

    @classmethod
    def get_all_average_metrics(cls) -> Dict[str, AverageMemoryMetrics]:
        """获取所有平均内存监控会话的指标"""
        return MemoryMonitorStore.get_all_average_metrics()
