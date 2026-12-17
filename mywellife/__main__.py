import argparse
from datetime import datetime
import os
import threading

from .acceptance import AcceptanceModule
from .app import (
    Account,
    DEFAULT_BASE_PATH,
    create_server,
    normalize_base_path,
    run_scheduled_jobs,
)
from .task_management import TaskManagement
from .feishu import FeishuConfig


def main():
    parser = argparse.ArgumentParser(description="Run the MyWellife local application")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--base-path", default=DEFAULT_BASE_PATH)
    parser.add_argument("--secure-cookie", action="store_true")
    parser.add_argument("--run-scheduled-jobs", action="store_true")
    args = parser.parse_args()

    username = os.environ.get("MYWELLIFE_USERNAME", "")
    password = os.environ.get("MYWELLIFE_PASSWORD", "")
    if not username or not password:
        parser.error(
            "Set MYWELLIFE_USERNAME and MYWELLIFE_PASSWORD for the deployment account"
        )

    base_path = normalize_base_path(args.base_path)
    account = Account(username, password)
    configured_now = os.environ.get("MYWELLIFE_NOW")
    now = datetime.fromisoformat(configured_now) if configured_now else None
    if args.run_scheduled_jobs:
        run_scheduled_jobs(TaskManagement(os.environ.get("MYWELLIFE_DATA_FILE")), now)
        return
    data_file = os.environ.get("MYWELLIFE_DATA_FILE")
    server = create_server(
        args.host,
        args.port,
        base_path,
        account=account,
        secure_cookie=args.secure_cookie,
        data_file=data_file,
        now=now,
        business_modules=[AcceptanceModule(data_file)],
        feishu_config=FeishuConfig.from_environment(),
    )
    host, port = server.server_address[:2]
    print(f"MyWellife: http://{host}:{port}{base_path}", flush=True)
    scheduler_stop = threading.Event()

    def run_scheduler():
        while not scheduler_stop.is_set():
            run_scheduled_jobs(server.RequestHandlerClass.task_management, now)
            scheduler_stop.wait(60)

    scheduler = threading.Thread(target=run_scheduler, daemon=True)
    scheduler.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        scheduler_stop.set()
        scheduler.join(timeout=1)
        server.server_close()


if __name__ == "__main__":
    main()
