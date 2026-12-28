from argparse import ArgumentParser, ArgumentTypeError
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Union

import json
import os
import re
import time
import tomllib
import uuid

import requests
import schedule

from semver.version import Version



class Immich:
    def __init__(self, immich_url: str, api_key: str) -> None:
        self.immich_url = immich_url.rstrip("/")
        self.api_key = api_key

    def whoami(self):
        return self._get("/api/users/me")

    def version(self):
        return self._get("/api/server/version")

    def get_people(self):
        return self._get("/api/people?size=1000&withHidden=false")

    def get_tags(self):
        return self._get("/api/tags")

    def get_albums(self):
        return self._get("/api/albums")

    def get_album_assets_ids(self, album_id: str) -> List[str]:
        return [asset["id"] for asset in self.search_assets(album_ids=[album_id])]

    def create_album(self, name: str, description: str = None):
        album_params = {
            "albumName": name,
        }

        if description:
            album_params["description"] = description

        return self._post("/api/albums", album_params)

    def delete_assets_from_album(self, album_id: str, assets_ids: List[str]):
        delete_params = {"ids": assets_ids}

        return self._delete(f"/api/albums/{album_id}/assets", delete_params)

    def add_assets_to_album(self, album_id: str, assets_ids: List[str]):
        add_params = {"ids": assets_ids}

        return self._put(f"/api/albums/{album_id}/assets", add_params)

    def search_assets(self, **search_params) -> Iterable:
        page = None
        while True:
            search_result = self.search(page=page, **search_params)
            assets_result = search_result["assets"]

            for item in assets_result["items"]:
                yield item

            next_page = assets_result["nextPage"]
            if not next_page:
                break

            page = int(next_page)

    def search(
        self,
        country: str = None,
        state: str = None,
        city: str = None,
        path: str = None,
        before: datetime = None,
        after: datetime = None,
        favorite: bool = None,
        person_ids: List[str] = None,
        tag_ids: List[str] = None,
        album_ids: List[str] = None,
        page: int = None
    ):
        search_params = {
            "isVisible": True,
            "withExif": True,
            "withPeople": True,
        }

        if country:
            search_params["country"] = country
        if state:
            search_params["state"] = state
        if city:
            search_params["city"] = city
        if path:
            search_params["originalPath"] = path
        if before:
            search_params["takenBefore"] = before.replace(tzinfo=timezone.utc).isoformat()
        if after:
            search_params["takenAfter"] = after.replace(tzinfo=timezone.utc).isoformat()
        if favorite is not None:
            search_params["isFavorite"] = favorite
        if person_ids:
            search_params["personIds"] = person_ids
        if tag_ids:
            search_params["tagIds"] = tag_ids
        if album_ids:
            search_params["albumIds"] = album_ids
        if page:
            search_params["page"] = page

        return self._post("/api/search/metadata", search_params)

    def _get(self, path, payload = {}):
        return self._api("GET", path, payload)

    def _put(self, path, payload):
        return self._api("PUT", path, json.dumps(payload))

    def _post(self, path, payload):
        return self._api("POST", path, json.dumps(payload))

    def _delete(self, path, payload):
        return self._api("DELETE", path, json.dumps(payload))

    def _api(self, verb: str, path: str, payload: Any):
        url = f"{self.immich_url}/{path.lstrip('/')}"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-api-key": self.api_key,
        }

        response = requests.request(verb, url, headers=headers, data=payload, timeout=60)
        if response.status_code >= 400:
            print(url)
            print(response.text)

        response.raise_for_status()

        return response.json()


def create_album_if_not_exists(immich: Immich, album_name: str) -> str:
    albums = immich.get_albums()
    album_names = {album["albumName"]: album for album in albums}

    if album_name in album_names.keys():
        return album_names[album_name]

    album = immich.create_album(album_name)

    return album


def read_toml(config_path: Union[Path, str]) -> Dict[str, Any]:
    # tomllib needs the file opened in binary mode
    with open(config_path, "rb") as f:
        return tomllib.load(f)


