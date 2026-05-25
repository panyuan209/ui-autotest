from typing import Optional, Pattern, Callable, Dict
import re
from dataclasses import dataclass

from core.logger import app_logger as logger
from core.enums import Platform


PAGE_NAME_MAPPING = {
    "首页": "home",
    "设置": "settings",
}


@dataclass
class PageLoadConfig:
    """页面加载配置"""

    name: str
    android_pattern: Pattern
    ios_pattern: Pattern
    processor: Callable[[str, Pattern], Optional[int]]


class PageLoadProcessor:
    """页面加载时间处理器"""

    @staticmethod
    def process_normal_page(content: str, pattern: Pattern) -> Optional[int]:
        """处理普通页面的加载时间"""
        matches = list(pattern.finditer(content))
        if not matches:
            return None
        return int(matches[-1].group(1))

    @staticmethod
    def process_h5_page(content: str, pattern: Pattern) -> Optional[int]:
        """处理H5页面的加载时间"""
        matches = list(pattern.finditer(content))
        if not matches:
            return None
        last_match = matches[-1]
        init_time = int(last_match.group(1))
        try:
            fmp_time = int(last_match.group(2))
        except IndexError:
            fmp_time = 0
        return init_time + fmp_time


class PageLoadConfigFactory:
    """页面加载配置工厂

    使用方法:
        1. 在 PAGE_NAME_MAPPING 中添加中文页面名到 key 的映射
        2. 在 create_configs() 中添加对应的 PageLoadConfig
        3. 根据你的应用日志格式配置对应的正则表达式

    示例:
        假设你的应用日志中页面加载时间的格式为:
        Android: |PAGE:home|LOAD_TIME:1234|
        iOS:     LOAD_TIME:1234|PAGE:HomeViewController|
    """

    @staticmethod
    def create_configs() -> Dict[str, PageLoadConfig]:
        """创建各页面的加载配置（请根据实际应用日志格式修改）"""
        return {
            "home": PageLoadConfig(
                name="首页",
                android_pattern=re.compile(
                    r"\|PAGE:home\|LOAD_TIME:(\d+)\|"
                ),
                ios_pattern=re.compile(
                    r"LOAD_TIME:(\d+)\|PAGE:HomeViewController"
                ),
                processor=PageLoadProcessor.process_normal_page,
            ),
            "settings": PageLoadConfig(
                name="设置",
                android_pattern=re.compile(
                    r"\|PAGE:settings\|LOAD_TIME:(\d+)\|"
                ),
                ios_pattern=re.compile(
                    r"LOAD_TIME:(\d+)\|PAGE:SettingsViewController"
                ),
                processor=PageLoadProcessor.process_normal_page,
            ),
        }


def _get_log_content():
    """获取日志内容的通用方法"""
    try:
        from utils.xlog_processor import XLogProcessor

        xlog_processor = XLogProcessor()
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
        logger.error(f"获取日志内容失败: {e}")
        return None


def get_page_load_time(
    page_name: str, platform: Platform, log_content: Optional[str] = None
) -> Optional[int]:
    """获取指定平台和页面的加载时间

    Args:
        page_name: 页面名称（中文），需在 PAGE_NAME_MAPPING 中配置
        platform: 平台类型
        log_content: 日志内容，iOS平台必须提供

    Returns:
        Optional[int]: 页面加载时间(ms)，获取失败返回 None
    """
    if not page_name:
        logger.error("页面名称不能为空")
        return None

    if platform == Platform.IOS and not log_content:
        logger.error("iOS平台必须提供日志内容")
        return None

    if platform == Platform.ANDROID and not log_content:
        result = _get_log_content()
        if not result:
            return None
        _, log_content = result

    try:
        configs = PageLoadConfigFactory.create_configs()
        config_key = PAGE_NAME_MAPPING.get(page_name)
        if not config_key:
            logger.error(f"无效的页面名称: {page_name}")
            return None

        config = configs[config_key]
        pattern = (
            config.android_pattern
            if platform == Platform.ANDROID
            else config.ios_pattern
        )

        try:
            load_time = config.processor(log_content, pattern)
            if load_time is not None:
                logger.info(f"{config.name}加载时间: {load_time}ms")
            else:
                logger.warning(f"未找到{config.name}的加载时间数据")
            return load_time
        except Exception as e:
            logger.error(f"处理{config.name}加载时间时出错: {e}")
            return None

    except Exception as e:
        logger.error(f"处理页面加载时间失败: {e}")
        return None


def get_android_page_load_time(page_name: str) -> Optional[int]:
    """获取Android平台指定页面的加载时间"""
    return get_page_load_time(page_name, Platform.ANDROID)


def get_ios_page_load_time(page_name: str, log_content: str) -> Optional[int]:
    """获取iOS平台指定页面的加载时间"""
    return get_page_load_time(page_name, Platform.IOS, log_content)
