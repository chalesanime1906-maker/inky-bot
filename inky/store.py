"""Lưu trữ: MongoDB khi có MONGODB_URI, không thì bộ nhớ (dev/test).

Một giao diện duy nhất cho cả hai: get/put theo (collection, key) với
document dict; list_all để quét. Dữ liệu nhỏ (1 server) nên đơn giản vậy đủ.
"""
import copy
import os


class MemoryStore:
    def __init__(self):
        self.data: dict[str, dict[str, dict]] = {}

    def get(self, coll: str, key: str) -> dict | None:
        doc = self.data.get(coll, {}).get(str(key))
        return copy.deepcopy(doc) if doc else None

    def put(self, coll: str, key: str, doc: dict) -> dict:
        stored = copy.deepcopy(doc)
        stored["_id"] = str(key)
        self.data.setdefault(coll, {})[str(key)] = stored
        return copy.deepcopy(stored)

    def delete(self, coll: str, key: str) -> None:
        self.data.get(coll, {}).pop(str(key), None)

    def list_all(self, coll: str) -> list[dict]:
        return [copy.deepcopy(d) for d in self.data.get(coll, {}).values()]

    def user(self, user_id: int) -> dict:
        return self.get("users", str(user_id)) or {
            "_id": str(user_id), "xp": 0, "level": 1, "chat_count": 0,
            "voice_minutes": 0, "quest": {}, "weekly": {},
        }

    def save_user(self, user: dict) -> None:
        self.put("users", user["_id"], user)


class MongoStore(MemoryStore):
    """Cùng giao diện, backed bởi MongoDB (pymongo đồng bộ, tải nhỏ)."""

    def __init__(self, uri: str, db_name: str = "inky_bot"):
        from pymongo import MongoClient
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.client.admin.command("ping")
        self.db = self.client[db_name]

    def get(self, coll, key):
        return self.db[coll].find_one({"_id": str(key)})

    def put(self, coll, key, doc):
        stored = dict(doc)
        stored["_id"] = str(key)
        self.db[coll].replace_one({"_id": str(key)}, stored, upsert=True)
        return stored

    def delete(self, coll, key):
        self.db[coll].delete_one({"_id": str(key)})

    def list_all(self, coll):
        return list(self.db[coll].find())


def make_store() -> MemoryStore:
    uri = os.environ.get("MONGODB_URI", "").strip()
    if uri:
        return MongoStore(uri, os.environ.get("MONGODB_DB", "inky_bot"))
    print("[inky] Không có MONGODB_URI — dùng bộ nhớ tạm (mất khi restart).")
    return MemoryStore()
