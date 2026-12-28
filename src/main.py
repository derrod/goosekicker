import logging
import sys

from bot import GooseKicker9000
from config import Config

_log_dt_fmt = '%Y-%m-%d %H:%M:%S'
_log_fmt = '[{asctime}] [{levelname}] {name}: {message}'
logging.basicConfig(format=_log_fmt, datefmt=_log_dt_fmt, style='{', level=logging.INFO)
logger = logging.getLogger(__name__)


def main(argv: list[str]) -> int:
    # argparse is overkill, we just take it as the first arg
    if len(argv) != 2:
        raise ValueError('Expected exactly one argument')

    try:
        config = Config.load(argv[1])
        config.validate()
        root = logging.getLogger()
        root.setLevel(config.bot.log_level.upper())
        logging.info(f'Loaded config from {argv[1]}, log level set to {logging.getLevelName(root.level)}')
    except Exception as e:
        logger.error(f'Error loading config: {e!r}')
        return 1

    bot = GooseKicker9000(config)
    bot.run(config.bot.token, log_handler=None)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
