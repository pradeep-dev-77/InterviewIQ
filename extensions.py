from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# In-memory storage is fine for one process on a laptop.
# With several gunicorn workers, use Redis: storage_uri="redis://localhost:6379"
limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")
