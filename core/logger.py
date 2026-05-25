import os
from datetime import datetime
from loguru import logger
from contextvars import ContextVar
from core.enums import ProjectPath


class AppLogger:
    def __init__(self, log_level="INFO"):
        self.log_level = log_level
        self.logger = logger
        self.log_file = (
            f"{ProjectPath.LOG_PATH.value}/{datetime.now().strftime('%Y-%m-%d')}.log"
        )
        # 使用 ContextVar 来存储当前上下文的用例信息
        self._case_name = ContextVar("case_name", default="N/A")
        self._case_id = ContextVar("case_id", default="N/A")
        # 缓存绑定的日志记录器
        self._bound_logger = None

        os.makedirs(ProjectPath.LOG_PATH.value, exist_ok=True)

        # 配置日志格式，固定位置输出用例名称和用例ID
        self.logger.add(
            self.log_file,
            level=log_level,
            rotation="00:00",
            retention="10 days",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <3} | {extra[case_name]: <3} | {extra[case_id]: <3} | {message}",
            encoding="utf-8",
            enqueue=False,
        )

    def bind(self, case_name=None, case_id=None):
        """绑定用例名称和用例ID到当前上下文"""
        if case_name is not None:
            self._case_name.set(case_name)
        if case_id is not None:
            self._case_id.set(case_id)
        # 缓存绑定的日志记录器
        if not self._bound_logger:
            self._bound_logger = self.logger.bind(
                case_name=self._case_name.get(), case_id=self._case_id.get()
            )
        return self._bound_logger

    def debug(self, message):
        self.bind().debug(message)

    def info(self, message):
        self.bind().info(message)

    def error(self, message):
        self.bind().error(message)

    def warning(self, message):
        self.bind().warning(message)

    def set_case_info(self, case_name, case_id):
        """设置用例名称和用例ID"""
        self._case_name.set(case_name)
        self._case_id.set(case_id)
        # 清空缓存的日志记录器
        self._bound_logger = None

    def clear_case_info(self):
        """清空用例名称和用例ID"""
        self._case_name.set("N/A")
        self._case_id.set("N/A")
        # 清空缓存的日志记录器
        self._bound_logger = None

    def case_context(self, case_name, case_id):
        """上下文管理器，用于临时设置用例名称和用例ID"""
        return self.CaseContext(self, case_name, case_id)

    class CaseContext:
        def __init__(self, logger, case_name, case_id):
            self.logger = logger
            self.case_name = case_name
            self.case_id = case_id
            self.original_case_name = None
            self.original_case_id = None

        def __enter__(self):
            # 保存原始值
            self.original_case_name = self.logger._case_name.get()
            self.original_case_id = self.logger._case_id.get()
            # 设置新值
            self.logger.set_case_info(self.case_name, self.case_id)
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            # 恢复原始值
            self.logger.set_case_info(self.original_case_name, self.original_case_id)


# 全局单例
app_logger = AppLogger()
