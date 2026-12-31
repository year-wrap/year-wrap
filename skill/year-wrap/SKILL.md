---
description: Make a year-in-review animation (one GIF in three screens: intro, a cumulative curve of the year, details) by running the offline year-wrap CLI on a file the user obtained themselves. Four kinds of card: a person's LinkedIn creator analytics export, a LinkedIn page's content export, a person's GitHub contributions, or one GitHub repository. Use when the user asks for a year card, a year in review, a wrap or a recap image from their LinkedIn analytics or their GitHub activity, or for a repository or a LinkedIn page.
name: year-wrap
---

# year-wrap

This skill runs the `year-wrap` command line tool. The tool does all the work on
the user's machine. It makes no network request, unless the user gives their
photo as a URL: then it downloads that one address before it opens the export.
The skill adds nothing to it.

## Privacy rules

The input file holds the user's private figures, whichever kind of card it is
for: a LinkedIn export, or a JSON file saved from GitHub. Keep it out of the
conversation. "The export" below means any of them.

- Do not read the export. Do not open it, list its sheets, or print any part of
  it, with any tool.
- Do not read the JSON summary (`<source>-<name>-<year>-<theme>.json`).
- Do not read the rendered images (`<source>-<name>-<year>-<theme>.gif`).
- Do not read the profile photo, if the user gives a path to one.
- Do not look up the user's photo, headline or anything else on LinkedIn or
  the web. The photo and the description come only from the user.

These rules are instructions, not an enforcement: nothing technical stops a
model from opening the files. If the user asks you to look at one of them, tell
them that doing so sends its contents to the AI provider, and let them decide.

Whatever the user types to you, such as a rate or a path, does pass through the
model. The path of the export holds the user's name, because LinkedIn puts it
in the file name. The paths the tool prints hold the name drawn on the card
too, such as `linkedin-jane-example-2026-dark.gif`; with `--hide name` they do
not.

## Which card

| The user has | Command | Section |
| --- | --- | --- |
| The analytics export of their own LinkedIn profile (`.xlsx`) | `linkedin-profile` | Steps and Options, below |
| The content export of a LinkedIn page they administer | `linkedin-page` | LinkedIn page |
| A JSON file of their own GitHub contributions | `github-profile` | GitHub |
| A JSON file about one GitHub repository | `github-repository` | GitHub repository |

If it is not clear which one they want, ask. The steps below are written for
the first; the others differ only in the command and its options.

## Steps

1. Ask for the path of the export (`.xlsx`) if the user has not given it. The
   directory to write to is optional: without one the tool writes to
   `output/`.
2. Run the tool through the script in this skill, passing only the options the
   user asked for. No option is needed: everything, the name included, comes
   from the export and its file name. Do not rename the export:

   ```sh
   python scripts/run.py linkedin-profile EXPORT [OUTPUT_DIR] [options]
   ```

3. Report the status lines and the output paths the tool printed, and nothing
   else. Do not describe the card: you have not seen it.

## If the tool is not installed

The script fails with `ModuleNotFoundError: No module named 'year_wrap'` when
the tool is missing. It is the `year-wrap` package on PyPI and needs Python
3.15.

1. Tell the user it is not installed, and ask whether you may install it.
   Installing downloads the package and its three dependencies from PyPI: it is
   the one step of this skill that uses the network.
2. Only if they say yes, install it into the same Python that runs the script,
   then run the command again:

   ```sh
   python -m pip install year-wrap
   ```

3. If they say no, or the install fails, give them that command to run
   themselves, or point them to the install section of the project README,
   which also has an install with every dependency pinned by hash. Do not try
   another way of installing without asking.

Never install anything else, and never upgrade the tool unless the user asks.

## Options

| Option | Effect |
| --- | --- |
| `--cpm RATE` | Draw an ad-equivalent value at this cost per 1,000 impressions, marked as an estimate |
| `--currency CODE` | Three-letter currency code for `--cpm` (default `USD`) |
| `--demographics` | Draw who saw the posts (top job title, industry, company size) |
| `--description TEXT` | Draw a line about the user under the name (160 characters at most) |
| `--force` | Overwrite existing output files |
| `--from YYYY-MM-DD`, `--to YYYY-MM-DD` | Draw part of the export |
| `--hide BLOCK` | Leave a block off; repeatable |
| `--locale CODE` | Number formats: `de`, `en`, `es`, `fr`, `pl`, `uk` (default: the system's) |
| `--name TEXT` | Draw this name instead of the one in the export's file name |
| `--photo PATH_OR_URL` | Draw the user's photo above the name, from a file or an `https` URL the user gives. Pass a URL only if the user typed it; never find one yourself |
| `--summary` | Also write the totals as JSON, named like the animation |
| `--theme NAME` | `dark` (default) or `light` |
| `--topic TEXT` | Draw a main topic the user names (24 characters at most); repeatable up to 6 times. Never choose topics yourself |
| `--year YYYY` | Draw one calendar year |

Blocks: `ad-value`, `best-day`, `daily-average`, `demographics`,
`description`, `engagement-rate`, `engagements`, `followers`, `impressions`,
`monthly-engagements`, `monthly-followers`, `monthly-impressions`, `name`,
`period`, `photo`, `reached`, `top-posts`, `topics`,
`weekday-impressions`.

## GitHub

The same tool makes a card from GitHub contributions:

```sh
python scripts/run.py github-profile FILE [OUTPUT_DIR] [options]
```

`FILE` is a JSON file the user saved with
`year-wrap github-script | sh -s -- profile YEAR`: the tool prints a shell
script, and the GitHub CLI makes the requests. If they do not have it, show
them that command and let them run it; do not run it yourself and do not read
the file. It holds their contribution
counts, private ones included. The options are `--description`, `--force`,
`--hide`, `--locale`, `--name`, `--photo`, `--summary`, `--theme` and `--topic`,
with the same meaning as above.

## GitHub repository

A card about one repository instead of one person:

```sh
python scripts/run.py github-repository FILE [OUTPUT_DIR] [options]
```

`FILE` is a JSON file the user saved with
`year-wrap github-script | sh -s -- repository OWNER/NAME YEAR`, the same
script. Show them that
command and let them run it; do not run it yourself and do not read the file.
The options are `--contributors`, `--description`, `--force`, `--hide`,
`--locale`, `--name`, `--photo`, `--summary` and `--theme`.
`--contributors` names the five accounts with the most commits, which puts
other people on the card: pass it only if the user asks for it.

## LinkedIn page

A card about a LinkedIn page the user administers:

```sh
python scripts/run.py linkedin-page EXPORT [OUTPUT_DIR] [options]
```

`EXPORT` is the content export of the page, which the user saved as `.xlsx`
(LinkedIn downloads `.xls`, which is not read). The options are
`--description`, `--force`, `--hide`, `--locale`, `--name`, `--photo`,
`--summary` and `--theme`. The export does not hold the name of the page: ask
for it and pass `--name`.

## Blocks of the other cards

The names `--hide` takes differ per command. `python scripts/run.py COMMAND
--help` lists them at its end; it reads no file, so you may run it.

## Errors

Exit code 1 means the export could not be used, 2 means the options could not.
Error messages name a sheet, a column and a row number, and never quote the
file. Relay them as printed.

If the format is not recognized, the user can run
`python scripts/run.py schema EXPORT` themselves. It prints the structure of
the file (sheet names, header labels, column types) without data values, for a
bug report. Do not run it for them unless they ask: its output passes through
the model.
