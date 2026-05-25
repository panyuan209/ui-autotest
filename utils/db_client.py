import pymysql
from utils.utils import get_worker_id


class DBClient:
    _instances = {}

    @classmethod
    def get_instance(cls):
        """
        获取DBClient实例，根据当前worker_id复用已有实例
        :return: DBClient实例
        """
        worker_id = get_worker_id()

        if worker_id not in cls._instances:
            cls._instances[worker_id] = cls()

        return cls._instances[worker_id]

    @classmethod
    def cleanup(cls, worker_id=None):
        """
        关闭指定worker_id的数据库连接
        :param worker_id: 工作进程ID，如果为None则使用当前worker_id
        """
        if worker_id is None:
            worker_id = get_worker_id()

        if worker_id in cls._instances:
            try:
                cls._instances[worker_id].close()
            except Exception as e:
                print(f"关闭数据库连接失败: {e}")
            del cls._instances[worker_id]

    @classmethod
    def cleanup_all(cls):
        """
        关闭所有数据库连接，应在测试会话结束时调用
        """
        for worker_id, instance in list(cls._instances.items()):
            cls.cleanup(worker_id)

    def __init__(self):
        """
        初始化数据库客户端
        """
        from core.config import ConfigLoader

        self.config = ConfigLoader._instance
        self.connection = None

    def connect(self):
        """建立数据库连接"""
        if not self.connection:
            self.connection = pymysql.connect(
                host=self.config.get("db.host"),
                user=self.config.get("db.user"),
                password=self.config.get("db.password"),
                database=self.config.get("db.database"),
                charset="utf8mb4",
                cursorclass=pymysql.cursors.DictCursor,
            )

    def query(self, sql, params=None):
        """
        执行SQL查询
        :param sql: SQL语句
        :param params: 查询参数
        :return: 查询结果
        """
        self.connect()
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()
        except pymysql.Error as e:
            raise Exception(f"数据库查询失败: {str(e)}")

    def execute(self, sql, params=None):
        """
        执行SQL语句（增删改）
        :param sql: SQL语句
        :param params: 参数
        :return: 影响的行数
        """
        self.connect()
        try:
            with self.connection.cursor() as cursor:
                rows = cursor.execute(sql, params)
                self.connection.commit()
                return rows
        except pymysql.Error as e:
            if self.connection:
                self.connection.rollback()
            raise Exception(f"数据库操作失败: {str(e)}")

    def close(self):
        """关闭数据库连接"""
        if self.connection:
            self.connection.close()
            self.connection = None
