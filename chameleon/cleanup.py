from .common import *
# ==============================================================================
# CLEANUP MANAGER
# ==============================================================================

class CleanupManager:
    @staticmethod
    def clear_cache(cancelled=lambda: False) -> Tuple[int, int]:
        count = size = 0
        for path in CACHE_DIR.rglob("*"):
            if cancelled():
                break
            if path.is_file() and not path.is_symlink() and path.suffix != ".tmp":
                length = path.stat().st_size
                path.unlink()
                count += 1
                size += length
        return count, size

    @staticmethod
    def get_cache_size(cancelled=lambda: False) -> int:
        size = 0
        for path in CACHE_DIR.rglob("*"):
            if cancelled():
                break
            try:
                if path.is_file() and not path.is_symlink() and path.suffix != ".tmp":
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

