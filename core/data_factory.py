from faker import Faker
from core.logger import app_logger as logger


class DataFactory:
    """数据工厂基类，提供生成数据的基础功能

    ApiClient 和 DBClient 采用懒加载，只有实际使用时才会初始化连接。
    """

    def __init__(self):
        self.faker = Faker("zh_CN")
        self._api_client = None
        self._db_client = None
        self._cleanup_handlers = []

    @property
    def api_client(self):
        if self._api_client is None:
            from utils.api_client import ApiClient

            self._api_client = ApiClient()
        return self._api_client

    @property
    def db_client(self):
        if self._db_client is None:
            from utils.db_client import DBClient

            self._db_client = DBClient.get_instance()
        return self._db_client

    def register_cleanup(self, handler):
        """注册清理函数"""
        self._cleanup_handlers.append(handler)
        logger.debug(f"注册清理处理器: {handler}")

    def cleanup(self):
        """清理资源"""
        logger.info("开始清理 DataFactory 资源")

        # 执行清理处理器
        for handler in self._cleanup_handlers:
            try:
                handler()
            except Exception as e:
                logger.error(f"清理处理器失败: {str(e)}")

        # 清理资源
        self._cleanup_handlers.clear()
        logger.info("清理 DataFactory 完成")

    def generate_fake_data(self, data_type, **kwargs):
        """生成假数据"""
        generator = getattr(self, f"_generate_{data_type}", None)
        if not generator:
            raise ValueError(f"不支持的数据类型: {data_type}")
        return generator(**kwargs)

    def get_db_data(self, table, conditions=None):
        """从数据库获取数据"""
        query = f"SELECT * FROM {table}"
        params = None
        if conditions:
            query += " WHERE " + " AND ".join([f"{k} = %s" for k in conditions.keys()])
            params = tuple(conditions.values())
        return self.db_client.query(query, params)

    def get_api_data(self, base_url, endpoint, params=None):
        """通过API获取数据"""
        return self.api_client.get(base_url, endpoint, params=params)
