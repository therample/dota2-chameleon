from .common import *
# ==============================================================================
# CLEANUP MANAGER
# ==============================================================================

class CleanupManager:
    @staticmethod
    def clear_cache() -> Tuple[int, int]:
        count = size = 0
        for path in CACHE_DIR.rglob("*"):
            if path.is_file() and path.suffix != ".tmp":
                length = path.stat().st_size
                path.unlink()
                count += 1
                size += length
        return count, size

    @staticmethod
    def get_cache_size() -> int:
        size = 0
        for path in CACHE_DIR.rglob("*"):
            try:
                if path.is_file():
                    size += path.stat().st_size
            except OSError:
                # The icon or font worker may have finished replacing a temporary file.
                continue
        return size

    @staticmethod
    def format_size(size: int) -> str:
        if size < 1024: return f"{size} B"
        elif size < 1024*1024: return f"{size/1024:.1f} KB"
        elif size < 1024*1024*1024: return f"{size/1024/1024:.1f} MB"
        else: return f"{size/1024/1024/1024:.2f} GB"

