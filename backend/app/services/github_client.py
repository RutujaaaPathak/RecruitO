"""Read-only GitHub access. The only HTTP verb in this module is GET.

Requests go to one fixed host. An archive download may follow a single redirect to
GitHub's archive host, and never carries the token there. Nothing is written to disk.
A token is optional. With none configured, public data is read within the public limit.
"""
from datetime import datetime, timezone
import io
import os
import re
import tarfile
import zlib

import httpx

API, ARCHIVE = "https://api.github.com", "codeload.github.com"
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
MAX_ARCHIVE, MAX_UNPACKED = 25_000_000, 120_000_000
transport = None        # Tests replace this. Production uses the default network transport.


class GitHubError(Exception):
    """A message that is safe to show. retry says when trying again can help."""
    def __init__(self, message, retry=None, temporary=False):
        super().__init__(message)
        self.retry, self.temporary = retry, temporary or retry is not None


class NotFound(GitHubError):
    pass


def token():
    return os.getenv("GITHUB_TOKEN","").strip()


class GitHub:
    """One short-lived client. cache needs get(path) -> (etag, body) and put(path, etag, body)."""

    def __init__(self, cache=None):
        self.cache, self.calls, self.remaining = cache, 0, None
        headers = {"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"RecruitO"}
        self.secret = {"Authorization":"Bearer "+token()} if token() else {}
        self.client = httpx.Client(headers=headers,timeout=20,follow_redirects=False,transport=transport)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def fetch(self, path, params=None, headers=None):
        if not path.startswith("/") or path.startswith("//") or ".." in path:
            raise GitHubError("That GitHub address is not allowed.")
        self.calls += 1
        try:
            return self.client.get(API+path,params=params,headers={**self.secret,**(headers or {})})
        except httpx.TimeoutException:
            raise GitHubError("GitHub did not answer in time. Try again shortly.",temporary=True) from None
        except httpx.HTTPError:
            raise GitHubError("GitHub could not be reached. Check the connection and try again.",temporary=True) from None

    def check(self, r, what):
        if r.headers.get("x-ratelimit-remaining","").isdigit():
            self.remaining = int(r.headers["x-ratelimit-remaining"])
        if r.status_code in (403,429):
            wait = r.headers.get("retry-after","")
            reset = r.headers.get("x-ratelimit-reset","")
            now = datetime.now(timezone.utc).timestamp()
            if wait.isdigit() or self.remaining==0 or r.status_code==429:
                at = now+int(wait) if wait.isdigit() else float(reset) if reset.isdigit() else now+60
                at = min(max(at,now+5),now+3700)
                clock = datetime.fromtimestamp(at,timezone.utc)
                raise GitHubError(f"GitHub's request limit is used up. It resets at {clock:%H:%M} UTC.",retry=clock)
            raise GitHubError(f"GitHub refused access to {what}.")
        if r.status_code in (404,451):
            raise NotFound(f"GitHub has no public {what} with that name.")
        if r.status_code in (301,302,307,308):
            raise GitHubError(f"This {what} was renamed or moved. Refresh your repository list.")
        if r.status_code==409:
            raise GitHubError("This repository is empty.")
        if r.status_code>=500:
            raise GitHubError("GitHub has a temporary problem. Try again shortly.",temporary=True)
        if r.status_code not in (200,304):
            raise GitHubError(f"GitHub returned an unexpected answer ({r.status_code}).")

    def json(self, path, what="page", params=None, cached=True):
        """GET one JSON document, revalidating a stored copy with its ETag."""
        key = path+("?"+"&".join(f"{k}={v}" for k,v in sorted(params.items())) if params else "")
        old = self.cache.get(key) if self.cache and cached else None
        r = self.fetch(path,params,{"If-None-Match":old[0]} if old else None)
        self.check(r,what)
        if r.status_code==304 and old:
            return old[1]
        try:
            body = r.json()
        except ValueError:
            raise GitHubError("GitHub sent an unreadable answer.",temporary=True) from None
        if self.cache and cached and r.headers.get("etag"):
            self.cache.put(key,r.headers["etag"],body)
        return body

    def pages(self, path, what, params=None, limit=3):
        """Follow page numbers up to a limit. Returns the rows and whether more exist."""
        rows = []
        for page in range(1,limit+1):
            batch = self.json(path,what,{**(params or {}),"per_page":100,"page":page})
            if not isinstance(batch,list):
                break
            rows += batch
            if len(batch)<100:
                return rows, False
        return rows, True

    def user(self, login, cached=True):
        if not LOGIN.fullmatch(login):
            raise GitHubError("Enter a GitHub username, not a link or an email address.")
        return self.json(f"/users/{login}","profile",cached=cached)

    def repositories(self, login):
        rows, more = self.pages(f"/users/{login}/repos","profile",{"type":"owner","sort":"pushed"})
        return [r for r in rows if not r.get("private")], more

    def archive(self, name, commit, wanted):
        """Read selected files of one commit from the source archive, entirely in memory."""
        r = self.fetch(f"/repos/{name}/tarball/{commit}")
        if r.status_code not in (302,200):
            self.check(r,"repository")
        found, size = {}, 0
        if r.status_code==200:
            data = r.content
        else:
            target = httpx.URL(r.headers.get("location",""))
            if target.scheme!="https" or target.host!=ARCHIVE:
                raise GitHubError("GitHub pointed to an unexpected download address.")
            self.calls += 1
            buffer = io.BytesIO()
            try:
                with self.client.stream("GET",target) as response:      # No token on this host.
                    if response.status_code!=200:
                        raise GitHubError("GitHub could not prepare the source archive.",temporary=True)
                    for part in response.iter_bytes():
                        size += len(part)
                        if size>MAX_ARCHIVE:
                            raise GitHubError("This repository is too large to analyze (over 25 MB compressed).")
                        buffer.write(part)
            except httpx.HTTPError:
                raise GitHubError("The source download was interrupted. Try again shortly.",temporary=True) from None
            data = buffer.getvalue()
        try:
            total = 0
            with tarfile.open(fileobj=io.BytesIO(data),mode="r|gz") as tar:
                for member in tar:
                    total += member.size
                    if total>MAX_UNPACKED:
                        raise GitHubError("This repository is too large to analyze when unpacked.")
                    path = member.name.split("/",1)[-1]
                    if member.isreg() and path in wanted and member.size<=wanted[path]+16:
                        found[path] = tar.extractfile(member).read()
        except (tarfile.TarError,zlib.error,EOFError,OSError):
            raise GitHubError("The source archive could not be read.",temporary=True) from None
        return found
