from typing import Optional, Union, List, Tuple

from core.enums import MetricType, Platform
from core.logger import app_logger
from utils.metric_strategies import MetricStrategyFactory


class MetricsCollector:
    """性能指标收集器"""
    
    def __init__(self):
        self.metrics_data = {}
        
    @classmethod
    def collect_metrics(cls, metrics_type: MetricType, platform: Platform = Platform.ANDROID, **kwargs) -> Tuple[str, Optional[Union[int, float, List[int], List[float]]]]:
        """
        根据平台和指标类型收集对应的性能指标数据

        Args:
            metrics_type: 性能指标类型，如 MetricType.PAGE_LOAD, MetricType.LAUNCH 等
            platform: 系统平台，如 Platform.ANDROID, Platform.IOS 等，默认为 Android
            **kwargs: 其他参数，如页面名称(page_name)、启动时间列表(launch_times)等

        Returns:
            tuple: (指标ID, 指标值)
            
        Raises:
            ValueError: 当指定的平台或指标类型不支持时抛出异常
        """
        # 使用策略工厂获取对应的策略
        strategy = MetricStrategyFactory.get_strategy(platform, metrics_type)
        
        if strategy:
            try:
                return strategy.collect(metrics_type, **kwargs)
            except Exception as e:
                app_logger.error(f"收集指标失败: {e}")
                return metrics_type.value if hasattr(metrics_type, 'value') else str(metrics_type), None
        else:
            error_msg = f"不支持的平台或指标类型组合: {platform}, {metrics_type}"
            app_logger.error(error_msg)
            raise ValueError(error_msg)
            
    @classmethod
    def get_metric(cls, platform: Platform, metric_type: MetricType, **kwargs) -> Optional[Union[int, float, List[int], List[float]]]:
        """
        获取指定平台和类型的性能指标值
        
        Args:
            platform: 系统平台，如 Platform.ANDROID, Platform.IOS 等
            metric_type: 指标类型，如 MetricType.LAUNCH, MetricType.PAGE_LOAD 等
            **kwargs: 其他参数，如页面名称(page_name)、启动时间列表(launch_times)等
            
        Returns:
            Optional[Union[int, float, List[int], List[float]]]: 根据不同的指标类型返回不同类型的数据
            - 启动时间: 整数或整数列表
            - 页面加载时间: 整数
            - 内存增长: 浮点数或浮点数列表
            获取失败时返回 None
        """
        _, metric_value = cls.collect_metrics(metric_type, platform, **kwargs)
        return metric_value
