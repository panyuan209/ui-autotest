# UI AutoTest

基于 Appium 的跨平台移动端 UI 自动化测试框架。采用 Page Object 模式，支持元素定位外置、版本感知匹配、弹窗自愈、视觉验证和性能指标采集。

<p align="left">
  <img src="https://img.shields.io/badge/Python-3.13%2B-blue?logo=python" />
  <img src="https://img.shields.io/badge/Appium-2.0%2B-brightgreen?logo=appium" />
  <img src="https://img.shields.io/badge/License-MIT-yellow" />
</p>

## 特性

- **元素外置 + 版本感知** — 定位策略写入 TOML 文件，框架根据 `app_version` 自动选择 ≤ 目标版本的最新定位器，App 升级只需加一行配置
- **弹窗自愈** — `click` / `input_text` 操作失败时自动捕获弹窗 → 关闭 → 重试，上限 3 次，无需手写 try/except
- **链式调用** — 所有动作方法返回 `self`，支持 `page.click(a).input_text(b, "admin").click(c)` 流式 API
- **视觉验证** — 内置 SSIM / 感知哈希 / 直方图三种算法，`check_element_ui_change()` 一行完成截图 + 对比 + 判定
- **指标采集** — 策略模式实现 CPU / 内存 / 启动 / 加载时间采集，`MetricsCollector.collect_metrics()` 自动适配平台
- **多设备并行** — 基于 pytest-xdist，自动端口分配、设备池管理、worker 级资源隔离

## 架构概览

```
┌──────────────────────────────────────────────────────────────┐
│                    测试用例 (pytest)                           │
│                  tests/demo/test_demo.py                      │
├──────────────────────────────────────────────────────────────┤
│  pages/                │                                     │
│  LoginPage · HomePage  │  Page Object 层，继承 BasePage       │
├────────────────────────┼─────────────────────────────────────┤
│  core/                                              │  data/ │
│  BasePage · ElementLoader · ImageAnalyzer           │ 元素定位 │
│  DriverManager · DeviceManager · AppiumServer       │ 外置为  │
│  Initializer · ConfigLoader · Logger                │ TOML    │
├─────────────────────────────────────────────────────┴────────┤
│  utils/                                                       │
│  MetricCollector · MetricStrategy · CPU · Memory · LaunchTime │
└──────────────────────────────────────────────────────────────┘
```

## 项目结构

```
├── config/              # 多环境配置（base + dev/test/prod）
├── core/                # 框架核心
│   ├── base_page.py     # Page Object 基类（查找/点击/滑动/截图/对比）
│   ├── element_loader.py# 元素加载器（版本感知 + 缓存）
│   ├── image_analyzer.py# 图像分析器（SSIM/哈希/亮度，独立模块）
│   ├── driver_manager.py# 驱动管理（Android/iOS 自适应）
│   ├── device_manager.py# 设备池（自动发现 + 分配）
│   ├── appium_server.py # Appium 服务生命周期管理
│   ├── initializer.py   # 框架初始化（一行启动全部组件）
│   ├── config.py        # TOML 配置加载与合并
│   ├── data_factory.py  # 测试数据工厂（Faker + API + DB）
│   ├── logger.py        # 日志管理（loguru + ContextVar）
│   └── enums.py         # 枚举定义（App/Env/Platform/MetricType）
├── data/                # 测试数据
│   ├── elements/demo/   # 示例应用元素定位配置
│   └── demo_test_data/  # 示例测试数据
├── pages/               # Page Object 示例（LoginPage · HomePage · SettingsPage）
├── tests/demo/          # 示例测试用例
├── utils/               # 工具模块
│   ├── metric_collector.py  # 性能指标收集器（策略工厂）
│   ├── metric_strategies.py # 指标收集策略（Android/iOS 各平台）
│   ├── get_cpu_usage.py     # CPU 使用率监控
│   ├── get_memory_usage.py  # 内存增量监控
│   ├── get_launch_time.py   # 启动时间监控
│   ├── get_page_load_time.py# 页面加载时间监控
│   ├── api_client.py        # HTTP API 客户端
│   ├── db_client.py         # 数据库客户端
│   └── utils.py             # 通用工具函数
├── conftest.py          # pytest fixtures & 命令行参数
├── run_tests.py         # 测试入口脚本
└── pyproject.toml       # 项目依赖与配置
```

## 快速开始

### 环境要求

