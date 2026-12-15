"""Downloads. Asks sites to send nothing when a file hasn't changed since last time."""
import urllib.error
import urllib.request

READER = "Mozilla/5.0 (compatible; rss-reader/1.0)"
MAX_BYTES = 50_000_000


class Web:
    """One source's downloads. etag and modified are what the site said about the last copy."""

    def __init__(self, etag=None, modified=None):
        self.etag, self.modified = etag, modified

    def get(self, url, agent=READER, only_if_changed=False):
        """The file's bytes, or None when only_if_changed is set and the file hasn't changed."""
        request = urllib.request.Request(url)
        if agent:
            request.add_header("User-Agent", agent)
        if only_if_changed and self.etag:
            request.add_header("If-None-Match", self.etag)
        if only_if_changed and self.modified:
            request.add_header("If-Modified-Since", self.modified)
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                body = reply.read(MAX_BYTES + 1)
                if only_if_changed:
                    self.etag, self.modified = reply.headers.get("ETag"), reply.headers.get("Last-Modified")
        except urllib.error.HTTPError as error:
            if error.code == 304:
                return None
            raise
        if len(body) > MAX_BYTES:
            raise ValueError("the file is far bigger than expected")
        return body

    def forget(self):
        """Download the whole file next time, changed or not."""
        self.etag = self.modified = None
