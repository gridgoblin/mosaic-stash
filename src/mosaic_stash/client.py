"""GraphQL over HTTP to the Stash instance, with its ApiKey header and readable errors."""

import json
import urllib.error
import urllib.request


class StashError(Exception):
    """Something to show the user as it is."""


class StashClient:
    def __init__(self, url, api_key="", timeout=20):
        self.url = url.rstrip("/")
        if not self.url.endswith("/graphql"):
            self.url += "/graphql"
        self.api_key = api_key
        self.timeout = timeout

    def base(self):
        """Stash's address, without /graphql: for links to its pages."""
        return self.url[: -len("/graphql")]

    def fetch(self, url, limit=8_000_000):
        """The bytes at one of Stash's URLs (such as a scene's screenshot), with the API
        key. Raises StashError."""
        request = urllib.request.Request(url)
        if self.api_key:
            request.add_header("ApiKey", self.api_key)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read(limit)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise StashError(f"Can't get {url}: {error}.") from None

    def query(self, document, variables=None):
        """The query's data. Raises StashError."""
        body = json.dumps({"query": document, "variables": variables or {}}).encode()
        request = urllib.request.Request(self.url, data=body, method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("Accept", "application/json")
        if self.api_key:
            request.add_header("ApiKey", self.api_key)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise StashError(
                    "Stash refused the connection: it needs an API key (STASH_API_KEY), or "
                    "the one given is wrong. Stash shows it in Settings > Security."
                ) from None
            raise StashError(f"Stash answered with an error ({error.code} {error.reason}).") from None
        except urllib.error.URLError as error:
            raise StashError(f"Can't reach Stash at {self.url}: {error.reason}.") from None
        except (TimeoutError, OSError) as error:
            raise StashError(f"Can't reach Stash at {self.url}: {error}.") from None
        except ValueError:
            raise StashError(f"{self.url} didn't answer like Stash (not JSON): is STASH_URL right?") from None
        if answer.get("errors"):
            messages = "; ".join(e.get("message", "?") for e in answer["errors"])
            raise StashError(f"Stash: {messages}")
        return answer.get("data") or {}