LOCATION_KINDS = ("country", "state", "city")
DATE_KINDS = ("datebefore", "dateafter", "datebetween")

FILTER_TOKEN_RE = re.compile(
    r'\s*(?:(?P<ref>person|tag|country|state|city|dateBefore|dateAfter|dateBetween):"(?P<value>[^"]+)"|(?P<keyword>AND|OR|NOT|STRICT|FAVORITE)\b|(?P<paren>[()]))'
)


def tokenize_filter(text: str) -> List[tuple]:
    text = text.strip()
    tokens = []
    pos = 0

    while pos < len(text):
        match = FILTER_TOKEN_RE.match(text, pos)
        if not match:
            raise ValueError(f"Invalid filter syntax near {text[pos:]!r} in {text!r}")

        if match.group("ref") is not None:
            tokens.append((match.group("ref").upper(), match.group("value")))
        elif match.group("keyword"):
            tokens.append((match.group("keyword"), None))
        else:
            tokens.append((match.group("paren"), None))

        pos = match.end()

    return tokens


def parse_filter(text: str):
    # ast nodes: ('person', name), ('not', node), ('and', a, b), ('or', a, b), ('strict', node)
    tokens = tokenize_filter(text)
    pos = 0

    def peek():
        return tokens[pos][0] if pos < len(tokens) else None

    def take():
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError(f"Unexpected end of filter {text!r}")
        pos += 1
        return tokens[pos - 1]

    # precedence: NOT binds tighter than AND, AND tighter than OR; () overrides
    def parse_or():
        node = parse_and()
        while peek() == "OR":
            take()
            node = ("or", node, parse_and())
        return node

    def parse_and():
        node = parse_not()
        while peek() == "AND":
            take()
            node = ("and", node, parse_not())
        return node

    def parse_not():
        if peek() == "NOT":
            take()
            return ("not", parse_not())
        return parse_primary()

    def parse_group():
        # a whole filter or the inside of ( ); STRICT at the end applies to this group only
        node = parse_or()
        if peek() == "STRICT":
            take()
            node = ("strict", node)
        return node

    def parse_primary():
        kind, value = take()
        if kind in ("PERSON", "TAG", "COUNTRY", "STATE", "CITY", "DATEBEFORE", "DATEAFTER", "DATEBETWEEN"):
            return (kind.lower(), value)
        if kind == "FAVORITE":
            return ("favorite",)
        if kind == "(":
            node = parse_group()
            if peek() != ")":
                raise ValueError(f"Missing ')' in filter {text!r}")
            take()
            return node
        raise ValueError(f"Unexpected {kind!r} in filter {text!r}")

    ast = parse_group()
    if pos != len(tokens):
        raise ValueError(f"Unexpected {tokens[pos][0]!r} in filter {text!r}")

    return ast


def is_valid_uuid(value: str) -> bool:
    try:
        return bool(uuid.UUID(value))
    except ValueError:
        return False


def parse_day(text: str) -> str:
    # YYYY-MM-DD only. Zero-padded ISO dates compare correctly as plain strings
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError
        datetime.strptime(text, "%Y-%m-%d")  # rejects impossible dates such as 2024-02-30
    except ValueError:
        raise ValueError(f"Invalid date {text!r}, use YYYY-MM-DD") from None
    return text


def resolve_date_value(kind: str, value: str):
    if kind == "datebetween":
        parts = value.split("..")
        if len(parts) != 2:
            raise ValueError(f'dateBetween needs "START..END", got {value!r}')
        start, end = parse_day(parts[0]), parse_day(parts[1])
        if start > end:
            raise ValueError(f"dateBetween start is after its end: {value!r}")
        return (start, end)
    return parse_day(value)


def date_in_range(kind: str, bound, day: str) -> bool:
    # inclusive on both ends, like Immich's takenAfter/takenBefore
    if kind == "dateafter":
        return day >= bound
    if kind == "datebefore":
        return day <= bound
    start, end = bound
    return start <= day <= end


