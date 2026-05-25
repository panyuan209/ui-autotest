from abc import ABC, abstractmethod
from typing import Optional, Union, List, Tuple

from core.enums import MetricType, Platform
from utils.get_launch_time import get_android_launch_time, get_ios_launch_time
from utils.get_page_load_time import get_android_page_load_time, get_ios_page_load_time


class MetricStrategy(ABC):
    """指标收集策略抽象基类"""

    @abstractmethod
    def collect(
        self, metrics_type, **kwargs
    ) -> Tuple[str, Optional[Union[int, float, List[int], List[float]]]]:
        """
        收集指标数据

        Args:
            metrics_type: 指标类型
            **kwargs: 其他参数

        Returns:
            tuple: (指标ID, 指标值)
        """
        pass


class AndroidLaunchMetricStrategy(MetricStrategy):
    """Android平台启动时间指标策略"""

    def collect(
        self, metrics_type, **kwargs
    ) -> Tuple[str, Optional[Union[int, List[int]]]]:
        """收集Android平台应用启动时间指标"""
        launch_times = get_android_launch_time(kwargs.get("launch_times"))
        return metrics_type, [launch_times]


class iOSLaunchMetricStrategy(MetricStrategy):
    """iOS平台启动时间指标策略"""

    def collect(
        self, metrics_type, **kwargs
    ) -> Tuple[str, Optional[Union[int, List[int]]]]:
        """收集iOS平台应用启动时间指标"""
        launch_times = get_ios_launch_time(
            kwargs.get("launch_times"), kwargs.get("log_content")
        )
        return metrics_type, [launch_times]


class AndroidPageLoadMetricStrategy(MetricStrategy):
    """Android平台页面加载时间指标策略"""

    def collect(self, metrics_type, **kwargs) -> Tuple[str, Optional[int]]:
        """收集Android平台页面加载时间指标"""
        page_name = kwargs.get("page_name")
        if not page_name:
            raise ValueError("收集页面加载时间指标时必须提供 page_name 参数")

        load_time = get_android_page_load_time(page_name=page_name)
        
        # 过滤掉超过30秒的页面加载时间数据
        if load_time is not None and load_time > 30000:  # 30秒 = 30000毫秒
            print(f"页面加载时间超过30秒，疑似垃圾数据，已过滤: {load_time}ms")
            return metrics_type, [None]
        
        return metrics_type, [load_time]


class iOSPageLoadMetricStrategy(MetricStrategy):
    """iOS平台页面加载时间指标策略"""

    def collect(self, metrics_type, **kwargs) -> Tuple[str, Optional[int]]:
        """收集iOS平台页面加载时间指标"""
        log_content = kwargs.get("log_content")
        page_name = kwargs.get("page_name")
        if not page_name:
            raise ValueError("收集页面加载时间指标时必须提供 page_name 参数")

        load_time = get_ios_page_load_time(page_name=page_name, log_content=log_content)
        
        # 过滤掉超过30秒的页面加载时间数据
        if load_time is not None and load_time > 30000:  # 30秒 = 30000毫秒
            print(f"页面加载时间超过30秒，疑似垃圾数据，已过滤: {load_time}ms")
            return metrics_type, [None]
        
        return metrics_type, [load_time]


class AndroidMemoryMetricStrategy(MetricStrategy):
    """Android平台内存增长指标策略"""

    def collect(
        self, metrics_type, **kwargs
    ) -> Tuple[str, Optional[Union[float, List[float]]]]:
        """收集Android平台内存增长指标"""
        mem_increases = kwargs.get("mem_increase")
        if mem_increases:
            return metrics_type.value, mem_increases

        return metrics_type.value, None


class iOSMemoryMetricStrategy(MetricStrategy):
    """iOS平台内存增长指标策略"""

    def collect(
        self, metrics_type, **kwargs
    ) -> Tuple[str, Optional[Union[float, List[float]]]]:
        """收集iOS平台内存增长指标"""
        mem_increases = kwargs.get("mem_increase")
        if mem_increases:
            return metrics_type.value, mem_increases

        return metrics_type.value, None


