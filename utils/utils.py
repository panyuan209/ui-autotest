import os
import datetime
import subprocess
import time
import signal
import sys
import re
import statistics
import json
from typing import List, Dict, Tuple, Optional

from core.enums import ProjectPath
from core.exceptions import OperationFailedError
from core.logger import app_logger as logger


def get_worker_id():
    return os.environ.get("PYTEST_XDIST_WORKER", "gw0")


def get_current_time():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_current_platform():
    """获取当前平台"""
    from core.config import ConfigLoader

    config: ConfigLoader = ConfigLoader._instance
    platform = config.get(key="execute_msg.platform")
    return platform


def get_tunnel_msg():
    """获取隧道信息"""
    from core.config import ConfigLoader

    config = ConfigLoader._instance
    tunnel_host = config.get("execute_msg.tunnel_host")
    tunnel_port = config.get("execute_msg.tunnel_port")
    return tunnel_host, tunnel_port


def get_app_version():
    """获取当前应用版本"""
    from core.config import ConfigLoader

    config = ConfigLoader._instance
    app_version = config.get("execute_msg.app_version")
    return app_version


def get_env():
    """获取当前环境"""
    from core.config import ConfigLoader

    config = ConfigLoader._instance
    env = config.get("execute_msg.env")
    return env


def get_package_size(package_path: str) -> Optional[float]:
    try:
        size_in_bytes = os.path.getsize(package_path)
        size_in_mb = round(size_in_bytes / (1024 * 1024), 2)  # 转换为 MB 并保留两位小数
        return size_in_mb
    except Exception as e:
        logger.error(f"获取包大小失败: {e}")
        return None


def get_ios_log_content(host: str = "192.168.110.47") -> Optional[str]:
    """获取iOS平台的日志内容

    Args:
        host: 主机地址

    Returns:
        str: 日志内容
        None: 获取失败时返回None
    """
    try:
        from utils.ftp_log_processor import FtpLogProcessor
        from core.enums import ProjectPath

        local_log_dir = ProjectPath.IOS_LOG_PATH.value
        ftp_processor = FtpLogProcessor(host=host, local_log_dir=local_log_dir)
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


def run_appmonitor(
    bundle_id: str = "com.example.demo",
) -> str:
    """
    运行 pyidevice instruments appmonitor 命令并在指定时间后停止

    Args:
        bundle_id: 应用的 Bundle ID
        output_file: 输出文件路径

    Returns:
        str: 输出文件路径
    """

    output_file = os.path.join(
        ProjectPath.PERFORMANCE_TEMP_PATH.value, "performance_temp_data.txt"
    )

    # 构建命令
    cmd = [
        "pyidevice",
        "instruments",
        "appmonitor",
        "-b",
        bundle_id,
        "-t",
        "1000",
        "--format",
        "text",
    ]

    # 打开输出文件
    with open(output_file, "w") as f:
        # 启动进程
        process = subprocess.Popen(cmd, stdout=f, stderr=sys.stderr)

        try:
            # 等待固定时间（3秒）
            time.sleep(3)
            # 发送 SIGINT 信号 (Ctrl+C)
            logger.info(f"发送 SIGINT 信号到进程 {process.pid}...")
            process.send_signal(signal.SIGINT)

            # 等待进程结束，最多等待 5 秒
            for i in range(5):
                if process.poll() is not None:
                    break
                logger.info("等待进程结束...")
                time.sleep(1)

            # 如果进程仍在运行，强制终止
            if process.poll() is None:
                logger.info("进程仍在运行，强制终止...")
                process.kill()
                process.wait()

        except KeyboardInterrupt:
            # 处理用户中断
            logger.info("用户中断，终止进程...")
            process.kill()
            process.wait()

    return output_file


def parse_performance_data() -> List[Dict]:
    """
    解析性能数据文件

    Returns:
        List[Dict]: 解析后的性能数据列表
    """
    file_path = os.path.join(
        ProjectPath.PERFORMANCE_TEMP_PATH.value, "performance_temp_data.txt"
    )

    if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
        logger.warning(f"输出文件 {file_path} 为空或不存在")
        return []

    performance_data = []

    with open(file_path, "r") as f:
        for line in f:
            try:
                # 尝试解析JSON格式的数据
                data = json.loads(line.strip().replace("'", '"'))
                performance_data.append(data)
            except json.JSONDecodeError:
                # 如果解析失败，尝试使用正则表达式
                try:
                    # 尝试匹配字典格式的字符串
                    pattern = re.compile(r"{.*?}")
                    match = pattern.search(line)
                    if match:
                        # 替换单引号为双引号并解析
                        data_str = match.group(0).replace("'", '"')
                        data = json.loads(data_str)
                        performance_data.append(data)
                except Exception:
                    logger.warning(f"无法解析行: {line.strip()}")
                    continue

    return performance_data