def resolve_filter_refs(node, people_name_to_id: Dict[str, str], tag_value_to_id: Dict[str, str]):
    kind = node[0]
    if kind in LOCATION_KINDS:
        # locations are sent to Immich by name, so they are used as written
        return node
    if kind in DATE_KINDS:
        # dates are checked locally, so they are only validated and normalized here
        return (kind, resolve_date_value(kind, node[1]))
    if kind in ("person", "tag"):
        value = node[1]
        mapping = people_name_to_id if kind == "person" else tag_value_to_id

        # a UUID is used directly, normalized to Immich's lowercase, hyphenated form
        if is_valid_uuid(value):
            return (kind, str(uuid.UUID(value)))

        # anything else is looked up by name (person) or by full value (tag)
        if value not in mapping:
            raise ValueError(f"The following {kind} does not exist in Immich: {value!r}")
        return (kind, mapping[value])

    return (kind, *(resolve_filter_refs(child, people_name_to_id, tag_value_to_id) for child in node[1:]))


def filter_refs(node, kind: str) -> set:
    # collects the IDs of all 'person' or 'tag' leaves in the filter
    if node[0] == kind:
        return {node[1]}
    if node[0] in ("person", "tag", *LOCATION_KINDS, *DATE_KINDS):
        return set()
    return set().union(*(filter_refs(child, kind) for child in node[1:]))


def filter_locations(node) -> set:
    # collects the (kind, name) pairs of all country, state and city leaves
    if node[0] in LOCATION_KINDS:
        return {(node[0], node[1])}
    if node[0] in ("person", "tag", "favorite", *DATE_KINDS):
        return set()
    return set().union(*(filter_locations(child) for child in node[1:]))


def to_dnf(node, negated: bool = False):
    # rewrites the filter as a list of AND-groups (OR of ANDs), each group being a list of
    # (kind, value_or_id, must_be_present) tuples. Used to build the Immich searches.
    kind = node[0]
    if kind in DATE_KINDS:
        # dates are never sent to Immich. Treating them as "no constraint" only widens the
        # search, and evaluate_filter makes the real decision
        return [[]]
    if kind in ("person", "tag", *LOCATION_KINDS):
        return [[(kind, node[1], not negated)]]
    if kind == "favorite":
        return [[(kind, None, not negated)]]
    if kind == "not":
        return to_dnf(node[1], not negated)
    if kind == "strict":
        if negated:
            # NOT (only these people) can match any asset, so no narrowing is possible
            return [[]]
        # STRICT only removes assets, so the inner candidates are enough
        return to_dnf(node[1], False)

    left = to_dnf(node[1], negated)
    right = to_dnf(node[2], negated)

    # De Morgan: NOT (a AND b) = (NOT a) OR (NOT b), and NOT (a OR b) = (NOT a) AND (NOT b)
    if (kind == "and") != negated:
        return [left_group + right_group for left_group in left for right_group in right]
    return left + right


def evaluate_filter(node, asset_person_ids: set, asset_tag_ids: set, asset_locations: set,
                    is_favorite: bool, asset_day: str) -> bool:
    def evaluate(child):
        return evaluate_filter(child, asset_person_ids, asset_tag_ids, asset_locations, is_favorite, asset_day)

    kind = node[0]
    if kind == "person":
        return node[1] in asset_person_ids
    if kind == "tag":
        return node[1] in asset_tag_ids
    if kind in LOCATION_KINDS:
        return (kind, node[1]) in asset_locations
    if kind in DATE_KINDS:
        # a photo without a date can't be inside a date range
        return bool(asset_day) and date_in_range(kind, node[1], asset_day)
    if kind == "favorite":
        return is_favorite
    if kind == "strict":
        # the asset may only contain people named inside this group (tags, locations and dates are not limited)
        return evaluate(node[1]) and asset_person_ids <= filter_refs(node[1], "person")
    if kind == "not":
        return not evaluate(node[1])
    if kind == "and":
        return evaluate(node[1]) and evaluate(node[2])
    return evaluate(node[1]) or evaluate(node[2])