class AndroidCpuMetricStrategy(MetricStrategy):
    """Android平台CPU使用率指标策略"""

    def collect(
        self, metrics_type, **kwargs
    ) -> Tuple[str, Optional[Union[float, List[float]]]]:
        """收集Android平台CPU使用率指标"""
        cpu_usage = kwargs.get("cpu_usage")
        if cpu_usage:
            return metrics_type.value, cpu_usage

        return metrics_type.value, None


class iOSCpuMetricStrategy(MetricStrategy):
    """iOS平台CPU使用率指标策略"""

    def collect(
        self, metrics_type, **kwargs
    ) -> Tuple[str, Optional[Union[float, List[float]]]]:
        """收集iOS平台CPU使用率指标"""
        cpu_usage = kwargs.get("cpu_usage")
        if cpu_usage:
            return metrics_type.value, cpu_usage

        return metrics_type.value, None


class AndroidPackageSizeMetricStrategy(MetricStrategy):
    """Android平台包大小指标策略"""

    def collect(self, metrics_type, **kwargs) -> Tuple[str, Optional[int]]:
        """收集Android平台包大小指标"""
        package_size = kwargs.get("package_size")
        if package_size:
            return metrics_type.value, [package_size]

        return metrics_type.value, None


class IOSSizeMetricStrategy(MetricStrategy):
    """iOS平台包大小指标策略"""

    def collect(self, metrics_type, **kwargs) -> Tuple[str, Optional[int]]:
        """收集iOS平台包大小指标"""
        package_size = kwargs.get("package_size")
        if package_size:
            return metrics_type.value, [package_size]

        return metrics_type.value, None


# 策略工厂，根据平台和指标类型创建对应的策略
class MetricStrategyFactory:
    """指标收集策略工厂"""

    # 策略映射表
    _strategies = {
        (Platform.ANDROID, MetricType.LAUNCH): AndroidLaunchMetricStrategy,
        (Platform.IOS, MetricType.LAUNCH): iOSLaunchMetricStrategy,
        (Platform.ANDROID, MetricType.PAGE_LOAD): AndroidPageLoadMetricStrategy,
        (Platform.IOS, MetricType.PAGE_LOAD): iOSPageLoadMetricStrategy,
        (Platform.ANDROID, MetricType.MEM_INCREASE): AndroidMemoryMetricStrategy,
        (Platform.IOS, MetricType.MEM_INCREASE): iOSMemoryMetricStrategy,
        (Platform.ANDROID, MetricType.CPU_USAGE): AndroidCpuMetricStrategy,
        (Platform.IOS, MetricType.CPU_USAGE): iOSCpuMetricStrategy,
        (Platform.ANDROID, MetricType.PACKAGE_SIZE): AndroidPackageSizeMetricStrategy,
        (Platform.IOS, MetricType.PACKAGE_SIZE): IOSSizeMetricStrategy,
    }

    @classmethod
    def get_strategy(
        cls, platform: Platform, metric_type: MetricType
    ) -> Optional[MetricStrategy]:
        """
        获取指定平台和指标类型的策略

        Args:
            platform: 平台类型
            metric_type: 指标类型

        Returns:
            MetricStrategy: 策略对象
            None: 如果没有找到对应的策略
        """
        strategy_class = cls._strategies.get((platform, metric_type))
        if strategy_class:
            return strategy_class()
        return None

    @classmethod
    def register_strategy(
        cls, platform: Platform, metric_type: MetricType, strategy_class
    ):
        """
        注册新的策略

        Args:
            platform: 平台类型
            metric_type: 指标类型
            strategy_class: 策略类
        """
        cls._strategies[(platform, metric_type)] = strategy_class
