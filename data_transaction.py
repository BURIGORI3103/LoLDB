"""データ更新・PWA出力の中断を記録し、旧ファイルをまとめて復元する。"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile

from tqdm import tqdm


JOURNAL_NAME = ".loldb-update"
LOCK_NAME = ".loldb-update.lock"

_PWA_FILES = ("index.html", "sw.js", "manifest.json", ".nojekyll", "data/changelog_history.json")
PWA_OUTPUT_FILES = (*_PWA_FILES, *(f"dist/{name}" for name in _PWA_FILES), "LoLDB_dist.zip")


def json_bytes(value, *, trailing_newline=False):
    result = json.dumps(value, ensure_ascii=False, indent=2)
    return (result + ("\n" if trailing_newline else "")).encode("utf-8")


def revision(path):
    """ファイルの存在と内容を比較できる値にする。"""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


@contextmanager
def update_lock(root):
    """同じチェックアウトで参加する処理を直列化する。"""
    lock_path = root / LOCK_NAME
    with lock_path.open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            lock.seek(0)
            if os.name == "nt":
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_UN)


def remove_tree(path):
    """読み取り専用属性の付いた項目も削除する。

    C:\\Project は Google ドライブの同期対象で、作成から数秒でフォルダに読み取り専用属性が付く。
    Windows では読み取り専用のフォルダを削除できないため、その場合だけ属性を外して再試行する。
    """
    def clear_readonly(function, target, error):
        if not isinstance(error, PermissionError) or os.path.islink(target) or os.path.isjunction(target):
            raise error
        os.chmod(target, stat.S_IWRITE)
        function(target)

    shutil.rmtree(path, onexc=clear_readonly)


def require_recovered(root):
    if (root / JOURNAL_NAME / "pending.json").exists():
        raise RuntimeError("中断したデータ更新またはPWA出力があります。先に python merge_data.py --recover を実行してください。")


def _atomic_write(path, data):
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temp_path = Path(output.name)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _target(root, name, *, publication):
    relative = PurePosixPath(name)
    if publication:
        if name not in PWA_OUTPUT_FILES:
            raise ValueError("PWAの配布対象パスが不正です")
    elif (relative.as_posix() != name or len(relative.parts) != 2
          or relative.parts[0] not in {"champions_data", "strategy_data", "merged_data", "data", "docs"}
          or not (re.fullmatch(r"[A-Za-z0-9_.-]+\.json", relative.name)
                  # 取得の進み具合を記録する URL リスト（docs/LoL_URL_list.md）も、攻略JSONと同じ更新で反映する
                  or (relative.parts[0] == "docs" and re.fullmatch(r"[A-Za-z0-9_.-]+\.md", relative.name)))):
        raise ValueError("更新対象のJSONパスが不正です")
    target = root.joinpath(*relative.parts)
    if target.parent.resolve() != target.parent or target.is_symlink():
        raise ValueError("更新対象にリンクを使用できません")
    return target


def _restore(root, journal):
    marker = journal / "pending.json"
    record = json.loads(marker.read_text(encoding="utf-8"))
    publication = isinstance(record, dict) and record.get("kind") == "pwa"
    entries = record["entries"] if publication else record
    if not isinstance(entries, list):
        raise ValueError("復旧記録の形式が不正です")
    files = []
    seen = set()
    for index, entry in enumerate(entries):
        name, old_hash, new_hash = entry
        target = _target(root, name, publication=publication)
        if target in seen:
            raise ValueError("復旧記録のパスが重複しています")
        seen.add(target)
        current = revision(target)
        if current not in (old_hash, new_hash):
            raise RuntimeError(f"更新中に別の変更を検出しました: {name}")
        backup = journal / f"{index}.old"
        if old_hash is not None and revision(backup) != old_hash:
            raise RuntimeError(f"復旧用のデータが欠損または破損しています: {name}")
        files.append((target, current, old_hash, backup))
    for target, current, old_hash, backup in tqdm(reversed(files), total=len(files), desc="旧ファイルを復元"):
        if current == old_hash:
            continue
        if revision(target) != current:
            raise RuntimeError(f"復旧中に別の変更を検出しました: {target.name}")
        if old_hash is None:
            target.unlink()
        else:
            restored = journal / "restore.tmp"
            _atomic_write(restored, backup.read_bytes())
            os.replace(restored, target)
    marker.unlink()


def _recover_locked(root):
    journal = root / JOURNAL_NAME
    if journal.is_symlink() or journal.resolve() != journal:
        raise ValueError("復旧ディレクトリがリンクです")
    if not journal.exists():
        return False
    marker = journal / "pending.json"
    pending = marker.exists()
    if pending:
        _restore(root, journal)
    remove_tree(journal)
    return pending


def recover(root):
    # 相対パスのままだと、復旧ディレクトリの実体パスと一致せず「リンク」と誤判定する
    root = Path(root).resolve()
    with update_lock(root):
        return _recover_locked(root)


def publish(root, data, *, expected=None, publication=False):
    """全出力を準備してから置換し、完了前の中断では旧版へ戻す。"""
    root = root.resolve()
    with update_lock(root):
        publish_locked(root, data, expected=expected, publication=publication)


def publish_locked(root, data, *, expected=None, publication=False):
    """呼び出し元が update_lock を保持している間に一括反映する。"""
    root = Path(root).resolve()
    _recover_locked(root)
    if expected:
        # (パス, 読込時のrevision) を1組、または複数組のリストで受け取る。
        checks = [expected] if isinstance(expected[0], (str, os.PathLike)) else expected
        for index, (path, before) in enumerate(checks):
            if revision(Path(path)) != before:
                label = "マスター" if index == 0 else Path(path).name
                raise RuntimeError(f"処理開始後に{label}が更新されました。最初から実行してください。")
    journal = root / JOURNAL_NAME
    journal.mkdir()
    marker = journal / "pending.json"
    try:
        entries = []
        seen = set()
        for index, (path, content) in enumerate(tqdm(data, total=len(data), desc="更新を準備")):
            name = path.relative_to(root).as_posix()
            target = _target(root, name, publication=publication)
            if target in seen:
                raise ValueError(f"更新対象のパスが重複しています: {name}")
            seen.add(target)
            old_hash = revision(target)
            if old_hash is not None:
                backup = journal / f"{index}.old"
                _atomic_write(backup, target.read_bytes())
                if revision(backup) != old_hash:
                    raise RuntimeError(f"バックアップ中に別の変更を検出しました: {name}")
            _atomic_write(journal / f"{index}.new", content)
            entries.append((name, old_hash, hashlib.sha256(content).hexdigest()))
        record = {"kind": "pwa", "entries": entries} if publication else entries
        _atomic_write(marker, json.dumps(record, ensure_ascii=False).encode("utf-8"))
        for index, (name, old_hash, _) in enumerate(tqdm(entries, desc="検証済みファイルを反映")):
            target = _target(root, name, publication=publication)
            if revision(target) != old_hash:
                raise RuntimeError(f"置換前に別の変更を検出しました: {name}")
            os.replace(journal / f"{index}.new", target)
        marker.unlink()
    except BaseException:
        if marker.exists():
            _restore(root, journal)
        raise
    finally:
        if not marker.exists():
            remove_tree(journal)
