from datetime import datetime


class PageOperationError(Exception):
    """页面操作异常基类"""

    def __init__(self, message, page=None, element=None):
        super().__init__(message)
        self.timestamp = datetime.now()
        self.page = page
        self.element = element


class ElementNotFoundError(PageOperationError):
    """元素未找到异常"""

    def __init__(self, locator, **kwargs):
        message = f"元素定位失败: {locator}"
        super().__init__(message, **kwargs)
        self.locator = locator


class OperationFailedError(PageOperationError):
    """通用操作失败异常"""

    pass


class UnexpectedPopupError(PageOperationError):
    """意外弹窗异常"""

    pass
