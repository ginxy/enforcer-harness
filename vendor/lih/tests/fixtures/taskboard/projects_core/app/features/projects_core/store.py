from app.core import access, db


def insert(owner: str, values: dict) -> dict:
    item_id = db.new_id()
    db.execute(
        "INSERT INTO project (id, owner, name, description) VALUES (?, ?, ?, ?)",
        (item_id, owner, values["name"], values["description"]),
    )
    return get(item_id)


def get(item_id: str) -> dict | None:
    return db.one("SELECT * FROM project WHERE id = ?", (item_id,))


def list_for(user: str) -> list[dict]:
    return db.query(f"SELECT * FROM project WHERE {access.owner_clause()} ORDER BY rowid", (user,))