def asset_matches(asset, ast, tag_members: Dict[str, set], location_members: Dict[tuple, set], favorite_ids: set) -> bool:
    asset_person_ids = {person["id"] for person in asset["people"]}
    asset_tag_ids = {tag_id for tag_id, members in tag_members.items() if asset["id"] in members}
    asset_locations = {location for location, members in location_members.items() if asset["id"] in members}
    # the calendar day Immich shows for the photo, as YYYY-MM-DD
    asset_day = (asset.get("localDateTime") or "")[:10]
    return evaluate_filter(ast, asset_person_ids, asset_tag_ids, asset_locations,
                           asset["id"] in favorite_ids, asset_day)


def positive_person_refs(node, negated: bool = False) -> set:
    # IDs of people named outside any NOT
    kind = node[0]
    if kind == "person":
        return set() if negated else {node[1]}
    if kind in ("tag", "favorite", *LOCATION_KINDS, *DATE_KINDS):
        return set()
    if kind == "not":
        return positive_person_refs(node[1], not negated)
    return set().union(*(positive_person_refs(child, negated) for child in node[1:]))


def strict_groups_without_people(node) -> int:
    # counts STRICT groups with no person: outside NOT
    if node[0] == "strict":
        own = 0 if positive_person_refs(node[1]) else 1
        return own + strict_groups_without_people(node[1])
    if node[0] in ("person", "tag", *LOCATION_KINDS, *DATE_KINDS):
        return 0
    return sum(strict_groups_without_people(child) for child in node[1:])


def uses_favorite(node) -> bool:
    if node[0] == "favorite":
        return True
    if node[0] in ("person", "tag", *LOCATION_KINDS, *DATE_KINDS):
        return False
    return any(uses_favorite(child) for child in node[1:])


def valid_input_file_arg(arg: Union[Path, str]) -> Path:
    path = Path(arg).resolve()

    if not path.exists():
        raise ArgumentTypeError(f"Path does not exist: {arg}")
    if not path.is_file():
        raise ArgumentTypeError(f"Path is not a file: {arg}")

    return path


