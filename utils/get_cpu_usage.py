from typing import Optional, Literal
from appium.webdriver.webdriver import WebDriver
import subprocess

from core.logger import app_logger as logger
from utils.utils import (
    run_appmonitor,
    parse_performance_data,
    calculate_average_with_outliers_removed,
    extract_numeric_value,
)
from utils.ios17_perf import PerformanceAnalyzer


def get_cpu_usage(
    driver: WebDriver,
    app_package: str = "com.example.demo",
    platform: Literal["android", "ios"] = "android",
) -> float:
    """
    获取当前CPU使用率(%)

    Args:
        driver: WebDriver实例
        app_package: 应用包名
        platform: 平台类型，android 或 ios
    Returns:
        float: CPU使用率(%)
    """
    if platform.lower() == "android":
        return get_android_cpu_usage(driver, app_package)
    else:
        return get_ios_cpu_usage(bundle_id=app_package)


def get_android_cpu_usage_by_shell(device_name: str, app_package: str) -> float:
    """
    使用adb shell命令获取Android设备的CPU使用率(%)
    采用top命令采样3次，每次间隔1秒，计算平均值以获得更准确的CPU使用率

    Args:
        device_name: 设备名称
        app_package: 应用包名

    Returns:
        float: CPU使用率(%)
    """
    try:
        # 使用top命令采样3次，每次间隔1秒，使用awk计算平均值
        cmd = f"adb -s {device_name} shell \"top -n 3 -d 1 | grep '{app_package}' | awk '{{sum += \\$9}} END {{if(sum == \\\"\\\") sum=0; print sum/3}}'\""

        output = subprocess.check_output(
            cmd, shell=True, text=True, stderr=subprocess.STDOUT, timeout=15
        )

        if not output or not output.strip():
            logger.warning(f"未找到 {app_package} 的CPU信息")
            return 0.0

        # 直接解析awk计算的平均值
        cpu_usage = float(output.strip())

        logger.debug(f"adb 获取到 CPU使用率: {cpu_usage}% 来自应用包: {app_package}")

        return round(cpu_usage, 2)

    except subprocess.TimeoutExpired:
        logger.warning(f"CPU命令执行超时，设备: {device_name}, 应用: {app_package}")
        return 0.0
    except subprocess.CalledProcessError as e:
        logger.warning(f"CPU命令执行失败: {e.cmd}\n输出: {e.output}")
        return 0.0
    except (ValueError, TypeError) as e:
        logger.warning(
            f"CPU数据解析失败，输出: {output.strip() if 'output' in locals() else 'N/A'}, 错误: {str(e)}"
        )
        return 0.0
    except Exception as e:
        logger.error(f"CPU解析异常: {str(e)}")
        return 0.0


def get_android_cpu_usage(driver: WebDriver, app_package: str) -> float:
    """
    获取 Android 设备的CPU使用率(%)

    Args:
        driver: WebDriver实例
        app_package: 应用包名

    Returns:
        float: CPU使用率(%)
    """
    device_info = get_device_msg()
    device_name = device_info["devices"].udid
    try:
        cpu_data = driver.get_performance_data(app_package, "cpuinfo", 5)
        user = float(cpu_data[1][0])  # 用户空间 CPU 使用率
        kernel = float(cpu_data[1][1])  # 内核空间 CPU 使用率
        cpu_usage = round(user + kernel, 2)
        if cpu_usage > 0:
            return cpu_usage
        else:
            logger.info("尝试备用方案：使用shell命令获取CPU数据...")
            return get_android_cpu_usage_by_shell(device_name,app_package)
    except Exception as e:
        logger.error(f"获取 Android CPU数据失败: {str(e)}")
        logger.info("尝试备用方案：使用shell命令获取CPU数据...")
        return get_android_cpu_usage_by_shell(device_name, app_package)


def get_ios_cpu_usage(bundle_id: str) -> float:
    """
    获取 iOS 设备的CPU使用率(%)

    Args:
        bundle_id: 应用包名
    Returns:
        float: CPU使用率(%)
    """
    device_info = get_device_msg()
    device_version = device_info["devices"].os_version
    # 获取 iOS 设备的内存使用量

    try:
        if device_version >= 17:
            result = get_ios17_cpu_usage(bundle_id=bundle_id)
        else:
            result = get_ios16_cpu_usage(bundle_id=bundle_id)

        return result if result is not None else 0.0
    except Exception as e:
        logger.error(f"获取 iOS CPU使用率时出错: {e}")
        return 0.0


def get_device_msg():
    from core.config import ConfigLoader

    config = ConfigLoader._instance
    return config.get("execute_msg")


def get_ios17_cpu_usage(bundle_id: str = None) -> Optional[float]:
    """
    获取 iOS17 及以上版本 应用的平均CPU使用率

    Args:
        bundle_id: 应用包名

    Returns:
        Optional[float]: 平均CPU使用率(%)，如果没有有效数据则返回 None
    """
    device_info = get_device_msg()
    udid = device_info["devices"].udid
    bundle_id = bundle_id or device_info["app_package"]

    try:
        from utils.utils import get_tunnel_msg

        tunnel_host, tunnel_port = get_tunnel_msg()
        performance_analyzer = PerformanceAnalyzer(
            udid,
            tunnel_host,
            tunnel_port,
        )

        performance_analyzer.ios17_proc_perf(bundle_id)

        # 解析性能数据
        performance_data = parse_performance_data()

        # 提取CPU值
        cpu_values = []
        for data in performance_data:
            if "CPU" in data:
                cpu_str = data["CPU"]
                cpu_value = extract_numeric_value(cpu_str)
                if cpu_value is not None:
                    cpu_values.append(cpu_value)

        # 检查是否有足够的数据
        if not cpu_values:
            logger.error("未找到任何CPU数据")
            return None

        # 计算平均值
        average, info = calculate_average_with_outliers_removed(cpu_values)
        logger.debug(f"CPU使用率: {info} %")

        return round(average, 2)

    except Exception as e:
        logger.error(f"获取 iOS17 CPU使用率时出错: {e}")
        return None


def get_ios16_cpu_usage(bundle_id: str = None) -> Optional[float]:
    """
    获取 iOS16 及以下版本 应用的平均CPU使用率

    Args:
        bundle_id: 应用包名

    Returns:
        Optional[float]: 平均CPU使用率(%)，如果没有有效数据则返回 None
    """

    device_info = get_device_msg()
    # udid = device_info["devices"].udid
    if bundle_id is None:
        bundle_id = device_info["app_package"]

    # 运行 appmonitor 收集数据
    data_file = run_appmonitor(bundle_id=bundle_id)

    # 解析性能数据
    performance_data = parse_performance_data(data_file)

    # 提取CPU值
    cpu_values = []
    for data in performance_data:
        if "CPU" in data:
            cpu_str = data["CPU"]
            cpu_value = extract_numeric_value(cpu_str)
            if cpu_value is not None:
                cpu_values.append(cpu_value)

    # 检查是否有足够的数据
    if not cpu_values:
        logger.error("未找到任何CPU数据")
        return None

    # 计算平均值
    average, info = calculate_average_with_outliers_removed(cpu_values)
    logger.debug(f"CPU使用率: {info} %")

    return round(average, 2)
