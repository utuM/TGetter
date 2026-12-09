"""Looks up the latest release on GitHub and downloads its zip. Standard library only.

Only public information is requested (the repository's latest release), with a generic
User-Agent and no account details. What is downloaded is not trusted: release.py checks the
signature and every file before anything is installed."""

import json
import os
import re
import urllib.error
import urllib.request

from tglauncher.release import ASSET_PREFIX, MAX_RELEASE_BYTES

API = 'https://api.github.com/repos/{repo}/releases/latest'
USER_AGENT = 'TGetter-launcher'
REPO_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$')
CONFIG_FILE = 'update.json'


class UpdateCheckError(Exception):
    """The update check failed. The message is meant for people."""


def read_repo(base):
    """'owner/name' from update.json, or '' when updates are not set up."""
    try:
        with open(os.path.join(base, CONFIG_FILE), encoding='utf-8') as f:
            repo = str(json.load(f).get('github_repo', '')).strip()
    except (OSError, ValueError, AttributeError):
        return ''
    return repo if REPO_RE.match(repo) else ''


def _get(url, timeout, accept='application/vnd.github+json'):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': accept})
    return urllib.request.urlopen(req, timeout=timeout)   # noqa: S310 (https URL built above)


def latest_release(repo, timeout=8, opener=None):
    """{'version', 'tag', 'notes', 'url', 'asset_name', 'asset_url', 'size'}.
    Raises UpdateCheckError when there is no usable release or GitHub cannot be reached."""
    if not REPO_RE.match(repo or ''):
        raise UpdateCheckError(f'"{repo}" is not a GitHub repository name (owner/name).')
    try:
        with (opener or _get)(API.format(repo=repo), timeout) as resp:
            info = json.loads(resp.read(2 * 2 ** 20).decode('utf-8'))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateCheckError(f'No published release found in {repo} (or the repository is private).')
        if e.code == 403:
            raise UpdateCheckError('GitHub refused the request (too many checks in an hour). Try again later.')
        raise UpdateCheckError(f'GitHub answered with error {e.code}.')
    except (urllib.error.URLError, OSError) as e:
        raise UpdateCheckError(f'GitHub could not be reached ({getattr(e, "reason", e)}).')
    except ValueError:
        raise UpdateCheckError('GitHub sent an answer that could not be read.')

    tag = str(info.get('tag_name') or '')
    assets = [a for a in info.get('assets') or []
              if str(a.get('name', '')).startswith(ASSET_PREFIX) and str(a.get('name', '')).endswith('.zip')]
    if not tag or not assets:
        raise UpdateCheckError(f'The latest release of {repo} has no {ASSET_PREFIX}<version>.zip file.')
    asset = assets[0]
    url = str(asset.get('browser_download_url', ''))
    if not url.startswith('https://github.com/'):
        raise UpdateCheckError('The release file is not hosted on GitHub.')
    return {'version': tag.lstrip('vV'), 'tag': tag, 'notes': str(info.get('body') or '').strip(),
            'url': str(info.get('html_url', '')), 'asset_name': str(asset['name']), 'asset_url': url,
            'size': int(asset.get('size') or 0)}


def download(url, dest, progress=None, timeout=30, opener=None):
    """Downloads url to dest (via dest + '.part'). progress(done, total) is called as data arrives."""
    if not url.startswith('https://'):
        raise UpdateCheckError('Only https downloads are allowed.')
    tmp = dest + '.part'
    try:
        with (opener or _get)(url, timeout, 'application/octet-stream') as resp, open(tmp, 'wb') as f:
            total = int(resp.headers.get('Content-Length') or 0)
            if total > MAX_RELEASE_BYTES:
                raise UpdateCheckError('The release file is far too large.')
            done = 0
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                done += len(chunk)
                if done > MAX_RELEASE_BYTES:
                    raise UpdateCheckError('The release file is far too large.')
                f.write(chunk)
                if progress:
                    progress(done, total)
        os.replace(tmp, dest)
    except (urllib.error.URLError, OSError) as e:
        raise UpdateCheckError(f'The download failed ({getattr(e, "reason", e)}).')
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dest