def sync_albums(args):
    # read the TOML config: one table per album, each with a 'filter' string
    configs = read_toml(args.config_file)

    # create the api
    immich = Immich(args.immich_url, args.immich_api_key)

    # print version (only the fields semver understands; newer servers add 'featureLevel')
    version_info = immich.version()
    immich_version = Version(
        major=version_info["major"],
        minor=version_info["minor"],
        patch=version_info["patch"],
    )
    print(f"Immich version: {immich_version}")

    min_supported_version = Version(1, 127, 0)
    assert immich_version >= min_supported_version, f"Minimum supported version is {min_supported_version}"

    # prefetch all people to allow matching by name
    people = immich.get_people()
    people_name_to_id = dict((p["name"], p["id"]) for p in people["people"])

    # prefetch all tags to allow matching by value (the full path, e.g. 'Places/Paris')
    tags = immich.get_tags()
    tag_value_to_id = dict((t["value"], t["id"]) for t in tags)

    for album_name, config in configs.items():

        if not isinstance(config, dict) or "filter" not in config:
            raise ValueError(f"Album {album_name!r} needs a 'filter' key")

        ast = parse_filter(config["filter"])
        ast = resolve_filter_refs(ast, people_name_to_id, tag_value_to_id)
        if strict_groups_without_people(ast):
            print(f"Warning: album {album_name!r} has a STRICT group with no person: outside NOT, so its photos can only contain people named inside NOT (often none)")


        # the assets that have each referenced tag. One search per tag avoids relying on
        # the 'tags' field in search results
        tag_members = {
            tag_id: {asset["id"] for asset in immich.search_assets(tag_ids=[tag_id])}
            for tag_id in filter_refs(ast, "tag")
        }
        # the IDs of favorite assets, fetched only when the filter uses FAVORITE
        favorite_ids = (
            {asset["id"] for asset in immich.search_assets(favorite=True)}
            if uses_favorite(ast) else set()
        )
        # the assets in each referenced country, state or city. Like tags, one search per name
        location_members = {
            location: {asset["id"] for asset in immich.search_assets(**{location[0]: location[1]})}
            for location in filter_locations(ast)
        }
        for location, members in location_members.items():
            if not members:
                print(f"Warning: {location[0]} {location[1]!r} matches no photos in Immich, check the spelling")


        # narrow down the candidates with one Immich search per AND-group (see to_dnf),
        # then check every candidate against the full filter
        candidates = {}
        for group in to_dnf(ast):
            positive_person_ids = list(dict.fromkeys(
                ref_id for kind, ref_id, must_have in group if kind == "person" and must_have
            ))
            positive_tag_ids = list(dict.fromkeys(
                ref_id for kind, ref_id, must_have in group if kind == "tag" and must_have
            ))
            positive_favorite = any(kind == "favorite" and must_have for kind, _, must_have in group)
            # Immich takes one value per location field. asset_matches checks every location,
            # so keeping only the last positive value here can only widen the candidates
            positive_location = {kind: value for kind, value, must_have in group if kind in LOCATION_KINDS and must_have}

            for asset in immich.search_assets(
                person_ids=positive_person_ids,
                tag_ids=positive_tag_ids,
                favorite=True if positive_favorite else None,
                **positive_location,
            ):
                candidates[asset["id"]] = asset



        search_assets_ids = [
            asset_id for asset_id, asset in candidates.items()
            if asset_matches(asset, ast, tag_members, location_members, favorite_ids)
        ]

        # create the target album or find it amongst the other albums
        album_without_assets = create_album_if_not_exists(immich, album_name)

        album_id = album_without_assets["id"]
        album_assets_ids = immich.get_album_assets_ids(album_id)

        # calculate assets missing from the album and assets which should be removed from it
        album_added_assets_ids = list(set(search_assets_ids) - set(album_assets_ids))
        album_removed_assets_ids = list(set(album_assets_ids) - set(search_assets_ids))

        if album_removed_assets_ids:
            immich.delete_assets_from_album(album_id, album_removed_assets_ids)

        if album_added_assets_ids:
            immich.add_assets_to_album(album_id, album_added_assets_ids)
        print(
            f"{album_name} | "
            f"Added to album: {len(album_added_assets_ids)}, "
            f"Removed from album: {len(album_removed_assets_ids)}"
        )

        print("Success!")


def parse_args():
    parser = ArgumentParser(description="Update dynamic albums")
    parser.add_argument(
        "--immich-url",
        default=os.environ.get("IMMICH_URL", "http://localhost:2283"),
    )
    parser.add_argument(
        "--immich-api-key",
        default=os.environ.get("IMMICH_API_KEY"),
    )
    parser.add_argument(
        "--config-file",
        type=valid_input_file_arg,
        default=os.environ.get("CONFIG_FILE"),
    )
    parser.add_argument(
        "--schedule-interval",
        type=int,
        default=os.environ.get("SCHEDULE_INTERVAL", 0),
        help="Schedule interval in minutes",
    )
    parser.add_argument(
        "--start-delay",
        type=int,
        default=os.environ.get("START_DELAY", 0),
        help="Delay the initial albums update (in seconds)",
    )

    return parser.parse_args()


def main():
    args = parse_args()

    assert args.immich_api_key, "immich-api-key is required"
    assert args.config_file, "config-file is required"

    # delay the initial start (e.g. to give time for the immich container to start) ...
    time.sleep(int(args.start_delay))

    # ... then run the sync process ...
    sync_albums(args)

    # ... and then schedule a job to continuously run (optionally)
    interval_in_minutes = args.schedule_interval

    if interval_in_minutes > 0:
        print(f"Scheduling the job to run every {interval_in_minutes} minutes")
        schedule.every(interval_in_minutes).minutes.do(sync_albums, args=args)

        while True:
            schedule.run_pending()
            time.sleep(60)


if __name__ == "__main__":
    main()
