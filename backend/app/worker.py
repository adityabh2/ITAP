"""Entry point kept for ``python -m app.worker``; the worker lives in app.workers.worker."""
from .workers.worker import main

if __name__ == "__main__":
    main()
