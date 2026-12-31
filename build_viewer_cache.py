"""Build a private runtime cache from verified encrypted Spaces downloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile

from library_lock import MEDIA
from viewer_cache import Viewer, valid, write_cache


def entries(archive, expected, identity, stamps=False):
    with archive.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
            raise ValueError("Download checksum mismatch")
        stream.seek(0)
        seen = {}
        manifest = None
        with subprocess.Popen(['age', '-d', '-i', identity], stdin=stream, stdout=subprocess.PIPE) as process:
            with process.stdout as pipe:
                with tarfile.open(fileobj=pipe, mode='r|gz') as bundle:
                    for member in bundle:
                        name = member.name
                        if not valid(name) or not member.isfile() or name in seen or member.size > 64*1024**2:
                            raise ValueError("Unexpected bundle entry")
                        data = bundle.extractfile(member).read()
                        if name == 'SHA256.json':
                            if manifest is not None:
                                raise ValueError("Duplicate manifest")
                            manifest = json.loads(data)
                            continue
                        seen[name] = hashlib.sha256(data).hexdigest()
                        if stamps:
                            if not re.fullmatch(r'x-payout/stamp-supplement-\d{8}/(?:previews/[a-f0-9]{64}|part\d+/extracted/snapshot/stamps/pay-code-\d+)\.png', name):
                                continue
                        elif name.endswith('.py') or '/docs/' in name:
                            continue
                        yield name, data
                while pipe.read(1048576):
                    pass
            if process.wait() or not seen or seen != manifest:
                raise ValueError("Archive authentication or manifest failed")


def download(client, bucket, key, destination):
    from contextlib import closing
    with closing(client.get_object(Bucket=bucket, Key=key)['Body']) as body:
        with destination.open('xb') as output:
            for chunk in body.iter_chunks(1024 * 1024):
                output.write(chunk)
    return destination


def main():
    from itertools import chain
    import tempfile
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spaces-bucket', help='Treat viewer and stamps as private Spaces object keys')
    parser.add_argument('--credentials', type=Path)
    parser.add_argument('--region')
    for arg in ('viewer', 'stamps'):
        parser.add_argument('--' + arg, required=True)
    for arg in ('identity', 'output'):
        parser.add_argument('--' + arg, required=True, type=Path)
    for arg in ('viewer', 'stamps'):
        parser.add_argument('--' + arg + '-sha256', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    if args.output.exists() or args.output.resolve().is_relative_to(Path(__file__).resolve().parent):
        parser.error('Choose a new private output file outside the repository')
    keys = {}
    for name, relative in MEDIA.items():
        path = Path.home() / '.config' / relative
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise ValueError("Unsafe media identity")
        keys[name] = path.read_text()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
        file = Path(directory) / 'viewer.cache'
        if args.spaces_bucket:
            from saved_sync import spaces
            if not args.credentials or not args.region:
                parser.error('Supply scoped credentials and region for Spaces')
            client = spaces(args.credentials, args.region)
            support = download(client, args.spaces_bucket, args.viewer, file.parent / 'viewer.age')
            stamps = download(client, args.spaces_bucket, args.stamps, file.parent / 'stamps.age')
        else:
            support, stamps = Path(args.viewer), Path(args.stamps)
        sources = chain(entries(support, args.viewer_sha256, args.identity),
                        entries(stamps, args.stamps_sha256, args.identity, stamps=True))
        count = write_cache(file, keys, sources)
        viewer = Viewer(file, keys)
        try:
            for name in viewer.index:
                viewer.read(name)
        finally:
            viewer.close()
        os.link(file, args.output)
    print(f"Verified {count} encrypted entries")


if __name__ == '__main__':
    main()
