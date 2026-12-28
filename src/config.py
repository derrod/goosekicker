from dataclasses import dataclass
from pathlib import Path
from tomllib import load
from typing import Optional, Dict, Any
from shutil import which


@dataclass
class BotConfig:
    token: str
    guild: Optional[str]
    log_level: str
    concurrency_limit: int
    cache_dir: Path
    render_dir: Path
    cache_size: int
    asset_dir: Path

    @classmethod
    def from_toml(cls, data: Dict[str, str]):
        return cls(
            token=data['token'],
            guild=data.get('guild'),
            log_level=data['log_level'],
            concurrency_limit=int(data['concurrency_limit']),
            cache_dir=Path(data['cache_dir']),
            render_dir=Path(data['render_dir']),
            cache_size=int(data['cache_size']),
            asset_dir=Path(data['asset_dir']),
        )


@dataclass
class EncodingConfig:
    encoder: str
    ffmpeg_path: Path
    params: Dict[str, Any]
    threads: int

    @classmethod
    def from_toml(cls, data: Dict[str, Any]):
        return cls(
            encoder=data['encoder'],
            ffmpeg_path=Path(data['ffmpeg_path']),
            params=data['params'],
            threads=int(data.get('threads', 0)),
        )


@dataclass
class Asset:
    name: str
    file: Path
    fps: tuple[int, int]
    default: bool

    @classmethod
    def from_toml(cls, data: Dict[str, Any]):
        return cls(
            name=data['name'],
            file=Path(data['file']),
            fps=(data['fps'][0], data['fps'][1]),
            default=data.get('default', False),
        )


@dataclass
class Config:
    bot: BotConfig
    encoding: EncodingConfig
    assets: dict[str, Asset]

    @classmethod
    def load(cls, filename: str) -> Config:
        config_path = Path(filename)
        if not config_path.exists():
            raise ValueError(f'Config file {config_path} does not exist')

        with open(config_path, 'rb') as f:
            config = load(f)

        cfg = cls(
            bot=BotConfig.from_toml(config['bot']),
            encoding=EncodingConfig.from_toml(config['encoding']),
            assets={k: Asset.from_toml(asset) for k, asset in config['assets'].items()},
        )

        return cfg

    def validate(self):
        if not self.bot.asset_dir.exists():
            raise ValueError(f'Asset directory {self.bot.asset_dir} does not exist')
        if which(self.encoding.ffmpeg_path) is None:
            raise ValueError(f'FFmpeg executable not found at {self.encoding.ffmpeg_path}')

        for asset in self.assets.values():
            asset_path = self.bot.asset_dir / asset.file
            if not asset_path.exists():
                raise ValueError(f'Asset file {asset.file} does not exist')
