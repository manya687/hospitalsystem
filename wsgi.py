from app import app, ensure_indexes


database = app.extensions["database"]
database.command("ping")
ensure_indexes(database)
