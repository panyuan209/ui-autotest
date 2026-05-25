from typing import Optional, List, Union
import os
import re

from core.logger import app_logger as logger


def _get_log_content():
    """获取日志内容的通用方法

    Returns:
        tuple[XLogProcessor, str]: (处理器实例, 日志内容)
        None: 获取失败
    """
    from utils.xlog_processor import XLogProcessor

    xlog_processor = XLogProcessor()
    try:
        if not xlog_processor.prepare_log_environment():
            logger.error("准备日志环境失败")
            return None

        log_path = xlog_processor.decode_latest_xlog()
        if not log_path:
            logger.error("获取日志文件失败")
            return None

        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            log_content = f.read()

        return xlog_processor, log_content

    except Exception as e:
        logger.error(f"读取日志内容失败: {e}")
        xlog_processor.cleanup()
        return None


def parse_log_metrics(log_content: str) -> Optional[dict]:
    """解析日志中的性能指标，返回最新的一条记录"""
    metrics_pattern = r"LAUNCH_TIME:(\d+).*?SHOWAD_TIME:(\d+)"
    matches = re.finditer(metrics_pattern, log_content)

    # 转换成列表并获取最后一个匹配项（最新的记录）
    matches_list = list(matches)
    if not matches_list:
        return {}

    # 获取最后一个匹配结果
    last_match = matches_list[-1]
    return {
        "launch_time": int(last_match.group(1)),
        "showad_time": int(last_match.group(2)),
    }


def calculate_launch_time(log_content: str) -> Optional[float]:
    """计算应用启动时间"""
    try:
        metrics = parse_log_metrics(log_content)

        if not metrics:
            logger.warning("未找到性能指标数据")
            return None

        # 计算启动时间 = launch_time - showad_time
        launch_time = metrics["launch_time"] - metrics["showad_time"]

        return launch_time

    except Exception as e:
        logger.error(f"处理日志文件时出错: {e}")
        return None


def get_android_launch_time(
    launch_times: Optional[List[int]] = None,
) -> Optional[Union[int, List[int]]]:
    """获取Android平台的应用启动时间

    Args:
        launch_times: 可选，已有的启动时间列表

    Returns:
        启动时间或启动时间列表，获取失败时返回None
    """
    # 如果传入了启动时间列表，直接返回
    if launch_times and isinstance(launch_times, list):
        return launch_times

    # 从日志获取启动时间
    result = _get_log_content()
    if not result:
        return None

    xlog_processor, log_content = result
    try:
        launch_time = calculate_launch_time(log_content)
        return launch_time
    except Exception as e:
        logger.error(f"计算启动时间失败: {e}")
        return None
    finally:
        xlog_processor.cleanup()


def get_ios_launch_time(
    launch_times: Optional[List[int]] = None,
    log_content: Optional[str] = None
) -> Optional[Union[int, List[int]]]:
    """获取iOS平台的应用启动时间

    Args:
        launch_times: 可选，已有的启动时间列表
        log_content: 可选，已获取的日志内容，如果提供则直接使用，不再从FTP获取

    Returns:
        启动时间或启动时间列表，获取失败时返回None
    """
    # 如果传入了启动时间列表，直接返回
    if launch_times and isinstance(launch_times, list):
        return launch_times

    # 如果已提供日志内容，则直接计算
    if log_content:
        try:
            launch_time = calculate_launch_time(log_content)
            return launch_time
        except Exception as e:
            logger.error(f"计算启动时间失败: {e}")
            return None
    
    # 否则从FTP获取日志内容
    try:
        log_content = get_ios_log_content()
        if not log_content:
            return None
            
        launch_time = calculate_launch_time(log_content)
        return launch_time
    except Exception as e:
        logger.error(f"获取iOS启动时间失败: {e}")
        return None


def get_ios_log_content() -> Optional[str]:
    """获取iOS平台的日志内容

    Returns:
        str: 日志内容
        None: 获取失败时返回None
    """
    try:
        from utils.ftp_log_processor import FtpLogProcessor
        from core.enums import ProjectPath

        # 确保使用枚举的value属性
        local_log_dir = ProjectPath.IOS_LOG_PATH.value
        ftp_processor = FtpLogProcessor(local_log_dir=local_log_dir)
        downloaded_files = ftp_processor.fetch_and_decode_latest_log()

        if not downloaded_files:
            logger.error("未获取到iOS日志文件")
            return None

        latest_file = downloaded_files
        if not os.path.exists(latest_file):
            logger.error(f"iOS日志文件不存在: {latest_file}")
            return None

        # 读取日志文件
        with open(latest_file, "r", encoding="utf-8", errors="ignore") as f:
            log_content = f.read()
            
        return log_content
    except Exception as e:
        logger.error(f"获取iOS日志内容失败: {e}")
        return None