def calculate_average_with_outliers_removed(values: List[float]) -> Tuple[float, str]:
    """
    计算去除异常值后的平均值

    Args:
        values: 数值列表

    Returns:
        Tuple[float, str]: (平均值, 处理信息)
    """
    if not values:
        return 0, "没有数据"

    # 过滤掉 0 值
    filtered_values = [v for v in values if v > 0]
    if not filtered_values:
        return 0, "过滤 0 值后没有数据"

    # 数据点数量
    count = len(filtered_values)

    # 根据数据量决定处理方式
    if count <= 2:
        # 数据点不足，直接计算平均值
        average = statistics.mean(filtered_values)
        info = f"数据点数量不足以去除最值，直接计算平均值: {average:.2f}"
        return average, info

    # 获取最大值和最小值
    min_value = min(filtered_values)
    max_value = max(filtered_values)

    # 创建新列表，复制一份数据
    filtered_values = values.copy()

    # 移除一个最小值和一个最大值
    filtered_values.remove(min_value)
    if max_value in filtered_values:
        filtered_values.remove(max_value)

    # 确保 filtered_values 不为空
    if not filtered_values:
        # 如果过滤后为空，使用原始数据的平均值
        average = statistics.mean(filtered_values)
        info = f"过滤后没有数据点，使用原始数据的平均值: {average:.2f}"
    else:
        average = statistics.mean(filtered_values)
        info = f"移除最大值 ({max_value:.2f}) 和最小值 ({min_value:.2f}) 后的平均值: {average:.2f}"

    return average, info


def extract_numeric_value(value_str: str) -> Optional[float]:
    """
    从字符串中提取数值

    Args:
        value_str: 包含数值的字符串，如 "17.62 %"

    Returns:
        Optional[float]: 提取的数值，如果无法提取则返回 None
    """
    try:
        # 使用正则表达式提取数值
        match = re.search(r"(\d+\.?\d*)", value_str)
        if match:
            return float(match.group(1))
        return None
    except (ValueError, TypeError):
        return None


def compare_versions(version1: str, version2: str) -> int:
    """
    比较两个版本号

    Args:
        version1: 第一个版本号
        version2: 第二个版本号

    Returns:
        int: 如果 version1 > version2 返回 1, 如果 version1 < version2 返回 -1, 否则返回 0
    """
    if version1 == "latest" or version2 == "latest":
        return 1
    if version1 == version2:
        return 0

    v1_parts = list(map(int, version1.split(".")))
    v2_parts = list(map(int, version2.split(".")))

    # 补齐较短的版本号部分
    while len(v1_parts) < len(v2_parts):
        v1_parts.append(0)
    while len(v2_parts) < len(v1_parts):
        v2_parts.append(0)

    return (v1_parts > v2_parts) - (v1_parts < v2_parts)


def switch_android_screen_rotation_mode(driver, mode: str = "顺时针横屏"):
    """
    切换安卓屏幕旋转模式
    :param mode: 旋转模式 "竖屏", "逆时针横屏", "倒置竖屏", "顺时针横屏"
    """
    mode_map = {
        "竖屏": 0,
        "逆时针横屏": 1,
        "倒置竖屏": 2,
        "顺时针横屏": 3,
    }
    if mode not in mode_map:
        raise ValueError(f"无效的屏幕旋转模式: {mode} (可用: {list(mode_map.keys())})")
    mode_value = mode_map[mode]

    try:
        # 禁用自动旋转
        disable_auto_rotation_cmd = "settings put system accelerometer_rotation 0"
        driver.execute_script(
            "mobile: shell", {"command": disable_auto_rotation_cmd}
        )
        # 获取当前屏幕旋转模式状态
        get_rotation_cmd = "settings get system user_rotation"
        current_rotation_result = driver.execute_script(
            "mobile: shell", {"command": get_rotation_cmd}
        )
        current_rotation = (
            int(current_rotation_result.strip())
            if current_rotation_result.strip().isdigit()
            else -1
        )

        # 检查当前状态是否已经是目标状态
        if current_rotation == mode_value:
            return

        logger.info(
            f"切换安卓屏幕旋转模式: {mode} (当前: {current_rotation} -> 目标: {mode_value})"
        )

        # 首先禁用自动旋转，确保手动设置的旋转方向生效
        disable_auto_rotation_cmd = "settings put system accelerometer_rotation 0"
        driver.execute_script("mobile: shell", {"command": disable_auto_rotation_cmd})

        # 设置指定的屏幕旋转方向
        rotation_cmd = f"settings put system user_rotation {mode_value}"
        time.sleep(1)
        driver.execute_script("mobile: shell", {"command": rotation_cmd})
        logger.info(f"成功切换到 {mode} 模式")
    except Exception as e:
        logger.error(f"切换屏幕旋转模式失败: {str(e)}")
        raise OperationFailedError(f"切换屏幕旋转模式失败: {str(e)}")


def extract_case_logs(case_id):
    """从日志文件中提取指定用例的日志"""
    from datetime import datetime

    log_file = f"{ProjectPath.LOG_PATH.value}/{datetime.now().strftime('%Y-%m-%d')}.log"

    if not os.path.exists(log_file):
        return None

    case_logs = []
    try:
        with open(log_file, "r", encoding="utf-8") as f:
            for line in f:
                # 匹配包含该用例ID的日志行
                if case_id in line:
                    case_logs.append(line.strip())
    except Exception as e:
        logger.error(f"读取日志文件失败: {e}")
        return None

    return "\n".join(case_logs) if case_logs else None

def time_str_to_seconds(time_str):
    """
    将时间字符串转换为秒数
    :param time_str: 时间字符串，格式如 "01:23" 或 "1:23:45"
    :return: 秒数
    """
    try:
        parts = time_str.split(":")
        if len(parts) == 2:  # MM:SS
            minutes, seconds = map(int, parts)
            return minutes * 60 + seconds
        elif len(parts) == 3:  # HH:MM:SS
            hours, minutes, seconds = map(int, parts)
            return hours * 3600 + minutes * 60 + seconds
        else:
            logger.warning(f"时间格式不支持: {time_str}")
            return 0
    except ValueError as e:
        logger.error(f"时间字符串解析失败: {time_str}, 错误: {e}")
        return 0