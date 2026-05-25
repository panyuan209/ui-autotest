# Appium UI 自动化测试框架

[![Python](https://img.shields.io/badge/Python-3.13%2B-blue)](https://www.python.org/)
[![Appium](https://img.shields.io/badge/Appium-2.0%2B-brightgreen)](http://appium.io/)
[![Allure Report](https://img.shields.io/badge/Allure-2.13.5-orange)](https://github.com/allure-framework/allure2)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

一个基于 Appium 的移动应用 UI 自动化测试框架，支持 Android 和 iOS 平台。本框架采用 Page Object 设计模式，提供了完整的移动应用测试解决方案，包括设备管理、性能监控、数据收集和结果分析等核心功能。

## 特性

- 基于 Page Object 模式，结构清晰，易于维护
- 支持 Android/iOS 多平台
- 支持多设备并行测试
- 提供丰富的性能监控工具
- 集成 Allure 测试报告
- 支持多种性能指标监控（内存、CPU、启动时间等）
- 多环境配置管理
- 异常重试和错误截图
- 策略模式的性能指标收集
- 自动弹窗处理
- 图像定位和 SSIM 相似度对比

## 系统要求

- Python 3.13+
- Node.js 14+
- Java 8+
- Android SDK (Android 测试)
- Xcode (iOS 测试)
- Appium 2.0+

## 目录结构

```
├── config/                 # 配置文件目录
│   ├── base.toml           # 基础配置
│   ├── dev.toml            # 开发环境配置
│   ├── test.toml           # 测试环境配置
│   └── prod.toml           # 生产环境配置
├── core/                   # 核心模块
│   ├── appium_server.py    # Appium 服务管理
│   ├── base_page.py        # 页面基类
│   ├── config.py           # 配置管理
│   ├── data_factory.py     # 数据工厂
│   ├── device_manager.py   # 设备管理
│   ├── driver_manager.py   # 驱动管理
│   ├── element_loader.py   # 元素加载器
│   ├── enums.py            # 枚举定义
│   ├── exceptions.py       # 异常定义
│   ├── initializer.py      # 框架初始化
│   ├── logger.py           # 日志管理
│   └── wda_manager.py      # iOS WDA 管理
├── data/                   # 测试数据
│   ├── elements/           # 页面元素定位配置
│   ├── demo_test_data/     # Demo 测试数据
│   └── packages/           # 测试应用包
├── pages/                  # 页面对象 (Page Object)
│   ├── home_page.py        # 首页
│   ├── login_page.py       # 登录页
│   └── settings_page.py    # 设置页
├── tests/                  # 测试用例
│   └── demo/               # Demo 示例测试
├── utils/                  # 工具模块
│   ├── api_client.py       # API 客户端
│   ├── db_client.py        # 数据库客户端
│   ├── get_cpu_usage.py    # CPU 使用率监控
│   ├── get_launch_time.py  # 启动时间监控
│   ├── get_memory_usage.py # 内存使用监控
│   ├── get_page_load_time.py # 页面加载时间监控
│   ├── ios17_perf.py       # iOS 17 性能监控
│   ├── metric_collector.py # 性能指标收集器
│   ├── metric_strategies.py # 指标收集策略
│   └── utils.py            # 通用工具函数
├── output/                 # 输出目录
│   ├── allure-results/     # Allure 结果
│   ├── logs/               # 日志文件
│   ├── screenshot/         # 截图
│   └── report/             # 测试报告
├── conftest.py             # Pytest 配置
├── run_tests.py            # 测试执行脚本
└── README.md               # 项目说明
```

## 安装

1. 克隆项目:

```bash
git clone https://github.com/your-org/appium-ui-test-framework.git
cd appium-ui-test-framework
```

2. 创建并激活虚拟环境:

```bash
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
.venv\Scripts\activate     # Windows
```

3. 安装依赖:

```bash
pip install -e .
```

4. 安装 Appium:

```bash
npm install -g appium
appium driver install uiautomator2
appium driver install xcuitest
```

5. 安装 Allure (可选):

```bash
# macOS
brew install allure

# Windows
scoop install allure
```

## 配置

1. 环境配置文件位于 `config/` 目录:
   - `base.toml`: 基础配置
   - `dev.toml`: 开发环境
   - `test.toml`: 测试环境
   - `prod.toml`: 生产环境

2. 在 `base.toml` 中配置应用信息:
```toml
[demo]
android.appPackage = "com.your.app"
ios.bundleId = "com.your.app"
```

3. 在 `base.toml` 中配置设备:
```toml
[devices]
your_android_device = "DEVICE_UDID"
your_ios_device = "DEVICE_UDID"
```

4. 元素定位配置位于 `data/elements/` 目录，按应用名组织:
```toml
# data/elements/demo/home.toml
[title]
desc = "首页标题"
locator.android = [
    { strategy = "id", value = "com.example:id/title", version = "1.0.0" },
]
locator.ios = [
    { strategy = "accessibility id", value = "home_title", version = "1.0.0" },
]
```

## 快速开始

### 1. 创建你的 Page Object

```python
from core.base_page import BasePage
from core.element_loader import ElementLoader
from utils.utils import get_worker_id


class MyPage(BasePage):
    def __init__(self, driver):
        super().__init__(driver)
        self.elements = ElementLoader.get_instance(
            get_worker_id()
        ).load_page_elements("my_page")

    def click_button(self):
        self.click(self.elements["my_button"])
```

### 2. 编写测试用例

```python
import pytest
from pages.my_page import MyPage


class TestMyApp:
    @pytest.fixture(autouse=True)
    def setup(self, init_framework_for_worker):
        self.driver = init_framework_for_worker.driver

    def test_page_loads(self):
        page = MyPage(self.driver)
        assert page.is_element_present(page.elements["title"])[1]
```

### 3. 运行测试

```bash
# 运行 demo 示例
python run_tests.py --env test --platform android --app demo

# 按标签运行
python run_tests.py --mark demo --platform android

# 指定设备和版本
python run_tests.py --env test --platform android --app demo --app_version 1.0.0 --devices my_device
```

## 核心功能

### Page Object 基类

`BasePage` 提供了丰富的移动端操作封装:

- 元素查找（支持多定位器回退、滚动查找、图像定位）
- 点击/双击
- 文本输入
- 滑动操作（全屏/区域内）
- 截图（页面/元素）
- SSIM 相似度对比
- 弹窗自动处理
- 页面布局稳定性检测
- 日夜模式切换检测

### 元素加载器

`ElementLoader` 支持:
- 按平台加载元素定位
- 版本感知匹配
- 多版本定位器回退
- 文件级和元素级缓存

### 性能指标收集

基于策略模式的跨平台性能指标收集:
- CPU 使用率
- 内存使用量
- 应用启动时间
- 页面加载时间
- 安装包大小

扩展新指标:

```python
from utils.metric_strategies import MetricStrategy, MetricStrategyFactory
from core.enums import MetricType, Platform


class MyMetricStrategy(MetricStrategy):
    def collect(self, metrics_type, **kwargs):
        # 实现你的指标收集逻辑
        return metrics_type.value, your_value

# 注册新策略
MetricStrategyFactory.register_strategy(
    Platform.ANDROID, MetricType.MY_METRIC, MyMetricStrategy
)
```

## 异常处理

框架提供了完善的异常处理机制:
- 自动截图和日志记录
- 弹窗自动处理
- 重试机制
- 详细的错误信息

## 日志系统

基于 loguru 实现的上下文感知日志系统:
- 按测试用例关联日志
- 自动记录用例 ID 和名称
- 日志分级管理
- 日志文件自动轮换

## 贡献指南

1. Fork 项目
2. 创建功能分支 (`git checkout -b feature/amazing-feature`)
3. 提交变更 (`git commit -m 'feat: add some amazing feature'`)
4. 推送到分支 (`git push origin feature/amazing-feature`)
5. 创建 Pull Request

## 许可证

MIT License
