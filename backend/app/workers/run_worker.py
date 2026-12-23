import logging

from redis import Redis
from rq import Queue, Worker

from app.core.config import get_settings
from app.workers.queue import QUEUE_NAME

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


def main() -> None:
    settings = get_settings()
    redis_conn = Redis.from_url(settings.REDIS_URL)
    queue = Queue(QUEUE_NAME, connection=redis_conn)
    worker = Worker([queue], connection=redis_conn)
    worker.work()


if __name__ == "__main__":
    main()
