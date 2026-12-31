# year-wrap

A year-in-review card from your own data, made on your own machine: one file
that you obtained yourself in, one looping GIF out. It logs in to nothing,
posts nothing and uses no AI.

**Official website: <https://year-wrap.github.io>**, with an example of each
card and a step-by-step guide.

## Install

You need Python 3.15.

```sh
pip install year-wrap
```

## Usage

```sh
# GitHub: a script saves your data with the GitHub CLI.
year-wrap github-script | sh -s -- profile 2026
year-wrap github-profile github-profile-2026.json

year-wrap github-script | sh -s -- repository OWNER/NAME 2026
year-wrap github-repository github-repository-OWNER-NAME-2026.json

year-wrap github-script | sh -s -- organization NAME 2026
year-wrap github-organization github-organization-NAME-2026.json

# LinkedIn: press "Export" in your content analytics.
year-wrap linkedin-profile "AggregateAnalytics_Jane Doe_2026-01-01_2026-12-31.xlsx"
year-wrap linkedin-page page-content.xlsx --name "Your Page"
```

The GIF is written to `output/`. Every command lists its options with `--help`.

An organization card adds up the public repositories of the organization. To
try it on a few of them first, name them after the year:
`organization NAME 2026 FIRST SECOND`.

Every card takes `--theme dark` or `light`, and `--color` for the main color
of its charts and figures: `blue`, `green`, `orange`, `pink`, `purple`, `teal`,
or a hex code such as `#8250df`.

In a checkout of this repository, keep your data files in `input/`: git ignores
that directory, so they cannot be committed by accident.

## Prompt example

year-wrap uses no AI, but a coding assistant such as Claude Code can run it for
you. You still get the data yourself. A prompt like this one tells it so:

```text
Make my 2026 year-in-review cards with year-wrap
(https://github.com/year-wrap/year-wrap).

1. Check that it is installed with `year-wrap --version`. If it is not, ask me
   before you run `pip install year-wrap`.

2. GitHub. Do not fetch my data yourself. Tell me to run this command, and
   wait until I say it is done:

     year-wrap github-script | sh -s -- profile 2026

   Then run `year-wrap github-profile github-profile-2026.json`.

3. LinkedIn. You cannot get this file. Tell me to export my content analytics
   for 2026, and wait for the path of the download. Then run
   `year-wrap linkedin-profile "<the path I give you>"`.

4. Ask me for a photo and a description, and pass only what I give you.

5. Do not open my data files, the JSON summaries or the GIFs. Tell me only the
   status lines and the paths the tool prints.
```

These rules are instructions, not a lock: nothing technical stops a model from
opening a file.

## License

MIT, see [LICENSE](LICENSE). This project is not affiliated with, endorsed by
or connected to GitHub or LinkedIn.
