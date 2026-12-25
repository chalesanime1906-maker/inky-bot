"""Lưu trữ: MongoDB khi có MONGODB_URI, không thì file JSON bền trên đĩa.

Một giao diện duy nhất: get/put theo (collection, key) với document dict;
list_all để quét. Dữ liệu nhỏ (1 server) nên đơn giản vậy đủ.

Không Mongo thì mặc định lưu vào ``data/inky_store.json`` cạnh thư mục code
(trên Pika là ``dong-yan/data/inky_store.json``), ghi atomic qua file tạm +
os.replace nên restart/crash giữa chừng không làm hỏng hay mất dữ liệu.
Đổi vị trí bằng env ``DATA_DIR`` (thư mục) hoặc ``STORE_PATH`` (file).
"""
import copy
import json
import os
import tempfile
import threading
from pathlib import Path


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

    def put_many(self, docs) -> None:
        """Ghi nhiều document một lượt: trừ tiền người chơi + ghi
        cược vào phòng cùng một lần persist, crash giữa chừng
        không còn cảnh đã trừ $ mà cược biến mất (hoặc ngược lại)."""
        for coll, key, doc in docs:
            stored = copy.deepcopy(doc)
            stored["_id"] = str(key)
            self.data.setdefault(coll, {})[str(key)] = stored

    def list_all(self, coll: str) -> list[dict]:
        return [copy.deepcopy(d) for d in self.data.get(coll, {}).values()]

    def user(self, user_id: int) -> dict:
        return self.get("users", str(user_id)) or {
            "_id": str(user_id),
        }

    def save_user(self, user: dict) -> None:
        self.put("users", user["_id"], user)


class JsonFileStore(MemoryStore):
    """Cùng giao diện, backed bởi một file JSON ghi atomic sau mỗi thay đổi."""

    def __init__(self, path: str | Path):
        super().__init__()
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data = loaded
            except (ValueError, UnicodeDecodeError):
                # File hỏng (không nên xảy ra nhờ ghi atomic): giữ lại để
                # cứu thủ công thay vì ghi đè mất luôn, rồi bắt đầu trống.
                backup = self.path.with_suffix(".json.corrupt")
                os.replace(self.path, backup)
                print(f"[inky] File dữ liệu hỏng, đã giữ ở {backup}.")

    def _persist(self) -> None:
        """Ghi toàn bộ dữ liệu ra file tạm cùng thư mục rồi thay thế atomic."""
        fd, tmp = tempfile.mkstemp(dir=self.path.parent,
                                   prefix=self.path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def put(self, coll, key, doc):
        with self._lock:
            result = super().put(coll, key, doc)
            self._persist()
            return result

    def delete(self, coll, key):
        with self._lock:
            super().delete(coll, key)
            self._persist()

    def put_many(self, docs):
        with self._lock:
            MemoryStore.put_many(self, docs)
            self._persist()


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

    def put_many(self, docs):
        for coll, key, doc in docs:
            self.put(coll, key, doc)


def default_store_path() -> Path:
    raw = os.environ.get("STORE_PATH", "").strip()
    if raw:
        return Path(raw)
    data_dir = os.environ.get("DATA_DIR", "").strip()
    base = Path(data_dir) if data_dir else Path(__file__).resolve().parent.parent / "data"
    return base / "inky_store.json"


def make_store() -> MemoryStore:
    uri = os.environ.get("MONGODB_URI", "").strip()
    if uri:
        return MongoStore(uri, os.environ.get("MONGODB_DB", "inky_bot"))
    path = default_store_path()
    print(f"[inky] Không có MONGODB_URI — lưu bền vào {path}.")
    return JsonFileStore(path)
