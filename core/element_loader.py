import glom
import tomllib
import threading
import time
from pathlib import Path
from semver import Version
from typing import Dict, List, Tuple, Optional
from appium.webdriver.common.appiumby import AppiumBy

from core.enums import ProjectPath
from core.logger import app_logger as logger


class ElementLoader:
    """元素加载器，负责加载和缓存页面元素定位信息

    采用单例模式，每个worker进程拥有独立的实例
    支持基本的元素缓存功能，提高元素加载效率
    """

    _instances = {}
    _lock = threading.Lock()

    def __new__(cls, worker_id: str, app: str, platform: str, version: str):
        """单例模式实现，确保每个worker_id只有一个实例"""
        if cls._instances.get(worker_id):
            return cls._instances[worker_id]
        with cls._lock:
            if cls._instances.get(worker_id):
                return cls._instances[worker_id]
            cls._instances[worker_id] = super().__new__(cls)
            return cls._instances[worker_id]

    def __init__(self, worker_id: str, app: str, platform: str, version: str):
        """初始化元素加载器，设置基本属性和缓存结构"""
        # 避免重复初始化
        if hasattr(self, "initialized") and self.initialized:
            return

        # 初始化基本属性
        self.worker_id = worker_id
        self.app = app
        self.platform = platform
        self.version = version

        # 缓存结构
        self.elements = {}  # 页面元素缓存: {page_name: {element_name: [(strategy, locator), ...]}}
        self._file_cache = {}  # 文件内容缓存: {file_path: content}

        # 缓存统计
        self._stats = {"hits": 0, "misses": 0, "start_time": time.time()}

        self.initialized = True
        logger.debug(f"Worker {worker_id} 初始化 ElementLoader 完成")

    @classmethod
    def get_instance(cls, worker_id: str):
        """获取指定worker_id的实例"""
        try:
            return cls._instances[worker_id]
        except KeyError:
            raise Exception(f"Worker {worker_id} 未初始化元素加载器")

    @classmethod
    def cleanup(cls, worker_id: str):
        """清理实例资源"""
        with cls._lock:
            if worker_id in cls._instances:
                instance = cls._instances[worker_id]
                instance._file_cache.clear()
                instance.elements.clear()
                del cls._instances[worker_id]
                logger.debug(f"Worker {worker_id} 清理 ElementLoader 完成")

    def load_page_elements(
        self, page_name: str
    ) -> Dict[str, List[Tuple[AppiumBy, str]]]:
        """加载页面元素，返回元素定位信息

        Args:
            page_name: 页面名称

        Returns:
            元素定位信息字典: {element_name: [(strategy, locator), ...]}
        """
        # 检查页面元素缓存
        if page_name in self.elements:
            self._stats["hits"] += 1
            logger.debug(f"缓存命中: 页面 {page_name} 元素")
            return self.elements[page_name]

        self._stats["misses"] += 1
        logger.debug(f"缓存未命中: 页面 {page_name} 元素，开始加载")

        # 构建文件路径
        file_path = Path(
            f"{ProjectPath.ELEMENTS_PATH.value}/{self.app.value}/{page_name}.toml"
        )
        self._validate_file(file_path)

        # 读取并解析文件
        page_elements = self._load_toml_file(file_path)

        # 解析元素
        parsed_elements = {}
        for element_name, element_info in page_elements.items():
            locators = self._parse_element(element_info)
            parsed_elements[element_name] = locators
            # logger.debug(f"加载元素: {locators[-1]}")

        # 缓存解析结果
        self.elements[page_name] = parsed_elements
        logger.debug(f"页面 {page_name} 元素加载完成，缓存大小: {len(parsed_elements)}")
        return self.elements[page_name]

    def _load_toml_file(self, file_path: Path) -> dict:
        """加载TOML文件内容，支持缓存"""
        file_path_str = str(file_path)

        # 检查缓存
        if file_path_str in self._file_cache:
            logger.debug(f"使用缓存的文件内容: {file_path_str}")
            return self._file_cache[file_path_str]

        # 读取文件
        with open(file_path, "rb") as f:
            content = tomllib.load(f)

        # 缓存文件内容
        self._file_cache[file_path_str] = content
        logger.debug(f"缓存文件内容: {file_path_str}")

        return content

    def _parse_element(self, element_info: dict) -> list:
        """解析元素配置，返回定位器列表"""
        try:
            # 获取平台特定的定位器
            base_loc: List = glom.glom(
                element_info, f"locator.{self.platform.value}", default=[]
            )
            if not base_loc:
                return []

            # 获取定位器描述
            loc_desc = glom.glom(element_info, "desc", default="未提供元素描述信息")

            # 按版本排序
            sorted_locs = sorted(
                base_loc,
                key=lambda x: Version.parse(x.get("version", "0.0.0")),
                reverse=True,
            )

            # 处理 "latest" 版本
            if self.version == "latest":
                locators = [self._parse_locator(loc) for loc in sorted_locs]
                locators.append(loc_desc)  # 添加描述信息
                return locators

            # 处理特定版本
            target_version = Version.parse(self.version)
            closest_lower = None
            lower_versions = []
            higher_versions = []

            for loc in sorted_locs:
                loc_version = Version.parse(loc.get("version", "0.0.0"))
                if loc_version <= target_version:
                    if closest_lower is None:
                        closest_lower = loc
                    lower_versions.append(loc)
                else:
                    higher_versions.append(loc)

            result = []
            # 如果找到了合适的版本，将其放在最前面
            if closest_lower:
                result.append(self._parse_locator(closest_lower))
                # 添加其他较低版本的定位器（除了已经添加的最接近版本）
                for loc in lower_versions:
                    if loc != closest_lower:
                        result.append(self._parse_locator(loc))
                # 添加较高版本的定位器
                for loc in higher_versions:
                    result.append(self._parse_locator(loc))
            else:
                # 如果没有找到较低版本，选择最接近的较高版本作为首选
                # 将较高版本按升序排列，选择最接近的版本
                if higher_versions:
                    # 按版本升序排列，找到最接近的较高版本
                    closest_higher_versions = sorted(
                        higher_versions,
                        key=lambda x: Version.parse(x.get("version", "0.0.0")),
                    )
                    # 优先使用最接近的较高版本
                    result.append(self._parse_locator(closest_higher_versions[0]))
                    # 添加其他较高版本的定位器
                    for loc in closest_higher_versions[1:]:
                        result.append(self._parse_locator(loc))
                else:
                    # 如果没有任何版本（理论上不会发生），使用所有定位器
                    for loc in sorted_locs:
                        result.append(self._parse_locator(loc))

            result.append(loc_desc)  # 添加描述信息
            return result

        except Exception as e:
            logger.error(f"解析元素配置失败: {element_info}, 错误: {str(e)}")
            raise

    def _parse_locator(self, loc_config: dict) -> Tuple[AppiumBy, str]:
        """解析定位器配置"""
        if "strategy" not in loc_config or "value" not in loc_config:
            raise ValueError(f"定位器配置不完整: {loc_config}")
        if not isinstance(loc_config["value"], str):
            raise TypeError(f"定位值必须为字符串: {loc_config}")

        strategy = self._get_locator_strategy(loc_config["strategy"])
        return (strategy, loc_config["value"])

    def _get_locator_strategy(self, locator_strategy: str) -> AppiumBy:
        """获取定位策略"""
        strategy_map = {
            # Android
            "id": AppiumBy.ID,
            "xpath": AppiumBy.XPATH,
            "android_uiautomator": AppiumBy.ANDROID_UIAUTOMATOR,
            "class": AppiumBy.CLASS_NAME,
            # iOS
            "accessibility id": AppiumBy.ACCESSIBILITY_ID,
            "predicate": AppiumBy.IOS_PREDICATE,
            "class_chain": AppiumBy.IOS_CLASS_CHAIN,
            "name": AppiumBy.NAME,
            # 跨平台
            "image": AppiumBy.IMAGE,
            "css": AppiumBy.CSS_SELECTOR,
            # Flutter
            "flutter_key": AppiumBy.FLUTTER_INTEGRATION_KEY,
        }
        if strategy_type := strategy_map.get(locator_strategy):
            return strategy_type
        raise ValueError(f"不支持的定位策略: {locator_strategy}")

    def _validate_file(self, file_path: Path):
        """验证文件是否存在且格式正确"""
        if not file_path.exists():
            raise FileNotFoundError(f"元素配置文件不存在: {file_path}")
        if file_path.suffix != ".toml":
            raise ValueError(f"仅支持TOML格式配置文件: {file_path}")

    def clear_cache(self, page_name: Optional[str] = None):
        """清除缓存

        Args:
            page_name: 指定页面名称，如果为None则清除所有缓存
        """
        if page_name:
            if page_name in self.elements:
                del self.elements[page_name]
                logger.info(f"已清除页面 {page_name} 的元素缓存")
        else:
            self.elements.clear()
            self._file_cache.clear()
            logger.info(f"Worker {self.worker_id} 已清除所有缓存")

        # 重置缓存统计
        self._reset_stats()

    def _reset_stats(self):
        """重置缓存统计数据"""
        self._stats = {"hits": 0, "misses": 0, "start_time": time.time()}

    def get_cache_stats(self) -> dict:
        """获取缓存统计信息"""
        total = self._stats["hits"] + self._stats["misses"]
        hit_ratio = self._stats["hits"] / total if total > 0 else 0

        return {
            "hits": self._stats["hits"],
            "misses": self._stats["misses"],
            "hit_ratio": hit_ratio,
            "uptime": time.time() - self._stats["start_time"],
            "pages_cached": len(self.elements),
            "files_cached": len(self._file_cache),
        }

    def preload_page(self, page_name: str):
        """预加载指定页面的元素

        Args:
            page_name: 页面名称
        """
        try:
            self.load_page_elements(page_name)
            logger.info(f"预加载页面元素成功: {page_name}")
            return True
        except Exception as e:
            logger.error(f"预加载页面元素失败: {page_name}, 错误: {str(e)}")
            return False
