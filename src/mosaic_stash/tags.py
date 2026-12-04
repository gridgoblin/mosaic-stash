"""Tag name to Stash tag id, ignoring case; creates the tags Stash lacks."""

from . import queries


class TagMap:
    def __init__(self, client):
        self.client = client
        found = client.query(queries.TAGS)["findTags"]["tags"]
        self.ids = {tag["name"].casefold(): tag["id"] for tag in found}

    def missing(self, names):
        """The names Stash has no tag for, each once, in order."""
        seen, missing = set(), []
        for name in names:
            key = name.casefold()
            if key not in self.ids and key not in seen:
                seen.add(key)
                missing.append(name)
        return missing

    def id(self, name):
        """The tag's id, creating the tag first if Stash has none of that name."""
        key = name.casefold()
        if key not in self.ids:
            made = self.client.query(queries.CREATE_TAG, {"name": name})["tagCreate"]
            self.ids[key] = made["id"]
        return self.ids[key]
