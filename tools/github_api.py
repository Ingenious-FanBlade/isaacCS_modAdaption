"""Small REST client shared by the phase 1 workflow and repository setup."""

import base64
import json
import os
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


class APIError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(f"GitHub HTTP {status}: {message}")
        self.status = status


class GitHub:
    def __init__(self, repo, token, version="2022-11-28"):
        self.repo = repo
        self.token = token
        self.version = version
        self.url = os.environ.get("GITHUB_API_URL", "https://api.github.com")

    def request(self, method, path="", data=None):
        request = Request(self.url + f"/repos/{self.repo}" + path, method=method,
                          data=json.dumps(data).encode() if data is not None else None,
                          headers={"Authorization": f"Bearer {self.token}",
                                   "Accept": "application/vnd.github+json",
                                   "X-GitHub-Api-Version": self.version,
                                   "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=30) as response:
                body = response.read()
                return json.loads(body) if body else None
        except HTTPError as error:
            raise APIError(error.code, error.read().decode(errors="replace")) from error

    def pages(self, path):
        sep = "&" if "?" in path else "?"
        for page in range(1, 101):
            items = self.request("GET", f"{path}{sep}per_page=100&page={page}")
            yield from items
            if len(items) < 100:
                return
        raise ValueError(f"Too many paginated results for {path}")

    def file(self, path, revision):
        item = self.request("GET", f"/contents/{quote(path)}?ref={quote(revision, safe='')}")
        return base64.b64decode(item["content"]).decode("utf-8"), item["sha"]
