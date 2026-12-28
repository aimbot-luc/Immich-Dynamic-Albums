# Immich Dynamic Albums

Create [Immich](https://immich.app) albums that update themselves. For each album you write a filter rule in a TOML file, and the script keeps the album in sync with the photos that match. For example an album with photos of "Me or my partner during summer vacation 2024 in Spain":

```toml
["Me or Partner vacation Spain 2024"]
filter = '(person:"Me" OR person:"Partner") AND country:"Spain" AND dateBetween:"2024-06-01..2024-08-31"'
```

This project is based on [kvalev/immich-dynamic-albums](https://github.com/kvalev/immich-dynamic-albums). Thanks to kvalev for the original work.

There are two distinct ways to use it:

- **Manually**: run `dynamic-albums.py` yourself with Python (see [Usage Python](#usage-python)).
- **In Docker**: add the service to your Immich compose file so it runs on a schedule (see [Installation Docker](#installation-docker)).

## Features
- Filter by people (name or UUID), tags, country, state, city, favorites and date ranges
- Combine rules with `AND`, `OR`, `NOT` and `( )`
- `STRICT` to allow only the people you name, no other people allowed
- Readable TOML config, one album per table `[ ]`
- Creates missing albums and updates the ones already made
- Runs on a schedule, no cron needed
- Tested on Immich version V3.4.x and V4.0.x

## Requirements
- Python 3.11 or newer for CLI use. The Docker image bundles Python 3.12
- PIP: installs the script's Python dependencies (automatic when using the Docker image)
- An Immich instance
- An Immich API key with the permissions listed in [Create an Immich API key](#create-an-immich-api-key)

## Create an Immich API key
1. In Immich, open **Account Settings** > **API Keys**.
2. Click **New API Key** and give it a name, for example `dynamic-albums`.
3. To limit access, select only the permissions in the table below.
4. Create the key and copy it. You pass it to the script with `--immich-api-key` or the `IMMICH_API_KEY` environment variable.

| Permission          | Why the script needs it                                     |
| ------------------- | ----------------------------------------------------------- |
| `asset.read`        | Search photos by person, tag, location, favorite and date   |
| `assetFile.read`    | Read asset file metadata returned with search results       |
| `face.read`         | Resolve people in photos (face data behind person searches) |
| `person.read`       | Look up people by name                                      |
| `tag.read`          | Look up tags by full path                                   |
| `album.read`        | List albums to find existing dynamic albums                 |
| `album.create`      | Create albums that don't exist yet                          |
| `album.update`      | Update albums                                               |
| `albumAsset.create` | Add photos to an album                                      |
| `albumAsset.delete` | Remove photos that no longer match                          |

## Usage Python
Run these commands in your terminal to clone the project and install its dependencies:

```bash
git clone https://github.com/aimbot-luc/immich-dynamic-albums.git
cd immich-dynamic-albums
python -m venv .venv
source .venv/bin/activate
# Use "source .venv/bin/activate.fish" if you are using the fish shell
pip install -r requirements.txt
```

Once the requirements are installed, create or edit the provided `dynamic-albums.toml` file to your needs. See the [examples](#Examples) for a quick start. Run the following command to create and update the Immich albums once:

```bash
python ./dynamic-albums.py --immich-url http://<IP/URL>:2283 --immich-api-key <API_KEY> --config-file ./dynamic-albums.toml
```

| Argument           | Description                                                                    |
| ------------------ | ------------------------------------------------------------------------------ |
| `--immich-url`     | URL of your Immich server                                                      |
| `--immich-api-key` | Your Immich API key, see [Create an Immich API key](#create-an-immich-api-key) |
| `--config-file`    | Path to your TOML config file                                                  |

Each argument can also be set through an environment variable: `IMMICH_URL`, `IMMICH_API_KEY`, `CONFIG_FILE`, plus `SCHEDULE_INTERVAL` (minutes) and `START_DELAY` (seconds) for scheduled runs. See [Installation Docker](#installation-docker).

## Installation Docker
Add the service below to your Immich compose file:

```yaml
services:
    immich-dynamic-albums:
        image: ghcr.io/aimbot-luc/immich-dynamic-albums:latest
        restart: unless-stopped
        volumes:
            - ./dynamic-albums.toml:/config/dynamic-albums.toml:ro
        environment:
            # Replace "immich-server" with yours
            IMMICH_URL: http://immich-server:2283
            # Required: set in your .env or paste it directly
            IMMICH_API_KEY: ${IMMICH_API_KEY:?IMMICH_API_KEY is required}
            # Path inside the container. Don’t change this unless you also change the volume mount above
            CONFIG_FILE: /config/dynamic-albums.toml
            # Sync every X minutes (0 = run once and exit); set via env
            SCHEDULE_INTERVAL: ${SCHEDULE_INTERVAL:-60}
            # Delay the first run, in seconds (e.g. to wait for Immich to boot)
            START_DELAY: ${START_DELAY:-30}
```
And the API key to `.env`:

```ini
# API key of immich-dynamic-albums
IMMICH_API_KEY=<YOUR_API_KEY_HERE>

..

Other Immich variables
```

| Variable            | Meaning                                                             | Default                                     |
| ------------------- | ------------------------------------------------------------------- | ------------------------------------------- |
| `IMMICH_URL`        | URL of your Immich server (can also be the internal Docker address) | `http://immich-server:2283`                 |
| `IMMICH_API_KEY`    | Your Immich API key                                                 | none, the stack refuses to start without it |
| `CONFIG_FILE`       | Path to the `config.toml` inside the container                      | `/config/dynamic-albums.toml`               |
| `SCHEDULE_INTERVAL` | Sync every X minutes; `0` = run once and exit                       | `60` (hourly)                               |
| `START_DELAY`       | Seconds to wait before the first run (useful while Immich boots)    | `30`                                        |

## TOML configuration
Each album is a TOML table. The table name is the album name, and `filter` holds the rule. The basic syntax is:

```toml
["<ALBUM NAME 1>"]
filter = '<KEYWORDS AND MODIFIERS>'

# Comments are allowed
["<ALBUM NAME 2>"]
filter = '<KEYWORDS AND MODIFIERS>'
```

- Always quote album names, for example `["Me & Partner"]`.
- Wrap the filter in single quotes so the double quotes inside it are kept.
- Use a unique album name: if the name matches an existing album, the script will modify that album to fit your filter. See [Unique album names](#unique-album-names).

### Filter keywords

| Keyword                                | Matches photos that...                           | Example                                |
| -------------------------------------- | ------------------------------------------------ | -------------------------------------- |
| `person:"..."`                         | contain this person (name or UUID)               | `person:"Me"`                          |
| `tag:"..."`                            | have this tag. Sub-tags need the full `tag/path` | `tag:"scouting/summercamp/2020"`       |
| `country:"..."`                        | were taken in this country                       | `country:"Italy"`                      |
| `state:"..."`                          | were taken in this state or region               | `state:"Lazio"`                        |
| `city:"..."`                           | were taken in this city                          | `city:"Rome"`                          |
| `dateBefore:"YYYY-MM-DD"`              | were taken on or before this day                 | `dateBefore:"2019-12-31"`              |
| `dateAfter:"YYYY-MM-DD"`               | were taken on or after this day                  | `dateAfter:"2023-01-01"`               |
| `dateBetween:"YYYY-MM-DD..YYYY-MM-DD"` | were taken in this range, both days included     | `dateBetween:"2024-06-01..2024-08-31"` |
| `FAVORITE`                             | are marked as favorite in Immich                 | `FAVORITE`                             |

### Operators

| Operator | Meaning                                                                        |
| -------- | ------------------------------------------------------------------------------ |
| `AND`    | both sides must match                                                          |
| `OR`     | either side must match                                                         |
| `NOT`    | excludes the other keyword                                                     |
| `( )`    | groups terms and overrides the default order                                   |
| `STRICT` | at the end of a group, only the people named in that group may be in the photo |
Precedence, from strongest to weakest: `NOT`, then `AND`, then `OR`. Use `( )` to override other operators, for example `person:"A" OR (person:"B" AND person:"C")`.

Operators must be uppercase. Field names are case-sensitive: `person`, `tag`, `country`, `state`, `city`, `dateBefore`, `dateAfter` and `dateBetween`.

### STRICT
`STRICT` only limits people. Tags, places, dates and favorites are not restricted. Where you write `STRICT` sets its scope:

- **Whole filter:** `person:"Baby" AND (person:"Me" OR person:"Partner") STRICT` matches Baby with Me, Baby with Partner, or all three together. Without `STRICT` the photos in the album would for example include Me, Baby and Grandpa.
- **One group:** `(person:"Baby" AND person:"Me" STRICT) OR (person:"Baby" AND person:"Partner" STRICT)` matches Baby with Me or Baby with Partner, and nobody else.

A `STRICT` group with no `person:` in it only matches photos with no people at all. Note that this only applies to people identified by Immich, as shown under Immich > People. The script prints a warning for this. 

### Examples

```toml
# Photos of me and my partner. Others may be in the photo.
["⚡ Me & Partner"]
filter = 'person:"Me" AND person:"Partner"'

# Only me and my partner. No other people in the photo.
["⚡ Me & Partner only"]
filter = 'person:"Me" AND person:"Partner" STRICT'

# Me, without my partner. Others may be in the photo.
["⚡ Me without Partner"]
filter = 'person:"Me" AND NOT person:"Partner"'

# Baby with me, or baby with my partner, and nobody else.
["⚡ Baby + Me or Baby + Partner, nobody else"]
filter = '(person:"Baby" AND person:"Me" STRICT) OR (person:"Baby" AND person:"Partner" STRICT)'

# Vacation photos with only me in them.
["⚡ Vacation, only me"]
filter = 'person:"Me" AND tag:"vacation" STRICT'

# Scouting and/or outdoor photos, without car.
["⚡ Scouting and outdoor photos, no car"]
filter = '(tag:"scouting" OR tag:"outdoor") AND NOT tag:"car"'

# Favorites taken in Italy.
["⚡ Italy favorites"]
filter = 'country:"Italy" AND FAVORITE'

# Me in Berlin, without my partner.
["⚡ Berlin without Partner"]
filter = 'person:"Me" AND city:"Berlin" AND NOT person:"Partner"'

# All photos tagged with nested tag: "scouting/summercamp/2018"
["⚡ Scouting summercamp 2018"]
filter = 'tag:"scouting/summercamp/2018"'

# Everything from summer 2024.
["⚡ Summer 2024"]
filter = 'dateBetween:"2024-06-01..2024-08-31"'

# A person referenced by UUID (for hidden people).
["⚡ Me & Friend only"]
filter = 'person:"Me" AND person:"3d2b8c7e-1a5d-4e8b-9c2f-5d6e7b8b9c0d" STRICT'
```

### Behaviour
- On every run, the script re-checks all albums. It adds matching photos and removes non-matching photos from each album.
- Photos are never deleted from Immich. Only album changes.
- Manually added photos that don’t match the filter will be removed on the next run.
- Removing an album from the config does not delete it in Immich. Delete it in Immich yourself.
- Names are case-sensitive: people, tags, countries, states and cities must match Immich exactly, including capitals.
- Hidden people are not listed by name, so reference them by UUID. The UUID is in the person's `/people/<UUID>` URL in Immich.
- Tags use their full path, for example `Vacation/Places/Paris`, not just `Paris`.
- When the parent tag is used to create an album, all sub-tags are included because of how Immich’s tag search works.
- Dates use the calendar day Immich shows for each photo. Both ends of a range are included.
- Favorites belong to the account that owns the API key.
- Filters that use only `NOT` or only dates scan the entire library, which can be slow for extremely large libraries.

### Troubleshooting

| Message                                             | Meaning and fix                                                                                                          |
| --------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `The following person does not exist in Immich`     | Check spelling and capitals, or use the UUID.                                                                            |
| `The following tag does not exist in Immich`        | Use the tag's full path, for example `Places/Paris`.                                                                     |
| `Warning: country/state/city ... matches no photos` | The name is not in Immich. Check the spelling and capitals. See [Suggestions and FAQ](#suggestions-and-faq)              |
| `Warning: ... STRICT group with no person:`         | Intended for filters like `tag:"vacation" STRICT`. Otherwise, add a `person:` to the group.                              |
| `Invalid filter syntax`                             | Check the quotes and make sure the operators are uppercase.                                                              |
| `Missing ')'`                                       | Check that every `(` has a matching `)`.                                                                                 |
| `Invalid date ... use YYYY-MM-DD`                   | Dates must be zero-padded, for example `2024-06-01`.                                                                     |
| `403 Forbidden`                                     | The API key is missing a permission. Compare it with the table in [Create an Immich API key](#create-an-immich-api-key). |

## Suggestions and FAQ
### Unique album names
**Warning:** do not reuse the name of an existing album for a dynamic album. The script syncs albums to match the filter exactly, so any photo in the existing album that doesn't match the filter will be removed from it. Using [icons](#icons) helps with creating unique names.

### Icons
Add an icon to the beginning of each dynamic album’s name, for example ⚡, 🔗, or ⚙️. This makes it easy to see in the Immich UI which albums are dynamic.

### Album descriptions
Also save the album description as a comment in the `.toml` file. When you remove and regenerate dynamic albums, it is easy to forget the original description. This comment provides a backup.

```toml
# Vacation Austria with Me & Partner | Hilton Garden, Innsbruck, Austria | August 2025
["⚡ Vacation Austria 2025"]
filter = 'tag:"vacation/2025/austria" AND (person:"Me" OR person:"Partner")'
```

### TOML config help
Overwhelmed by the config or need to create many albums? Copy the whole `README.md` file into a chatbot/LLM and ask it to generate a config based on your needs.

### Exclude sub-tags from an album
If you have photos tagged with `vacation`, you can’t easily create an album with only `vacation` photos because Immich’s tag search also includes all sub-tags. As a workaround, exclude the sub-tags explicitly with `AND NOT`. For example:
`filter = 'tag:"vacation" AND NOT tag:"vacation/places" AND NOT tag:"vacation/summer" AND NOT tag:"vacation/winter" AND NOT ...'`

### How can I find the country, state, and city values?
Upload a disposable image to Immich and add the location via the map, then click confirm. The image now shows the country, state, and city which now can be copied into your filter. The temporary image can be removed again.

### Can I trust this code?
Review the code yourself or ask an LLM to review it if you have concerns. Configure the API key with only the required permissions, as shown [here](#create-an-immich-api-key). With the correct permissions, the script can't delete or modify photos, it can only add or remove them within albums it manages.

### Use at your own risk
I take no responsibility for photos removed from your existing albums. For example, if a dynamic album is given the same name as an existing one and the script is then run. 

## Credits
- [kvalev/immich-dynamic-albums](https://github.com/kvalev/immich-dynamic-albums): the original project this one is based on
- [Immich](https://immich.app): the self-hosted photo server this works with
