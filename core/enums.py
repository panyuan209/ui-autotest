import os
from enum import Enum, unique


@unique
class App(Enum):
    DEMO = "demo"


@unique
class Env(Enum):
    PROD = "prod"
    TEST = "test"
    DEV = "dev"


@unique
class Platform(Enum):
    ANDROID = "android"
    IOS = "ios"
    WEB = "web"
    OTHER = "other"


@unique
class ProjectPath(Enum):
    # ROOTPATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ROOTPATH = "."
    LOG_PATH = os.path.join(ROOTPATH, "output", "logs")
    ALLURE_REPORT_PATH = os.path.join(ROOTPATH, "output", "report")
    ALLURE_RESULT_PATH = os.path.join(ROOTPATH, "output", "allure-results")
    SCREENSHOT_PATH = os.path.join(ROOTPATH, "output", "screenshot")
    XLOG_PATH = os.path.join(ROOTPATH, "output", "android_log")
    IOS_LOG_PATH = os.path.join(ROOTPATH, "output", "ios_log")
    VIDEO_PATH = os.path.join(ROOTPATH, "output", "videos")
    ELEMENTS_PATH = os.path.join(ROOTPATH, "data", "elements")
    CONFIG_PATH = os.path.join(ROOTPATH, "config")
    PERFORMANCE_TEMP_PATH = os.path.join(ROOTPATH, "data", "static")
    PACKAGE_PATH = os.path.join(ROOTPATH, "data", "packages")
    PERFORMANCE_PATH = os.path.join(ROOTPATH, "output", "performance_report")


@unique
class MetricType(Enum):
    CPU_USAGE = "1"
    LAUNCH = "5"
    PACKAGE_SIZE = "7"
    PAGE_LOAD = "8"
    MEM_INCREASE = "10"
    NOT_CONNECTED = "56"
