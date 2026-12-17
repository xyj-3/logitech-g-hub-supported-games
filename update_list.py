"""For use with the update-g-hub-list workflow. Uses a file ghub_version.txt in the repository and runs on Windows
with LGHUB installed at the default location."""

import json
import re
import sys
import urllib.request
from datetime import datetime

# The games list is also embedded in README.md between these two markers
README_START_MARKER = "<!-- GAMES-LIST:START -->"
README_END_MARKER = "<!-- GAMES-LIST:END -->"


def embed_list_in_readme(readme, list_body):
    """Return the README text with everything between the markers replaced by list_body."""
    start = readme.find(README_START_MARKER)
    end = readme.find(README_END_MARKER, start + 1)
    if start == -1 or end == -1:
        raise Exception(f"{README_START_MARKER} and {README_END_MARKER} markers not found in README.md")
    start += len(README_START_MARKER)
    return readme[:start] + "\n\n" + list_body + "\n" + readme[end:]


# Matches "Released on June 15, 2026", "Released on Jun 15 2026" and "Released on 15 June 2026", with or without a
# trailing period. Tags between the words are tolerated, since the notes are HTML.
RELEASE_DATE_PATTERN = re.compile(
    r"Released(?:\s|&nbsp;|<[^>]*>)+on(?:\s|&nbsp;|<[^>]*>)+"
    r"(?:(?P<mdy>[A-Za-z]+\.?\s+\d{1,2},?\s+\d{4})|(?P<dmy>\d{1,2}\s+[A-Za-z]+\.?,?\s+\d{4}))"
)
DATE_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y", "%d %B, %Y", "%d %b, %Y")


def parse_date(text):
    text = re.sub(r"\s+", " ", text.replace(".", "")).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    raise ValueError(f"unrecognised date format: {text!r}")


def find_release_date(notes_html):
    """Return the release date (YYYY/MM/DD) of the newest "Released on" entry in the release notes.

    The notes can mention more than one release, so taking the first match can give an old date. Every match is
    logged to stderr, plus the text around each "Released", so a format change is visible in the workflow log."""
    dates = []
    for match in RELEASE_DATE_PATTERN.finditer(notes_html):
        raw = match.group("mdy") or match.group("dmy")
        dates.append(parse_date(raw))
        print(f"release notes date candidate: {raw!r}", file=sys.stderr)
    if not dates:
        for m in re.finditer(r"Released", notes_html):
            print(f"release notes context: {notes_html[max(0, m.start() - 80):m.end() + 120]!r}", file=sys.stderr)
        raise Exception("release date not found in release notes")
    return max(dates).strftime("%Y/%m/%d")


# G HUB's official release notes page. It is a server-rendered Next.js page with the list of releases (version and
# release date) embedded as JSON, so no browser is needed.
RELEASE_NOTES_URL = "https://marketplace.logi.com/releasenotes/ghub/en"


def fetch_official_release_date(version):
    """Return the release date (YYYY/MM/DD) of this full G HUB version (e.g. 2026.8.1050085) from the official release
    notes page. An entry's version can name several builds ("2026.8.1050084 & 2026.8.1050085"), so match on the build.
    Returns None if the page can't be read or has no entry for this version."""
    try:
        request = urllib.request.Request(RELEASE_NOTES_URL, headers={"User-Agent": "g-hub-games-list-updater"})
        with urllib.request.urlopen(request, timeout=30) as response:
            page = response.read().decode("utf-8")
        match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
        releases = json.loads(match.group(1))["props"]["pageProps"]["releaseNotes"]
        for release in releases:
            if version in re.split(r"[\s&,]+", release["version"]):
                return parse_date(release["releaseDate"]).strftime("%Y/%m/%d")
        print(f"{RELEASE_NOTES_URL} has no entry for {version}", file=sys.stderr)
    except Exception as e:  # any failure here falls back to the notes installed with G HUB
        print(f"Could not get the release date from {RELEASE_NOTES_URL}: {e!r}", file=sys.stderr)
    return None


def main():
    # get the G HUB version number of the repository
    repo_version_file = "ghub_version.txt"
    try:
        with open(repo_version_file, encoding="utf-8") as f:
            version_repo = f.read().strip()
    except FileNotFoundError:
        raise Exception("ghub_version.txt not found")

    # get the latest G HUB version number
    version_file = "C:/ProgramData/LGHUB/current.json"
    try:
        with open(version_file, encoding="utf-8") as f:
            version_data = json.load(f)
        version = version_data["version"]
        version_shortened = re.sub(r"^(\d{4}\.\d+)\.\d+$", r"\1", version)
        build_id = version_data["buildId"]
    except FileNotFoundError:
        raise Exception("current.json not found")

    if version != version_repo:  # update g-hub-games-list.md
        # Get the release date. The official release notes page is the source of truth: the notes installed with
        # G HUB can still carry an older release's date (2026.6 to 2026.8 all said June 15, 2026).
        release_date = fetch_official_release_date(version)
        if release_date is None:
            release_date_file_path = f"C:/ProgramData/LGHUB/depots/{build_id}/release_notes/notes/index.html"
            try:
                # Explicit encoding: the Windows default (cp1252) can't decode the UTF-8 characters in the release notes
                with open(release_date_file_path, encoding="utf-8") as f:
                    release_date = find_release_date(f.read())
            except FileNotFoundError:
                raise Exception("release_notes.html not found")

        # Create the new version of the list
        data_file_path = "C:/Program Files/LGHUB/data/applications.json"
        try:
            with open(data_file_path, encoding="utf-8") as f1:
                data = json.load(f1)
        except FileNotFoundError:
            raise Exception("applications.json not found")

        game_count = 0
        games_string = ""
        for application in data["applications"]:
            games_string += "> " + (application["name"]) + "  \n"
            game_count += 1

        # Everything below the title: shared by g-hub-games-list.md and the README
        list_body = (
            f"This is a list of games supported by Logitech G HUB software. It is accurate as of G HUB version {version_shortened}, released on {release_date}.\n\n"
            f"There are {game_count} games on this list.\n\n"
            f"{games_string}"
        )

        # Build the new README before writing anything, so a missing marker can't leave the files out of sync
        try:
            with open("README.md", encoding="utf-8") as f3:
                readme = f3.read()
        except FileNotFoundError:
            raise Exception("README.md not found")
        new_readme = embed_list_in_readme(readme, list_body)

        with open("g-hub-games-list.md", "w+", encoding="utf-8") as f2:
            f2.write("# Logitech G HUB supported games list\n\n")
            f2.write(list_body)

        with open("README.md", "w", encoding="utf-8") as f3:
            f3.write(new_readme)

        # Update version.txt
        with open(repo_version_file, "w", encoding="utf-8") as f:
            f.write(version)

        # print out version for the commit message
        print(version_shortened)
    else:
        # Nothing printed on stdout, so the workflow sees no update and skips the PR steps
        print(f"G HUB {version} is already in the repository, nothing to update", file=sys.stderr)


if __name__ == "__main__":
    main()
