"""Trust checks for native code that Hyprland will open by pathname."""
import hashlib
import json
import os
from pathlib import Path
import stat


def cache_root():
    configured = Path(os.environ.get('XDG_CACHE_HOME', ''))
    base = configured if configured.is_absolute() else Path.home()/'.cache'
    return base/'omarchy/window-stash/preview-bridge'


def check_directory(root, directory, *, create=False):
    """Walk top down so another account cannot replace a checked component."""
    if not directory.is_absolute() or '..' in directory.parts or not directory.is_relative_to(root):
        raise RuntimeError('Invalid native bridge cache path: '+str(directory))
    uid = os.geteuid()
    for component in (*reversed(directory.parents), directory):
        try:
            info = component.lstat()
        except FileNotFoundError:
            if not create:
                raise
            component.mkdir(mode=0o700, exist_ok=True)
            info = component.lstat()
        ancestor = component in root.parents
        trusted_owner = info.st_uid == uid or (ancestor and info.st_uid == 0)
        # A system temporary directory can host a private cache. Its sticky bit
        # protects the next component, whose owner we check in turn.
        sticky_ancestor = ancestor and info.st_uid == 0 and info.st_mode & stat.S_ISVTX
        if (not stat.S_ISDIR(info.st_mode) or not trusted_owner
                or (info.st_mode & 0o022 and not sticky_ancestor)):
            raise RuntimeError('Unsafe native bridge cache directory: '+str(component)
                               +'. Use a user-owned cache inaccessible to other writers.')


def check_file(path, *, optional=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return
        raise
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise RuntimeError('Unsafe native bridge cache file: '+str(path)
                           +'. Use a fresh cache owned by your account.')


def artifact_metadata(root, path):
    """Return the identity only for an owner-protected, checksum-matched ELF."""
    check_directory(root, path.parent)
    check_file(path.parent/'.build.lock', optional=True)
    sidecar = path.with_suffix(path.suffix+'.json')
    check_file(path)
    check_file(sidecar)
    metadata = json.loads(sidecar.read_text())
    with path.open('rb') as binary:
        if binary.read(4) != b'\x7fELF':
            raise ValueError('Preview support is not an ELF binary')
        binary.seek(0)
        digest = hashlib.file_digest(binary, 'sha256').hexdigest()
    if not isinstance(metadata, dict) or metadata.pop('sha256', None) != digest:
        raise ValueError('Preview support failed its integrity check')
    return metadata


def verify_artifact(root, build):
    path = Path(build['path'])
    if artifact_metadata(root, path) != build:
        raise ValueError('Preview support metadata does not match the requested build')
