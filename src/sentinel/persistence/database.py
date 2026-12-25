from contextlib import AbstractContextManager

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


def build_engine(url: URL, timeout: int, pool_size: int) -> Engine:
    return create_engine(
        url,
        isolation_level="READ COMMITTED",
        pool_size=pool_size,
        max_overflow=0,
        pool_timeout=timeout,
        hide_parameters=True,
        connect_args={
            "connect_timeout": timeout,
            "options": f"-c statement_timeout={timeout * 1000} -c lock_timeout=1000",
        },
    )


def check_database(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            result: object = connection.scalar(text("SELECT 1"))
            return result == 1
    except SQLAlchemyError:
        return False


def unit_of_work(engine: Engine) -> AbstractContextManager[Session]:
    """One new session and transaction per attempt. Exit commits or rolls back and closes."""
    return sessionmaker(engine, autobegin=False, expire_on_commit=False).begin()
