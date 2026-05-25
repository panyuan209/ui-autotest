import tomllib
from glom import glom
from core.enums import Env, ProjectPath


class ConfigLoader:
    _instance = None

    def __new__(cls, env):
        if cls._instance is None:
            cls._instance = super(ConfigLoader, cls).__new__(cls)
        return cls._instance

    def __init__(self, env: Env):
        self.env = env.value
        self.root_path = ProjectPath.ROOTPATH.value
        self._config = self.load_config()

    def __setitem__(self, key, value):
        """支持字典式赋值"""
        self._config[key] = value

    def __getitem__(self, key):
        """支持字典式访问"""
        return self._config[key]

    def _load_env_config(self):
        with open(f"{self.root_path}/config/{self.env}.toml", "rb") as f:
            return tomllib.load(f)

    def _load_base_config(self):
        with open(f"{self.root_path}/config/base.toml", "rb") as f:
            return tomllib.load(f)

    def load_config(self):
        return self._load_base_config() | self._load_env_config()

    def get(self, key: str):
        return glom(self._config, key)
