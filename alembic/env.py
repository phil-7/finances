from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.config import DATABASE_URL
from app.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

# A separate engine, so foreign keys stay off while batch mode rebuilds tables.
engine = create_engine(DATABASE_URL, poolclass=pool.NullPool)

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,  # SQLite cannot do most ALTER TABLE changes without this
    )
    with context.begin_transaction():
        context.run_migrations()
