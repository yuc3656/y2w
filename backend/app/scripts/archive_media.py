"""手工初始化、预览、归档及按任务恢复。定时触发只由 Y2W 调度器负责。"""
import argparse
import logging

from app.services.media_archive import MediaArchive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", action="store_true", help="绑定空白归档目录")
    group.add_argument("--dry-run", action="store_true", help="只读统计可迁移的源文件")
    group.add_argument("--execute", action="store_true", help="归档并清理已验证的本地媒体")
    group.add_argument("--restore", metavar="TASK_ID", help="校验并恢复媒体到原目录")
    parser.add_argument("--limit", type=int, help="最多处理的任务数")
    args = parser.parse_args()
    if args.limit is not None and (args.limit <= 0 or args.init or args.restore):
        parser.error("--limit 仅用于预览和执行，必须为正整数")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    archive = MediaArchive()
    if args.init:
        print("Y2W_ARCHIVE_DISK_ID=" + archive.disk.initialize())
    elif args.restore:
        archive.restore(args.restore)
    else:
        result = archive.run(dry_run=args.dry_run, limit=args.limit)
        if result["conflicts"] or result["offline"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
