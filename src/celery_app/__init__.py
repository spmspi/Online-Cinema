import os  # Noqa 401


environment = os.getenv("ENVIRONMENT", "developing")

if environment == "testing":
    from src.database.session_sqlite import (
        get_sqlite_db as get_db,
    )
    from src.database.session_sqlite import (
        get_sqlite_db_contextmanager as get_db_contextmanager,
    )
else:
    from src.database.session_postgres import (
        get_postgresql_db as get_db,
    )
    from src.database.session_postgres import (
        get_postgresql_db_contextmanager as get_db_contextmanager,
    )