- Python 3.13+
- Android: adb 可用 + 已连接设备/模拟器
- iOS: 已安装 [WebDriverAgent](https://github.com/appium/WebDriverAgent)
- Appium 2.0+：`npm install -g appium && appium driver install uiautomator2 xcuitest`

### 安装

```bash
git clone <repo-url> && cd ui-autotest
pip install -e .
```

### 运行测试

```bash
# 运行 demo 示例
python run_tests.py --platform android --app demo

# 并行执行
pytest tests/ -n auto --env test

# 按标签
pytest tests/ -m p0 --env test

# iOS
python run_tests.py --platform ios --app demo --devices=my_iphone
```

### 命令行参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--env` | 测试环境：`test` / `dev` / `prod` | `test` |
| `--platform` | 设备平台：`android` / `ios` | `android` |
| `--app` | 应用名称 | `demo` |
| `--app_version` | 应用版本 | `1.0.0` |
| `--app_package` | 应用包名（覆盖配置） | 空 |
| `--devices` | 指定设备名 | `auto` |

---

## 核心概念

### Page Object

继承 `BasePage`，通过 `ElementLoader` 加载元素定位，所有操作方法返回 `self` 支持链式调用：

```python
from core.base_page import BasePage
from core.element_loader import ElementLoader
from utils.utils import get_worker_id


class LoginPage(BasePage):
    def __init__(self, driver):
        super().__init__(driver)
        self.elements = ElementLoader.get_instance(
            get_worker_id()
        ).load_page_elements("login")

    def login(self, user: str, pwd: str):
        self.input_text(self.elements["username_input"], user) \
            .input_text(self.elements["password_input"], pwd) \
            .click(self.elements["login_button"])
        return self
```

### 元素定位配置

定位策略外置为 TOML 文件，按平台和版本组织：

```toml
# data/elements/myapp/login.toml
[username_input]
desc = "用户名输入框"
locator.android = [
    { strategy = "id", value = "com.example:id/username", version = "1.0.0" },
    { strategy = "id", value = "com.example:id/input_username", version = "2.0.0" },
]
locator.ios = [
    { strategy = "accessibility id", value = "username_field", version = "1.0.0" },
]
```

> `version` 控制匹配规则：框架选择 ≤ `app_version` 的最新定位器。传 `"1.5.2"` 命中 1.0.0 那条，传 `"2.0.0"` 命中 2.0.0。每条定位器按版本倒序排列为回退链，当前版本匹配失败时自动尝试低版本。

### 弹窗处理

配置 `COMMON_POPUPS` 后，`click` / `input_text` 自动享受弹窗保护。操作失败时框架遍历弹窗列表 → 点击关闭 → 重试操作，最多 3 次：

```python
# core/base_page.py 中已预置通用弹窗配置
COMMON_POPUPS = {
    "android": [
        (AppiumBy.XPATH, "//*[contains(@text, '跳过')]"),
        (AppiumBy.XPATH, "//*[contains(@text, '关闭')]"),
    ],
    "ios": [
        (AppiumBy.ACCESSIBILITY_ID, "CloseButton"),
    ],
}

# 用例中零额外代码 — 弹窗自动处理
page.click(some_element)
```

### 视觉验证

基于 OpenCV + scikit-image，支持 SSIM / 直方图 / 感知哈希 / 像素级四种对比算法：

```python
# 检测 UI 变化（截图 → 操作 → 截图 → 对比）
result = page.check_element_ui_change(
    page.elements["theme_switch"],
    action_callback=page.toggle_dark_mode,
    similarity_threshold=0.95,
)
# → {"similarity": 0.62, "has_changed": True}

# 独立使用 ImageAnalyzer（不依赖 WebDriver）
from core.image_analyzer import ImageAnalyzer
ImageAnalyzer().compare_ssim("before.png", "after.png")
```

| 对比方式 | API | 适用场景 |
|---------|-----|---------|
| **SSIM** | `method="ssim"` | 页面截图相似度（默认） |
| **直方图** | `method="histogram"` | 整体色调变化 |
| **像素级** | `method="pixel"` | 精确差异定位 |
| **感知哈希** | `method="hash"` | 快速去重筛查 |

### 性能指标采集

策略模式实现平台自适应，新指标只需注册策略类：

```python
from utils.metric_collector import MetricsCollector
from core.enums import MetricType, Platform

# 页面加载耗时
id, ms = MetricsCollector.collect_metrics(
    MetricType.PAGE_LOAD, Platform.ANDROID, page_name="首页"
)

# 内存增量
id, mb = MetricsCollector.collect_metrics(
    MetricType.MEM_INCREASE, Platform.ANDROID, mem_increase=[12.5, 18.3]
)

# 启动时间
id, ms_list = MetricsCollector.collect_metrics(
    MetricType.LAUNCH, Platform.ANDROID, launch_times=[1200, 1150, 1180]
)
```

## 编写测试

```python
import pytest
from pages.login_page import LoginPage


class TestLogin:
    @pytest.fixture(autouse=True)
    def setup(self, init_framework_for_worker):
        self.driver = init_framework_for_worker.driver

    def test_login(self):
        LoginPage(self.driver).login("admin", "password")
```

## 配置

多环境支持，`base.toml` 与环境文件自动合并，通过 `--env` 切换：

```toml
# config/base.toml
[appium]
server_url = "http://127.0.0.1"

[myapp]
android.appPackage = "com.example.app"
ios.bundleId = "com.example.app"

[devices]
my_phone = "YOUR_UDID"
```

## 开发指南

### 添加新应用

1. 在 `data/elements/` 下创建应用目录，按页面编写 TOML 元素配置
2. 在 `pages/` 下创建 Page Object 类，继承 `BasePage`
3. 在 `config/base.toml` 中注册应用的 `appPackage` / `bundleId`
4. 在 `tests/` 下创建测试用例

### 扩展指标

```python
from utils.metric_strategies import MetricStrategy, MetricStrategyFactory

class MyMetric(MetricStrategy):
    def collect(self, metrics_type, **kwargs):
        return metrics_type.value, your_value

MetricStrategyFactory.register_strategy(Platform.ANDROID, MetricType.CPU_USAGE, MyMetric)
```

## License

MIT
